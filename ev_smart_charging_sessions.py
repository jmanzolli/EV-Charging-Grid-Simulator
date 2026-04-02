from __future__ import annotations

import numpy as np
import pandas as pd
from pyomo.environ import (
    Binary,
    ConcreteModel,
    Constraint,
    NonNegativeReals,
    Objective,
    Param,
    Set,
    SolverFactory,
    UnitInterval,
    Var,
    minimize,
    value,
)


def build_model_from_sessions(
    sessions_df: pd.DataFrame,
    price_minute: pd.Series,
    baseload: pd.Series,
    feeder_limit_kw: float,
    sys_peak_limit_kw: float | None = None,
    dt_minutes: int = 1,
    extension_minutes: int = 0,
    p_min_frac: float = 0.01,
    enforce_start_minute: bool = False,
    objective_mode: str = "cost",
    peak_objective_weight: float = 1000.0,
):
    """
    Session-based EV smart charging model.

    Scenarios supported by this formulation:
      - BAU-like connected window: original start/end are fixed, power is variable.
      - Flexible end-time: extend the original end by `extension_minutes`.
      - Optional preserved start: enforce charging to be ON at the observed start minute.
    """

    if extension_minutes < 0:
        raise ValueError("extension_minutes must be >= 0")
    if p_min_frac < 0 or p_min_frac >= 1:
        raise ValueError("p_min_frac must be in [0, 1).")
    if objective_mode not in {"cost", "peak"}:
        raise ValueError("objective_mode must be 'cost' or 'peak'.")

    sessions_df = sessions_df.copy()
    T = len(price_minute)
    dt_h = dt_minutes / 60.0

    if not baseload.index.equals(price_minute.index):
        baseload = pd.Series(baseload.values, index=price_minute.index)

    sessions = list(sessions_df["session_id"])
    E_kwh = dict(zip(sessions_df["session_id"], sessions_df["E_kWh"]))
    Pmax = dict(zip(sessions_df["session_id"], sessions_df["Pmax_kW"]))
    conn = dict(zip(sessions_df["session_id"], sessions_df["connector"]))
    t_start = dict(zip(sessions_df["session_id"], sessions_df["t_start"]))
    t_end_original = dict(zip(sessions_df["session_id"], sessions_df["t_end"]))
    t_end = {
        s: min(T, int(t_end_original[s]) + int(extension_minutes))
        for s in sessions
    }

    # Feeder headroom.
    headroom = (feeder_limit_kw - baseload).clip(lower=0.0)
    cap_vec = headroom.values
    price_vec = price_minute.values

    # Availability mask A[s,t] = 1 if session can charge at minute t.
    A = {}
    for s in sessions:
        a = int(t_start[s])
        b = int(t_end[s])
        for t in range(T):
            A[(s, t)] = 1 if (a <= t < b) else 0

    m = ConcreteModel()
    m.T = Set(initialize=range(T))
    m.S = Set(initialize=sessions)

    m.price = Param(m.T, initialize={t: float(price_vec[t]) for t in range(T)}, mutable=False)
    m.cap = Param(m.T, initialize={t: float(cap_vec[t]) for t in range(T)}, mutable=False)
    m.E = Param(m.S, initialize={s: float(E_kwh[s]) for s in sessions}, mutable=False)
    m.Pmax = Param(m.S, initialize={s: float(Pmax[s]) for s in sessions}, mutable=False)
    m.A = Param(m.S, m.T, initialize=A, mutable=False)
    m.t_start = Param(m.S, initialize={s: int(t_start[s]) for s in sessions}, mutable=False)
    m.t_end_original = Param(
        m.S,
        initialize={s: int(t_end_original[s]) for s in sessions},
        mutable=False,
    )
    m.t_end = Param(m.S, initialize={s: int(t_end[s]) for s in sessions}, mutable=False)

    if sys_peak_limit_kw is not None:
        m.sys_peak_cap = Param(initialize=float(sys_peak_limit_kw), mutable=False)

    m.p = Var(m.S, m.T, domain=NonNegativeReals)
    m.x = Var(m.S, m.T, domain=UnitInterval)
    m.peak_kw = Var(domain=NonNegativeReals)

    def energy_rule(m, s):
        return sum(m.p[s, t] * dt_h for t in m.T) == m.E[s]
    m.energy = Constraint(m.S, rule=energy_rule)

    def p_window_rule(m, s, t):
        return m.p[s, t] <= m.Pmax[s] * m.A[s, t]
    m.p_window = Constraint(m.S, m.T, rule=p_window_rule)

    def x_window_rule(m, s, t):
        return m.x[s, t] <= m.A[s, t]
    m.x_window = Constraint(m.S, m.T, rule=x_window_rule)

    def pmax_link_rule(m, s, t):
        return m.p[s, t] <= m.Pmax[s] * m.x[s, t]
    m.p_link = Constraint(m.S, m.T, rule=pmax_link_rule)

    def pmin_link_rule(m, s, t):
        return m.p[s, t] >= (p_min_frac * m.Pmax[s]) * m.x[s, t]
    m.p_min = Constraint(m.S, m.T, rule=pmin_link_rule)

    if enforce_start_minute:
        def start_rule(m, s):
            return m.x[s, m.t_start[s]] == 1
        m.start_at_observed_time = Constraint(m.S, rule=start_rule)

    def feeder_rule(m, t):
        return sum(m.p[s, t] for s in m.S) <= m.cap[t]
    m.feeder = Constraint(m.T, rule=feeder_rule)

    def peak_tracking_rule(m, t):
        return sum(m.p[s, t] for s in m.S) <= m.peak_kw
    m.peak_tracking = Constraint(m.T, rule=peak_tracking_rule)

    if sys_peak_limit_kw is not None:
        def sys_peak_rule(m, t):
            return sum(m.p[s, t] for s in m.S) <= m.sys_peak_cap
        m.sys_peak = Constraint(m.T, rule=sys_peak_rule)

    def cost_expr(m):
        return sum(
            m.price[t] * dt_h * sum(m.p[s, t] for s in m.S)
            for t in m.T
        )

    def obj_rule(m):
        if objective_mode == "peak":
            return peak_objective_weight * m.peak_kw + cost_expr(m)
        return cost_expr(m)
    m.obj = Objective(rule=obj_rule, sense=minimize)

    m._plot_ctx = dict(
        dt_minutes=dt_minutes,
        price=price_minute.copy(),
        baseload=baseload.copy(),
        feeder_limit_kw=float(feeder_limit_kw),
        sessions_df=sessions_df.copy(),
        extension_minutes=int(extension_minutes),
        enforce_start_minute=bool(enforce_start_minute),
        connector_by_session=conn,
        objective_mode=objective_mode,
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


def extract_solution_sessions(m):
    T = list(m.T)
    S = list(m.S)

    p = pd.DataFrame(
        {s: [value(m.p[s, t]) for t in T] for s in S},
        index=T,
        columns=S,
    )

    x = pd.DataFrame(
        {s: [value(m.x[s, t]) for t in T] for s in S},
        index=T,
        columns=S,
    )

    dt_h = float(m._plot_ctx["dt_minutes"]) / 60.0
    price = m._plot_ctx["price"]
    total_cost = float((p.sum(axis=1).values * price.values * dt_h).sum())
    peak_kw = float(p.sum(axis=1).max())

    out = dict(
        total_cost_eur=total_cost,
        system_peak_kw=peak_kw,
        energy_kwh_per_session={s: float(value(m.E[s])) for s in S},
        extension_minutes=int(m._plot_ctx.get("extension_minutes", 0)),
        objective_mode=m._plot_ctx.get("objective_mode", "cost"),
    )

    return p, x, out


def summarize_flex_usage(m, p_opt: pd.DataFrame) -> pd.DataFrame:
    sessions_df = m._plot_ctx["sessions_df"].copy().set_index("session_id")
    t_end_original = sessions_df["t_end_original"]

    out = []
    for sid in p_opt.columns:
        series = p_opt[sid]
        delayed_minutes = int((series.loc[t_end_original[sid]:] > 1e-6).sum()) if t_end_original[sid] < len(series) else 0
        total_minutes = int((series > 1e-6).sum())
        out.append({
            "session_id": sid,
            "connector": sessions_df.loc[sid, "connector"],
            "energy_kWh": float(sessions_df.loc[sid, "E_kWh"]),
            "delayed_minutes": delayed_minutes,
            "charging_minutes_opt": total_minutes,
        })

    return pd.DataFrame(out)
