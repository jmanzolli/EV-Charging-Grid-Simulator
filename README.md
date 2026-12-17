# EV Charging Grid Simulator

This repository studies smart charging for a public EV charging hub using real charging-session data from Coimbra, Portugal. The current codebase combines three layers:

- data loading and preprocessing for charging sessions, OMIE electricity prices, and representative baseload profiles,
- Pyomo-based optimization models for EV charging rescheduling,
- pandapower-based validation of grid impacts such as transformer loading and low-voltage bus voltage.

The main reproducible workflow is centered on [paper_analysis.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/paper_analysis.py). It generates the summary tables and figures used by the paper material under [Paper Latex/generated](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated) and stores analysis results in [results/paper_analysis](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/results/paper_analysis).

## Repository Purpose

The repository evaluates how EV charging flexibility changes three things at the same time:

- charging procurement cost under time-varying energy prices,
- aggregate EV peak demand at the charging hub,
- local grid stress indicators derived from a simplified feeder model.

It also evaluates a flat retail tariff for EV users, comparing customer willingness and operator margin against direct time-of-use charging costs.

## Current Main Workflow

The current paper workflow compares six operating modes:

1. `business_as_usual`
	 Observed sessions reconstructed from the cleaned session table.
2. `optimized_fixed_window`
	 Session start and end windows stay fixed, but charging power is optimized for cost.
3. `optimized_flex_30min`
	 Session start is preserved and the charging window may extend by 30 minutes.
4. `optimized_flex_60min`
	 Session start is preserved and the charging window may extend by 60 minutes.
5. `peakmin_fixed_window`
	 Fixed window, but the objective shifts from cost minimization to daily EV peak minimization.
6. `peakmin_flex_60min`
	 Peak minimization with up to 60 minutes of extra flexibility.

At the modeling level, the session-based formulation enforces:

- per-session energy delivery,
- per-session maximum charging power,
- minute-level availability windows,
- feeder headroom equal to feeder limit minus representative baseload,
- optional preserved start minute,
- optional system peak minimization through an auxiliary peak variable.

The paper workflow then computes:

- procurement cost by scenario,
- cost change relative to BAU,
- aggregate EV peak,
- delayed-session share and average delay,
- reduced-power-session share and average power reduction,
- customer willingness under a flat tariff,
- operator break-even and tariff sensitivity,
- transformer loading and minimum voltage metrics from pandapower.

## Main Entry Point

Run the end-to-end paper analysis from the repository root:

```bash
MPLCONFIGDIR=/tmp/matplotlib python3 paper_analysis.py
```

This script:

- loads charging sessions from [Datasets/sessions_clean.csv](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/sessions_clean.csv),
- loads a 24-hour OMIE price vector from [Datasets/INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS),
- builds weekday baseload profiles from [Datasets/perfis_minuto_a_minuto_agosto2020.xlsx](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/perfis_minuto_a_minuto_agosto2020.xlsx),
- solves the optimization scenarios,
- validates the resulting aggregate load profiles with pandapower,
- exports CSV summaries to [results/paper_analysis](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/results/paper_analysis),
- exports paper-ready plots and LaTeX tables to [Paper Latex/generated](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated).

The committed metadata in [results/paper_analysis/run_metadata.json](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/results/paper_analysis/run_metadata.json) indicates the current detailed study day is `2025-02-28`, and the multi-day sample is built from the busiest days found in the cleaned session table.

## Setup

The repository does not currently include a locked dependency file, so environment setup is manual.

