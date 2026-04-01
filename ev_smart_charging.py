# ev_smart_charging.py
from __future__ import annotations

import numpy as np
import pandas as pd
from pyomo.environ import (
    ConcreteModel, Set, Param, Var, NonNegativeReals, Binary,
    Constraint, Objective, minimize, SolverFactory, value
)

import matplotlib.pyplot as plt


def build_model_from_bau(
    bau_df: pd.DataFrame,              # index: minutes, columns: vehicles/connectors, values: kW
    price_minute: pd.Series,           # EUR/kWh per minute (aligned or same length)
    baseload: pd.Series,               # kW per minute (aligned or same length)
    feeder_limit_kw: float,            # feeder thermal limit (kW)
    sys_peak_limit_kw: float | None = None,   # optional hard cap on total EV power (kW)
    pmax_kw: dict | None = None,       # optional per-vehicle caps; defaults to BAU max
    dt_minutes: int = 1,
    min_on_threshold: float = 0.0,     # base threshold in kW (we'll also enforce a per-vehicle threshold)
    buffer_frac: float = 0.0,          # allow up to (1+buffer_frac)*K_bau minutes ON
    enable_min_on_15: bool = True,     # optional colleague idea
    p_min_frac: float = 0.01,          # NEW: forces "ON" to mean p>0 (fraction of Pmax)
):
    """
    MILP coordinated charging from BAU:
      min  sum_t price[t] * sum_v p[v,t] * dt
      s.t.
        sum_t p[v,t] * dt = E_v
        K_v <= sum_t x[v,t] <= Kmax_v
        p_min_frac*Pmax*x <= p <= Pmax*x
        sum_v p[v,t] <= feeder_limit - baseload[t]
        (optional) sum_v p[v,t] <= sys_peak_limit_kw
    """

    # --- Align shapes ---
    bau_df = bau_df.copy()
    if not price_minute.index.equals(bau_df.index):
        price_minute = pd.Series(price_minute.values, index=bau_df.index)
    if not baseload.index.equals(bau_df.index):
        baseload = pd.Series(baseload.values, index=bau_df.index)

    vehicles = list(bau_df.columns)
    T = len(bau_df.index)
    dt_h = dt_minutes / 60.0

    if buffer_frac < 0:
        raise ValueError("buffer_frac must be >= 0")
    if p_min_frac < 0 or p_min_frac >= 1:
        raise ValueError("p_min_frac must be in [0, 1). Typical: 0.005 to 0.05")

    # --- Per-vehicle max power ---
    if pmax_kw is None:
        pmax_kw = {v: float(max(1e-9, bau_df[v].max())) for v in vehicles}
    else:
        pmax_kw = {v: float(pmax_kw[v]) for v in vehicles}

    # --- Derive per-vehicle energy from BAU ---
    E_kwh = (bau_df.sum(axis=0) * dt_h).to_dict()

    # --- Derive K_bau robustly (avoid counting tiny BAU noise as ON) ---
    # Threshold per vehicle = max(min_on_threshold, p_min_frac*Pmax)
    K_bau = {}
    for v in vehicles:
        thr_v = max(float(min_on_threshold), float(p_min_frac) * float(pmax_kw[v]))
        K_bau[v] = int((bau_df[v] >= thr_v).sum())

    K_max = {v: int(np.ceil((1.0 + buffer_frac) * K_bau[v])) for v in vehicles}

    # --- Grid EV headroom per minute ---
    headroom = (feeder_limit_kw - baseload).clip(lower=0.0)
    cap_vec = headroom.values
    price_vec = price_minute.values

    # ----------------- Pyomo model -----------------
    m = ConcreteModel()
    m.T = Set(initialize=range(T))
    m.V = Set(initialize=vehicles)

    m.price = Param(m.T, initialize={t: float(price_vec[t]) for t in range(T)}, mutable=False)
    m.cap   = Param(m.T, initialize={t: float(cap_vec[t])   for t in range(T)}, mutable=False)

    m.E     = Param(m.V, initialize={v: float(E_kwh[v]) for v in vehicles}, mutable=False)
    m.K     = Param(m.V, initialize={v: int(K_bau[v])   for v in vehicles}, mutable=False)
    m.Kmax  = Param(m.V, initialize={v: int(K_max[v])   for v in vehicles}, mutable=False)

    m.Pmax  = Param(m.V, initialize={v: float(pmax_kw[v]) for v in vehicles}, mutable=False)

    # optional system peak cap
    if sys_peak_limit_kw is not None:
        m.sys_peak_cap = Param(initialize=float(sys_peak_limit_kw), mutable=False)

    m.p = Var(m.V, m.T, domain=NonNegativeReals)  # kW
    m.x = Var(m.V, m.T, domain=Binary)            # 1 if charging at minute t

    # ----------------- Constraints -----------------

    # Energy parity with BAU
    def energy_rule(m, v):
        return sum(m.p[v, t] * dt_h for t in m.T) == m.E[v]
    m.energy = Constraint(m.V, rule=energy_rule)

    # Cardinality bounds (with buffer)
    def card_min_rule(m, v):
        return sum(m.x[v, t] for t in m.T) >= m.K[v]
    m.card_min = Constraint(m.V, rule=card_min_rule)

    def card_max_rule(m, v):
        return sum(m.x[v, t] for t in m.T) <= m.Kmax[v]
    m.card_max = Constraint(m.V, rule=card_max_rule)

    # Link power and on/off
    def power_link_rule(m, v, t):
        return m.p[v, t] <= m.Pmax[v] * m.x[v, t]
    m.p_link = Constraint(m.V, m.T, rule=power_link_rule)

    # NEW: Force "ON" to mean actually charging (avoid x=1 with p=0)
    # p >= (p_min_frac*Pmax)*x
    def pmin_rule(m, v, t):
        return m.p[v, t] >= (p_min_frac * m.Pmax[v]) * m.x[v, t]
    m.p_min = Constraint(m.V, m.T, rule=pmin_rule)

    # Feeder headroom
    def feeder_rule(m, t):
        return sum(m.p[v, t] for v in m.V) <= m.cap[t]
    m.feeder_cap = Constraint(m.T, rule=feeder_rule)

    # Optional: hard cap on system peak (total EV power)
    if sys_peak_limit_kw is not None:
        def sys_peak_cap_rule(m, t):
            return sum(m.p[v, t] for v in m.V) <= m.sys_peak_cap
        m.sys_peak_cap_con = Constraint(m.T, rule=sys_peak_cap_rule)

    # Optional: minimum on-minutes (15) only for vehicles that "need it"
    if enable_min_on_15:
        # minutes needed if always at Pmax
        min_duration = {v: (E_kwh[v] / (pmax_kw[v] * dt_h)) for v in vehicles}
        needs_15 = {v: int(min_duration[v] > 15) for v in vehicles}
        m.needs_15 = Param(m.V, initialize=needs_15, mutable=False)

        MIN_ON = 15
        def min_on_rule(m, v):
            return sum(m.x[v, t] for t in m.T) >= MIN_ON * m.needs_15[v]
        m.min_on = Constraint(m.V, rule=min_on_rule)

    # ----------------- Objective: energy cost only -----------------
    def obj_rule(m):
        return sum(
            m.price[t] * dt_h * sum(m.p[v, t] for v in m.V)
            for t in m.T
        )
    m.obj = Objective(rule=obj_rule, sense=minimize)

    # Stash context for plotting
    m._plot_ctx = dict(
        vehicles=vehicles,
        dt_minutes=dt_minutes,
        price=price_minute.copy(),
        baseload=baseload.copy(),
        feeder_limit_kw=float(feeder_limit_kw),
        bau_df=bau_df.copy()
    )
    return m


