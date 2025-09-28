# Multi-EV Charging Optimization (Pyomo) — Cost Minimization with Grid Constraints

This repository provides a **minimal, reusable** Pyomo model that schedules charging for **multiple vehicles** over a discretized day (e.g., 1-minute steps). The optimizer:
- **Minimizes energy cost** using a time-varying price series.
- Preserves **service parity** with BAU: each vehicle gets the **same daily energy** and uses the **same number of on-minutes** as in BAU.
- Enforces a feeder **headroom cap** each minute: `sum_v p[v,t] ≤ feeder_limit − baseload[t]`.
- Respects **per-vehicle max power**.

> Core file: `multi_ev_from_bau_cardinality.py`

---

## What’s inside

- `build_model_from_bau(...)` — build the MILP from BAU data (minute x vehicles kW), price per minute, baseload per minute, and a feeder limit.
- `solve_model(...)` — run a MILP solver (tries `gurobi`, `glpk`, `cbc` in that order unless you pass a custom tuple).
- `extract_solution(...)` — get optimized power `p_opt`, on/off `x_opt` DataFrames, plus KPIs (total cost, system peak, per-vehicle energy/minutes).
- `plot_results(...)` — quick plots: price, baseload vs feeder, headroom, BAU vs OPT aggregate, per-vehicle OPT, and an ON/OFF heatmap. Pass a `save_prefix` to write PNGs.

The script includes a **toy demo** at the bottom you can run directly.

---

## Installation

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -U pip
pip install pyomo pandas numpy matplotlib