Create a virtual environment and install the Python packages used by the current workflow:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install numpy pandas matplotlib seaborn pyomo pandapower openpyxl xlrd pyarrow
```

Important notes:

- `pyomo` requires an external solver. The code tries solvers in this order depending on the script: typically `gurobi`, then `glpk`, and in some older code paths `cbc`.
- If no MILP solver is available, optimization will fail even if all Python packages are installed.
- `pyarrow` is only needed for older parquet-based workflows.
- `openpyxl` and `xlrd` are useful for the Excel inputs used throughout the repository.

## Solver Expectations

The optimization models are mixed-integer linear programs.

- The session-based model in [ev_smart_charging_sessions.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/ev_smart_charging_sessions.py) is the model used by the current paper workflow.
- The older BAU-matrix model in [ev_smart_charging.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/ev_smart_charging.py) is still present for earlier experiments.
- The repository is easiest to run if `gurobi` is available, but the code also attempts open-source solvers where configured.

## Data Inputs

The main input datasets under [Datasets](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets) are:

- [Datasets/sessions_clean.csv](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/sessions_clean.csv)
	Cleaned EV charging sessions used by the current paper workflow. It contains session timestamps, connector identifiers, delivered energy, session power information, and a unique `session_id`.
- [Datasets/INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS)
	OMIE daily price file used to build the representative hourly price profile.
- [Datasets/perfis_minuto_a_minuto_agosto2020.xlsx](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/perfis_minuto_a_minuto_agosto2020.xlsx)
	Minute-resolution baseload workbook used to construct weekday representative profiles.
- [Datasets/Carregamentos_Coimbra.XLSX](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/Carregamentos_Coimbra.XLSX)
	Raw charging data source used in the exploratory notebook pipeline.
- [Datasets/INT_MERCADO_DIARIO_MIN_MAX_2_01_08_2021_31_08_2021.XLS](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/INT_MERCADO_DIARIO_MIN_MAX_2_01_08_2021_31_08_2021.XLS)
	Additional market data file kept in the repository for related exploration.
- [Datasets/energia_diaria_agosto2020.xlsx](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/energia_diaria_agosto2020.xlsx)
	Additional energy-related input workbook used during earlier data exploration.

## Generated Outputs

### Analysis outputs

The current analysis driver writes the following files to [results/paper_analysis](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/results/paper_analysis):

- [results/paper_analysis/scenario_summary.csv](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/results/paper_analysis/scenario_summary.csv)
	Single-day scenario comparison including cost, peak, flexibility, tariff, and grid metrics.
- [results/paper_analysis/multiday_summary.csv](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/results/paper_analysis/multiday_summary.csv)
	Multi-day comparison across the busiest sampled days.
- [results/paper_analysis/customer_willingness.csv](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/results/paper_analysis/customer_willingness.csv)
	Session-level customer comparison between BAU time-of-use charging cost and the flat tariff.
- [results/paper_analysis/tariff_sensitivity.csv](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/results/paper_analysis/tariff_sensitivity.csv)
	Sensitivity sweep of operator margin versus flat tariff.
- [results/paper_analysis/run_metadata.json](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/results/paper_analysis/run_metadata.json)
	Run metadata such as the detail day and multi-day sample.

The folder currently also contains [results/paper_analysis/operator_economics.csv](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/results/paper_analysis/operator_economics.csv), which appears to be a previously generated artifact kept with the committed results.

### Paper-ready figures and tables

The current workflow writes figures and LaTeX tables to [Paper Latex/generated](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated), including:

- [Paper Latex/generated/aggregate_profiles.pdf](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated/aggregate_profiles.pdf)
- [Paper Latex/generated/peak_comparison.pdf](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated/peak_comparison.pdf)
- [Paper Latex/generated/tariff_sensitivity.pdf](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated/tariff_sensitivity.pdf)
- [Paper Latex/generated/multiday_summary.pdf](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated/multiday_summary.pdf)
- [Paper Latex/generated/customer_summary.tex](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated/customer_summary.tex)
- [Paper Latex/generated/grid_summary.tex](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated/grid_summary.tex)
- [Paper Latex/generated/operations_summary.tex](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated/operations_summary.tex)
- [Paper Latex/generated/tariff_sensitivity.tex](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated/tariff_sensitivity.tex)
- [Paper Latex/generated/multiday_summary.tex](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated/multiday_summary.tex)

Some PNG versions of the figures are also present in the same folder.

## Paper Build

The LaTeX manuscript source is in [Paper Latex/conference_101719.tex](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/conference_101719.tex).

Compile it with:

```bash
cd "Paper Latex"
latexmk -pdf conference_101719.tex
```

The generated tables from [Paper Latex/generated](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated) are intended to be included by the manuscript.

## Code Structure

### Core analysis and modeling

- [paper_analysis.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/paper_analysis.py)
	End-to-end driver for the current paper workflow. Defines scenarios, computes single-day and multi-day summaries, builds tariff sensitivity, creates plots, and writes LaTeX tables.
- [ev_smart_charging_sessions.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/ev_smart_charging_sessions.py)
	Session-based smart charging optimization model used by the current workflow.
- [grid_validation.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/grid_validation.py)
	Simplified pandapower validation layer that evaluates aggregate EV schedules plus baseload on a two-bus transformer model.

### Data loaders

- [loaders/sessions.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/loaders/sessions.py)
	Loads and cleans session data from CSV or parquet and converts timestamps into model-ready minute indices.
- [loaders/omie.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/loaders/omie.py)
	Extracts the 24-hour OMIE price vector from the Excel input.
- [loaders/bau.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/loaders/bau.py)
	Builds a minute-resolution BAU matrix from session-level data for older workflows.

### Legacy and exploratory scripts

- [main.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/main.py)
	Older paper-ready script based on the BAU matrix formulation in [ev_smart_charging.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/ev_smart_charging.py).
- [main_sessions.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/main_sessions.py)
	Older session-based script with plotting helpers and a more manual execution path than [paper_analysis.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/paper_analysis.py).
- [main_test.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/main_test.py)
	Experimental script for testing the BAU-matrix workflow.
- [ev_smart_charging.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/ev_smart_charging.py)
	Earlier optimization model built from BAU minute-by-connector matrices instead of explicit session windows.

## Notebooks

The notebook folder documents the evolution of the project from data exploration to the current paper workflow:

- [notebooks/00_build_omie_loader_step_by_step.ipynb](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/notebooks/00_build_omie_loader_step_by_step.ipynb)
	Step-by-step development of the OMIE price loader.
- [notebooks/01_explore_omie_prices.ipynb](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/notebooks/01_explore_omie_prices.ipynb)
	Exploratory analysis of OMIE prices.
- [notebooks/02_explore_bau_profiles.ipynb](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/notebooks/02_explore_bau_profiles.ipynb)
	Exploration of baseline charging behavior.
- [notebooks/03_explore_charging_sessions..ipynb](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/notebooks/03_explore_charging_sessions..ipynb)
	Session-level exploration and inspection.
- [notebooks/04_buil_BAU_per_minute.ipynb](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/notebooks/04_buil_BAU_per_minute.ipynb)
	Construction of minute-resolution BAU signals.
- [notebooks/05_build_bau_by_connector.ipynb](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/notebooks/05_build_bau_by_connector.ipynb)
	Connector-level BAU construction for the older matrix-based optimization approach.
- [notebooks/06_paper_figures.ipynb](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/notebooks/06_paper_figures.ipynb)
	Paper-oriented figure work.
- [notebooks/teste.ipynb](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/notebooks/teste.ipynb)
	Scratch notebook.

For reproducible runs, prefer [paper_analysis.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/paper_analysis.py) over the notebooks.

## Methodology Summary

At a high level, the current workflow proceeds as follows:

1. Load and clean charging sessions for a study day.
2. Clip sessions to the 24-hour horizon and derive minute indices, energy, and maximum power.
3. Expand OMIE hourly prices to minute resolution.
4. Build representative weekday baseload profiles from the historical workbook.
5. Reconstruct the BAU charging schedule.
6. Set feeder capacity to the observed combined BAU-plus-baseload maximum for the detail day.
7. Solve each optimization scenario.
8. Validate resulting aggregate loads with pandapower on a simplified transformer model.
9. Summarize customer, operator, operational, and grid outcomes.
10. Export CSV summaries, figures, and LaTeX tables.

## Assumptions and Caveats

- The current paper workflow uses a representative OMIE daily profile stored in the repository, not a same-day market file for every analyzed charging day.
- Grid validation is intentionally simplified. The pandapower model is a compact two-bus network with one transformer, designed for relative scenario comparison rather than full feeder replication.
- The repository contains both current and older workflows. If you want the most complete and reproducible path, use [paper_analysis.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/paper_analysis.py).
- Some committed result files may be artifacts from earlier runs and not all are necessarily regenerated by the latest version of the main script.

## Recommended Starting Points

- If you want to reproduce the paper analysis, start with [paper_analysis.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/paper_analysis.py).
- If you want to understand the optimization model, read [ev_smart_charging_sessions.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/ev_smart_charging_sessions.py).
- If you want to understand how sessions are cleaned and clipped to a daily horizon, read [loaders/sessions.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/loaders/sessions.py).
- If you want the manuscript source, use [Paper Latex/conference_101719.tex](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/conference_101719.tex).

## Forecast-driven charging replay

The LSTM notebook, saved models, and the 6 October 2025 forecast are in
[forecasting](forecasting/README.md). The [integration notebook](integration/notebooks/01_forecast_optimization_integration.ipynb)
analyses the forecast residual for the full test day and replays the 14:00
decision. To run that decision from the repository root with the optimizer's
Python environment and a configured MILP solver:

```bash
python -m integration.run_snapshot
```

Place the local source workbook at
`forecasting/input/ev_charging_analysis_output.xlsx` or pass `--sessions`.
Pass `--forecast` to use a fresh notebook export. The runner takes the
`Optimized LSTM` prediction for the next quarter-hour and reserves
`max(0, hub forecast - known reference demand)` kW for its 15 minutes.
It subtracts this reserve from feeder headroom via the existing optimizer.

The snapshot is a historical replay. It uses observed departure and
average power to estimate remaining session energy, and uses the existing
reference tariff and baseload profiles. It optimizes only sessions active
at the issue time and applies no extra reserve or EV peak cap. The forecast
covers one target interval per decision.

### Full-day rolling replay

Run the final cell in the integration notebook, or run
`python -m integration.run_day` from the repository root. The replay commits
only the first 15 minutes of each plan and carries the remaining energy
into the next decision. Between decisions, new arrivals charge at the
observed average rate and become controllable at the next decision. The
replay assumes observed departures and energy requirements are known.

The next interval's reserve is the forecast residual with zero additional
margin. At the next decision it is reduced by the reference demand of
sessions that have since become known. Where the input ends at 23:45, no
forecast-based reserve is planned for the following midnight. The day's
first interval starts with zero carried reserve.

The replay writes `rolling_schedule_YYYY-MM-DD.csv` and
`rolling_decisions_YYYY-MM-DD.csv` to `results/integration/`. The schedule
reports estimated realized load using the replay's observed arrival
reference. The reserve is a planning constraint and is recorded separately.

## Sustainability manuscript: reproduce the final figures

The current manuscript and its derived data are in
[Paper Latex/sustainability_mdpi_manuscript](Paper%20Latex/sustainability_mdpi_manuscript).
The [final figure scripts and reproduction guide](scripts/article_figures/README.md)
generate all nine figures referenced by the article, using only versioned data:

```bash
python -m pip install -r scripts/article_figures/requirements.txt
python scripts/article_figures/build_figures.py
```

Outputs go to the ignored `results/article_figures/` directory. This step re-renders
saved analysis results; it does not retrain the forecast or rerun optimization.
