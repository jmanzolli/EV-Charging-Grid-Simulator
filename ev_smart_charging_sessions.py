from __future__ import annotations

import numpy as np
import pandas as pd
from pyomo.environ import (
    ConcreteModel, Set, Param, Var, NonNegativeReals, Binary,
    Constraint, Objective, minimize, SolverFactory, value
)


def build_model_from_sessions(
    sessions_df: pd.DataFrame,
    price_minute: pd.Series,
    baseload: pd.Series,
    feeder_limit_kw: float,
    sys_peak_limit_kw: float | None = None,
    dt_minutes: int = 1,
    buffer_time_frac: float = 0.0,
    p_min_frac: float = 0.01,
):
    """
    Session-based EV smart charging model.

    Each session s has:
      - arrival minute t_start
      - departure minute t_end
      - required energy E_kWh
      - max charging power Pmax_kW

    The model may only charge within the session window.
    """

    if buffer_time_frac < 0:
        raise ValueError("buffer_time_frac must be >= 0")
    if p_min_frac < 0 or p_min_frac >= 1:
        raise ValueError("p_min_frac must be in [0, 1).")

    sessions_df = sessions_df.copy()
    T = len(price_minute)
    dt_h = dt_minutes / 60.0

    if not baseload.index.equals(price_minute.index):
        baseload = pd.Series(baseload.values, index=price_minute.index)

    # Feeder headroom
    headroom = (feeder_limit_kw - baseload).clip(lower=0.0)
    cap_vec = headroom.values
    price_vec = price_minute.values

    # Session set
    sessions = list(sessions_df["session_id"])

    # Parameters from sessions_df
    E_kwh = dict(zip(sessions_df["session_id"], sessions_df["E_kWh"]))
    Pmax = dict(zip(sessions_df["session_id"], sessions_df["Pmax_kW"]))
    conn = dict(zip(sessions_df["session_id"], sessions_df["connector"]))

    # Original windows
    t_start0 = dict(zip(sessions_df["session_id"], sessions_df["t_start"]))
    t_end0 = dict(zip(sessions_df["session_id"], sessions_df["t_end"]))

    # Apply optional time buffer to session window
    t_start = {}
    t_end = {}
    for s in sessions:
        a = int(t_start0[s])
        b = int(t_end0[s])
        L = max(1, b - a)
        extra = int(np.ceil(buffer_time_frac * L))

        t_start[s] = max(0, a - extra)
        t_end[s] = min(T, b + extra)

    # Availability mask A[s,t] = 1 if session is available at minute t
    A = {}
    for s in sessions:
        a = t_start[s]
        b = t_end[s]
        for t in range(T):
            A[(s, t)] = 1 if (a <= t < b) else 0

    # ---------------- Pyomo model ----------------
    m = ConcreteModel()
    m.T = Set(initialize=range(T))
    m.S = Set(initialize=sessions)

    m.price = Param(m.T, initialize={t: float(price_vec[t]) for t in range(T)}, mutable=False)
    m.cap = Param(m.T, initialize={t: float(cap_vec[t]) for t in range(T)}, mutable=False)

    m.E = Param(m.S, initialize={s: float(E_kwh[s]) for s in sessions}, mutable=False)
    m.Pmax = Param(m.S, initialize={s: float(Pmax[s]) for s in sessions}, mutable=False)
    m.A = Param(m.S, m.T, initialize=A, mutable=False)

    if sys_peak_limit_kw is not None:
        m.sys_peak_cap = Param(initialize=float(sys_peak_limit_kw), mutable=False)

    m.p = Var(m.S, m.T, domain=NonNegativeReals)
    m.x = Var(m.S, m.T, domain=Binary)

    # ---------------- Constraints ----------------

    # Energy delivery per session
    def energy_rule(m, s):
        return sum(m.p[s, t] * dt_h for t in m.T) == m.E[s]
    m.energy = Constraint(m.S, rule=energy_rule)

    # Power only inside the session window
    def p_window_rule(m, s, t):
        return m.p[s, t] <= m.Pmax[s] * m.A[s, t]
    m.p_window = Constraint(m.S, m.T, rule=p_window_rule)

    # Binary only inside session window
    def x_window_rule(m, s, t):
        return m.x[s, t] <= m.A[s, t]
    m.x_window = Constraint(m.S, m.T, rule=x_window_rule)

    # Link power and ON/OFF
    def pmax_link_rule(m, s, t):
        return m.p[s, t] <= m.Pmax[s] * m.x[s, t]
    m.p_link = Constraint(m.S, m.T, rule=pmax_link_rule)

    # If ON, must actually charge
    def pmin_link_rule(m, s, t):
        return m.p[s, t] >= (p_min_frac * m.Pmax[s]) * m.x[s, t]
    m.p_min = Constraint(m.S, m.T, rule=pmin_link_rule)

    # Feeder headroom
    def feeder_rule(m, t):
        return sum(m.p[s, t] for s in m.S) <= m.cap[t]
    m.feeder = Constraint(m.T, rule=feeder_rule)

    # Optional EV peak cap
    if sys_peak_limit_kw is not None:
        def sys_peak_rule(m, t):
            return sum(m.p[s, t] for s in m.S) <= m.sys_peak_cap
        m.sys_peak = Constraint(m.T, rule=sys_peak_rule)

    # Objective: energy cost only
    def obj_rule(m):
        return sum(
            m.price[t] * dt_h * sum(m.p[s, t] for s in m.S)
            for t in m.T
        )
    m.obj = Objective(rule=obj_rule, sense=minimize)

    # Store context
    m._plot_ctx = dict(
        dt_minutes=dt_minutes,
        price=price_minute.copy(),
        baseload=baseload.copy(),
        feeder_limit_kw=float(feeder_limit_kw),
        sessions_df=sessions_df.copy(),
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
        columns=S
    )

    x = pd.DataFrame(
        {s: [value(m.x[s, t]) for t in T] for s in S},
        index=T,
        columns=S
    )

    total_cost = float(value(m.obj))
    peak_kw = float(p.sum(axis=1).max())

    out = dict(
        total_cost_eur=total_cost,
        system_peak_kw=peak_kw,
        energy_kwh_per_session={s: float(value(m.E[s])) for s in S},
    )

    return p, x, out