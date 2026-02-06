# multi_ev_from_bau_cardinality.py
from __future__ import annotations
import numpy as np
import pandas as pd
from pyomo.environ import (
    ConcreteModel, Set, Param, Var, NonNegativeReals, Binary,
    Constraint, Objective, minimize, SolverFactory, value
)

# NEW: plotting imports
import matplotlib.pyplot as plt

def build_model_from_bau(
    bau_df: pd.DataFrame,              # index: minutes (any), columns: vehicles, values: kW
    price_minute: pd.Series,           # $/kWh per minute (aligned or same length)
    baseload: pd.Series,               # kW per minute (aligned or same length)
    feeder_limit_kw: float,            # feeder thermal limit (kW)
    pmax_kw: dict | None = None,       # optional per-vehicle kW caps; defaults to BAU max
    dt_minutes: int = 1,
    min_on_threshold: float = 1e-6     # BAU minute is "on" if power >= threshold
):
    """
    Builds a multi-vehicle charging optimization:
      min sum_t price[t] * sum_v p[v,t] * dt
      s.t.
        sum_t p[v,t] * dt = E_v (from BAU)
        sum_t x[v,t] = K_v (same # of 'on' minutes as BAU)
        0 <= p[v,t] <= Pmax_v * x[v,t]
        sum_v p[v,t] <= feeder_limit - baseload[t]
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

    # --- Derive per-vehicle energy and #on-minutes from BAU ---
    E_kwh = (bau_df.sum(axis=0) * dt_h).to_dict()
    K_min = (bau_df.ge(min_on_threshold).sum(axis=0)).astype(int).to_dict()

    # --- Per-vehicle max power ---
    if pmax_kw is None:
        pmax_kw = {v: float(max(1e-9, bau_df[v].max())) for v in vehicles}
    else:
        pmax_kw = {v: float(pmax_kw[v]) for v in vehicles}

    # --- Grid EV headroom per minute ---
    headroom = (feeder_limit_kw - baseload).clip(lower=0.0)
    cap_vec = headroom.values
    price_vec = price_minute.values

    # ----------------- Pyomo model -----------------
    m = ConcreteModel()
    m.T = Set(initialize=range(T))
    m.V = Set(initialize=vehicles)  # keep original names/labels

    m.price = Param(m.T, initialize={t: float(price_vec[t]) for t in range(T)}, mutable=False)
    m.cap   = Param(m.T, initialize={t: float(cap_vec[t])   for t in range(T)}, mutable=False)
    m.E     = Param(m.V, initialize={v: float(E_kwh[v]) for v in vehicles}, mutable=False)
    m.K     = Param(m.V, initialize={v: int(K_min[v])  for v in vehicles}, mutable=False)
    m.Pmax  = Param(m.V, initialize={v: float(pmax_kw[v]) for v in vehicles}, mutable=False)

    m.p = Var(m.V, m.T, domain=NonNegativeReals)  # kW
    m.x = Var(m.V, m.T, domain=Binary)            # 1 if charging at minute t

    # New: cálculo da duração mínima necessária

    min_duration = {
        v: E_kwh[v] / (pmax_kw[v] * dt_h)   # minutos necessários
        for v in vehicles
    
    }

    # NEW: parâmetro booleano needs15

    needs_15 = {
        v: int(min_duration[v] > 15)
        for v in vehicles
    }
    
    m.needs_15 = Param(m.V, initialize=needs_15, mutable=False)


    # NEW: peak variable

    m.P_peak = Var(domain=NonNegativeReals)
    
     # ----------------- Constraints -----------------

    def energy_rule(m, v):
        return sum(m.p[v, t] * dt_h for t in m.T) == m.E[v]
    m.energy = Constraint(m.V, rule=energy_rule)

    def cardinality_rule(m, v):
        return sum(m.x[v, t] for t in m.T) == m.K[v]
    m.cardinality = Constraint(m.V, rule=cardinality_rule)

    def power_link_rule(m, v, t):
        return m.p[v, t] <= m.Pmax[v] * m.x[v, t]
    m.p_link = Constraint(m.V, m.T, rule=power_link_rule)

    def feeder_rule(m, t):
        return sum(m.p[v, t] for v in m.V) <= m.cap[t]
    m.feeder_cap = Constraint(m.T, rule=feeder_rule)

    def obj_rule(m):
        return sum(m.price[t] * dt_h * sum(m.p[v, t] for v in m.V) for t in m.T)
    m.obj = Objective(rule=obj_rule, sense=minimize)

    # NEW: peak definition constraint

    def peak_def_rule(m, t):
        return m.P_peak >= sum(m.p[v, t] for v in m.V)
    m.peak_def = Constraint(m.T, rule=peak_def_rule)

    # NEW: restrição condicional de mínimo de 15 minutos

    MIN_ON = 15
    def min_on_rule(m, v):
        return sum(m.x[v, t] for t in m.T) >= MIN_ON * m.needs_15[v]
    m.min_on = Constraint(m.V, rule=min_on_rule)

    # NEW: objective with peak penalty
    lambda_peak = 0.1  # adjust this weight

    def obj_rule(m):
        energy_cost = sum(m.price[t] * dt_h * sum(m.p[v, t] for v in m.V) for t in m.T)
        peak_penalty = lambda_peak * m.P_peak
        return energy_cost + peak_penalty
    m.obj = Objective(rule=obj_rule, sense=minimize)



    # stash some arrays for plotting convenience (not required, but handy)
    m._plot_ctx = dict(
        vehicles=vehicles,
        dt_minutes=dt_minutes,
        price=price_minute.copy(),
        baseload=baseload.copy(),
        feeder_limit_kw=float(feeder_limit_kw),
        bau_df=bau_df.copy()
    )
    return m

def solve_model(m, preferred_solvers=("gurobi", "glpk", "cbc")):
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
        raise RuntimeError("No MILP solver available (tried: {}).".format(", ".join(preferred_solvers)))
    res = solver.solve(m, tee=True)
    return res

def extract_solution(m) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    T = list(m.T); V = list(m.V)
    p = pd.DataFrame({v: [value(m.p[v, t]) for t in T] for v in V}, index=T, columns=V)
    x = pd.DataFrame({v: [value(m.x[v, t]) for t in T] for v in V}, index=T, columns=V)
    total_cost = float(value(m.obj))
    peak_kw = float((p.sum(axis=1)).max())
    out = dict(total_cost_eur=total_cost, system_peak_kw=peak_kw,
               energy_kwh_per_vehicle={v: float(value(m.E[v])) for v in V},
               minutes_per_vehicle={v: int(value(m.K[v])) for v in V})
    return p, x, out

# ---------- NEW: Plotting helper ----------
def plot_results(m, p_opt: pd.DataFrame, x_opt: pd.DataFrame, save_prefix: str | None = None):
    """
    Creates separate matplotlib figures:
      1) price per minute
      2) baseload and feeder limit
      3) EV headroom
      4) aggregate BAU vs OPT power
      5) per-vehicle OPT power (one figure per vehicle)
      6) ON/OFF heatmap (vehicles x minutes)
    If save_prefix is given, saves PNGs with that prefix.
    """
    ctx = m._plot_ctx
    price = ctx["price"]; baseload = ctx["baseload"]
    feeder_limit_kw = ctx["feeder_limit_kw"]
    bau_df = ctx["bau_df"]; vehicles = ctx["vehicles"]

    # Derived series
    headroom = (feeder_limit_kw - baseload).clip(lower=0.0)
    agg_bau = bau_df.sum(axis=1)
    agg_opt = p_opt.sum(axis=1)

    # 1) Price
    """plt.figure()
    plt.plot(price.values)
    plt.title("Energy Price (EUR/kWh) per Minute")
    plt.xlabel("Minute")
    plt.ylabel("Price (EUR/kWh)")
    plt.tight_layout()
    if save_prefix: plt.savefig(f"{save_prefix}_price.png", dpi=150)
    """
    # 1) Price

    plt.figure()
    T = len(price)
    dt_minutes = ctx["dt_minutes"]
    t_hours = np.arange(T) * (dt_minutes / 60.0)

    plt.step(t_hours, price.values, where="post")
    plt.title("Energy Price (EUR/kWh)")
    plt.xlabel("Hour")
    plt.ylabel("Price (EUR/kWh)")
    plt.xlim(0, 24)
    plt.tight_layout()
    if save_prefix: plt.savefig(f"{save_prefix}_price.png", dpi=150)

    # 2) Baseload & Feeder
    plt.figure()
    plt.plot(baseload.values, label="Baseload (kW)")
    plt.plot(np.ones(len(baseload)) * feeder_limit_kw, label="Feeder Limit (kW)")
    plt.legend()
    plt.title("Baseload and Feeder Limit")
    plt.xlabel("Minute")
    plt.ylabel("kW")
    plt.tight_layout()
    if save_prefix: plt.savefig(f"{save_prefix}_baseload_feeder.png", dpi=150)

    # 3) EV headroom
    plt.figure()
    plt.plot(headroom.values)
    plt.title("EV Headroom (kW) = Feeder Limit − Baseload")
    plt.xlabel("Minute")
    plt.ylabel("kW")
    plt.tight_layout()
    if save_prefix: plt.savefig(f"{save_prefix}_headroom.png", dpi=150)

    # 4) Aggregate BAU vs OPT power
    plt.figure()
    plt.plot(agg_bau.values, label="BAU sum power (kW)")
    plt.plot(agg_opt.values, label="OPT sum power (kW)")
    plt.legend()
    plt.title("Aggregate Power: BAU vs Optimized")
    plt.xlabel("Minute")
    plt.ylabel("kW")
    plt.tight_layout()
    if save_prefix: plt.savefig(f"{save_prefix}_agg_bau_vs_opt.png", dpi=150)

    # 5) Per-vehicle OPT power (one fig per vehicle)
    for v in vehicles:
        plt.figure()
        plt.plot(p_opt[v].values)
        plt.title(f"Optimized Power — {v}")
        plt.xlabel("Minute")
        plt.ylabel("kW")
        plt.tight_layout()
        if save_prefix: plt.savefig(f"{save_prefix}_opt_{v}.png", dpi=150)

    # 6) ON/OFF heatmap (vehicles x minutes)
    plt.figure()
    # rows=vehicles, cols=minutes; imshow expects 2D array
    mat = x_opt[vehicles].T.values
    plt.imshow(mat, aspect="auto", interpolation="nearest")
    plt.title("Charging ON/OFF Heatmap (1=on)")
    plt.xlabel("Minute")
    plt.ylabel("Vehicle")
    # put yticks as vehicle names if not too many
    if len(vehicles) <= 30:
        plt.yticks(range(len(vehicles)), vehicles)
    plt.tight_layout()
    if save_prefix: plt.savefig(f"{save_prefix}_onoff_heatmap.png", dpi=150)

# ---------------- Demo usage (toy) ----------------
if __name__ == "__main__":
    # Create a tiny synthetic BAU (minutes x vehicles)
    idx = pd.RangeIndex(0, 90)  # 90 minutes
    bau = pd.DataFrame({
        "vehA": [0]*10 + [6.6]*10 + [0]*70,
        "vehB": [0]*20 + [7.2]*12 + [0]*58,
        "vehC": [0]*15 + [3.3]*8  + [0]*67,
    }, index=idx)

    # Price per minute ($/kWh)
    price = pd.Series(0.20, index=idx)
    price.loc[30:59] = 0.45

    # Baseload (kW) and feeder limit → headroom
    feeder_limit_kw = 50.0
    baseload = pd.Series(25.0, index=idx)
    baseload.loc[20:40] = 45.0  # very congested window

    # Optional: set explicit Pmax (else uses BAU max)
    pmax = {"vehA": 7.2, "vehB": 7.2, "vehC": 3.6}

    m = build_model_from_bau(
        bau_df=bau,
        price_minute=price,
        baseload=baseload,
        feeder_limit_kw=feeder_limit_kw,
        pmax_kw=pmax,
        dt_minutes=1,
        min_on_threshold=1e-6
    )

    res = solve_model(m, preferred_solvers=("gurobi", "glpk", "cbc"))
    print("Status:", res.solver.status, "| Termination:", res.solver.termination_condition)

    p_opt, x_opt, kpi = extract_solution(m)
    dt_h = 1/60.0
    # BAU & OPT cost comparison
    bau_cost = float((bau.sum(axis=1) * price * dt_h).sum())
    opt_cost = float(kpi["total_cost_eur"])
    print(f"BAU cost: ${bau_cost:.4f} | OPT cost: ${opt_cost:.4f} | Saving: ${bau_cost - opt_cost:.4f}")
    print(f"System peak (kW): {kpi['system_peak_kw']:.2f}")

    #Make plots (pass save_prefix to also save PNGs)
    plot_results(m, p_opt, x_opt, save_prefix="coimbra_day1")
    print("Plots created and saved.")
