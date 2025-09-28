# EV Charging Optimization — Cost Minimization with Grid Constraints

This repository contains code and documentation to optimize electric-vehicle (EV) charging schedules using a mixed-integer linear program (MILP). The model minimizes energy costs while preserving **service parity** with a business-as-usual (BAU) schedule: each vehicle must receive the same daily energy and be on (charging) for the same number of minutes as in BAU. Grid congestion is enforced by a per-minute **headroom** (feeder limit − baseload).

## Key Features
- **Cost-minimizing** charging with time-varying prices.
- **Per-vehicle parity** with BAU: same energy and same number of charging minutes.
- **Feeder constraint**: aggregate EV power cannot exceed available headroom.
- **Per-vehicle power cap**: bounded by charger rating / BAU max.
- **Daily batch optimization** across multiple sheets (each sheet = one day).

## Repository Layout
- `optimize_daily_charging_multi.py` — CLI script to optimize N days (sheets) from a BAU workbook; reads a 24-entry hourly price file, expands to minutes, synthesizes a baseload proxy, solves, and writes an Excel with one result sheet per day.
- `multi_ev_from_bau_cardinality.py` — Core multi-vehicle MILP (Pyomo) built from BAU data; includes plotting helper `plot_results(...)`.
- `ev_charging_pyomo_simple.py` — Minimal LP example (no cardinality) using synthetic baseload from price.
- `EV_Charging_Optimization_Formulation.docx` — Mathematical formulation (plain text).
- `EV_Charging_Optimization_OMML.docx` — Mathematical formulation with **editable Word equations** (OMML).
- `EV_Charging_Nomenclature.docx` — Nomenclature table (symbols, units, domains).

> Your uploaded BAU workbook: `perfis_minuto_a_minuto_agosto2020.xlsx` (each sheet = one day).  
> Example hourly price workbook: `INT_PBC_EV_H_... .XLS` (first numeric column with 24 rows).

## Installation
Python 3.9+ recommended.

```bash
# create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate     # on Windows: .venv\Scripts\activate

pip install -U pip
pip install pyomo pandas numpy openpyxl matplotlib python-docx
```

**MILP solver** (choose one):
- **Gurobi** (recommended): install per vendor instructions; license required.
- **GLPK** (open-source): e.g. on Ubuntu `sudo apt-get install glpk-utils` and `pip install glpk` or `pyomo` will use system glpsol.
- **CBC**: install `coin-or-cbc` via your package manager, or via conda (`conda install -c conda-forge coincbc`).

Pyomo must be able to find the solver binary in your `PATH`.

## Data Requirements

### BAU workbook (each sheet = a day)
- **Rows**: consecutive minutes (any index; numeric index is fine).
- **Columns**: vehicle IDs.
- **Values**: power (kW) per minute.
- Non-numeric columns are ignored automatically.

### Hourly price workbook (24 entries)
- Any sheet with **exactly 24 numeric rows** (first numeric column is used).
- Values are **$/kWh**.

### Baseload (grid headroom)
- The multi-day script **synthesizes** baseload from the hourly price to represent congestion. You can later replace this with a measured baseload series if available.

## Quick Start

Optimize the first 3 days in your BAU workbook and write results to Excel:
```bash
python optimize_daily_charging_multi.py \
  --bau_excel "/path/to/perfis_minuto_a_minuto_agosto2020.xlsx" \
  --price_excel "/path/to/hourly_price.xlsx" \
  --days 3 \
  --feeder_limit_kw 500 \
  --solver gurobi \
  --out_excel "optimized_results.xlsx"
```

### Output Excel (one sheet per day)
Each sheet includes:
- **Summary**: BAU vs OPT cost, savings, system peak, etc.
- **Per-vehicle table**: energy, minutes, Pmax.
- **Time series**: price, baseload, feeder limit, EV headroom, sum power BAU/OPT, and per-vehicle optimized power.

## Plotting (single day)
`multi_ev_from_bau_cardinality.py` exposes `plot_results(m, p_opt, x_opt, save_prefix=None)`.

Example usage after solving:
```python
plot_results(m, p_opt, x_opt, save_prefix="coimbra_day1")  # saves PNGs
import matplotlib.pyplot as plt
plt.show()  # display
```

## Mathematical Formulation
See:
- `EV_Charging_Optimization_OMML.docx` (Word equation objects, editable)
- `EV_Charging_Optimization_Formulation.docx` (plain text)

## Feasibility and Troubleshooting
- Vehicle-level necessary condition: `E_v ≤ K_v · Δt · P^max_v` for all `v`.
- System-level necessary condition: `Σ_v E_v ≤ Δt · Σ_t H_t`.
- If you see **infeasible**:
  - Increase `K_v` for tight vehicles, or reduce required `E_v`.
  - Increase `feeder_limit_kw` or reduce baseload (more headroom).
  - Verify the solver is available: run `pyomo --solvers` or ensure the solver binary is in `PATH`.
- If you see **"No MILP solver available"**, install one of Gurobi/GLPK/CBC and retry.

## Reproducibility
- The optimization is deterministic given fixed data and solver; solvers may differ in tie-breaking across equal-cost minutes.
- Record versions: `pyomo --version`, `pip freeze`, and solver version.

## License
Add your license here (e.g., MIT).

## Citation
If you use this code in academic work, please cite the associated paper:
> *A Digital Framework for Evaluating Electric Vehicle Adoption via Grid Simulation and Charging Optimization*, 2025.