def solve_model(m, preferred_solvers=("gurobi", "glpk", "cbc"), tee=True):
    solver = None
    for name in preferred_solvers:
        try:
            cand = SolverFactory(name)
            if cand is not None and cand.available():
                solver = cand
                break
        except Exception:
            pass
    if solver is None:
        raise RuntimeError(f"No MILP solver available (tried: {', '.join(preferred_solvers)}).")
    return solver.solve(m, tee=tee)


def extract_solution(m) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    T = list(m.T)
    V = list(m.V)

    p = pd.DataFrame({v: [value(m.p[v, t]) for t in T] for v in V}, index=T, columns=V)
    x = pd.DataFrame({v: [value(m.x[v, t]) for t in T] for v in V}, index=T, columns=V)

    total_cost = float(value(m.obj))
    peak_kw = float(p.sum(axis=1).max())

    out = dict(
        total_cost_eur=total_cost,
        system_peak_kw=peak_kw,
        energy_kwh_per_vehicle={v: float(value(m.E[v])) for v in V},
        minutes_per_vehicle={v: int(value(m.K[v])) for v in V},
    )
    return p, x, out


def plot_results(m, p_opt: pd.DataFrame, x_opt: pd.DataFrame, save_prefix: str | None = None):
    ctx = m._plot_ctx
    price = ctx["price"]
    baseload = ctx["baseload"]
    feeder_limit_kw = ctx["feeder_limit_kw"]
    bau_df = ctx["bau_df"]
    vehicles = ctx["vehicles"]
    dt_minutes = ctx["dt_minutes"]

    headroom = (feeder_limit_kw - baseload).clip(lower=0.0)
    agg_bau = bau_df.sum(axis=1)
    agg_opt = p_opt.sum(axis=1)

    # Price (hour axis)
    plt.figure()
    TT = len(price)
    t_hours = np.arange(TT) * (dt_minutes / 60.0)
    plt.step(t_hours, price.values, where="post")
    plt.title("Energy Price (EUR/kWh)")
    plt.xlabel("Hour")
    plt.ylabel("Price (EUR/kWh)")
    plt.xlim(0, 24)
    plt.tight_layout()
    if save_prefix:
        plt.savefig(f"{save_prefix}_price.png", dpi=150)

    # Baseload & feeder
    plt.figure()
    plt.plot(baseload.values, label="Baseload (kW)")
    plt.plot(np.ones(len(baseload)) * feeder_limit_kw, label="Feeder Limit (kW)")
    plt.legend()
    plt.title("Baseload and Feeder Limit")
    plt.xlabel("Minute")
    plt.ylabel("kW")
    plt.tight_layout()
    if save_prefix:
        plt.savefig(f"{save_prefix}_baseload_feeder.png", dpi=150)

    # Headroom
    plt.figure()
    plt.plot(headroom.values)
    plt.title("EV Headroom (kW) = Feeder Limit − Baseload")
    plt.xlabel("Minute")
    plt.ylabel("kW")
    plt.tight_layout()
    if save_prefix:
        plt.savefig(f"{save_prefix}_headroom.png", dpi=150)

    # Aggregate BAU vs OPT
    plt.figure()
    plt.plot(agg_bau.values, label="BAU sum power (kW)")
    plt.plot(agg_opt.values, label="OPT sum power (kW)")
    plt.legend()
    plt.title("Aggregate Power: BAU vs Optimized")
    plt.xlabel("Minute")
    plt.ylabel("kW")
    plt.tight_layout()
    if save_prefix:
        plt.savefig(f"{save_prefix}_agg_bau_vs_opt.png", dpi=150)

    # Per-vehicle OPT
    for v in vehicles:
        plt.figure()
        plt.plot(p_opt[v].values)
        plt.title(f"Optimized Power — {v}")
        plt.xlabel("Minute")
        plt.ylabel("kW")
        plt.tight_layout()
        if save_prefix:
            safe_v = str(v).replace("/", "_").replace(" ", "_")
            plt.savefig(f"{save_prefix}_opt_{safe_v}.png", dpi=150)

    # ON/OFF heatmap
    plt.figure()
    mat = x_opt[vehicles].T.values
    plt.imshow(mat, aspect="auto", interpolation="nearest")
    plt.title("Charging ON/OFF Heatmap (1=on)")
    plt.xlabel("Minute")
    plt.ylabel("Vehicle")
    if len(vehicles) <= 30:
        plt.yticks(range(len(vehicles)), vehicles)
    plt.tight_layout()
    if save_prefix:
        plt.savefig(f"{save_prefix}_onoff_heatmap.png", dpi=150)