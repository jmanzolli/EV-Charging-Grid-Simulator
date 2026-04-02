# EV Charging Flexibility and Tariff Analysis

This repository studies smart charging for a public EV charging hub using real charging-session data from Coimbra, Portugal.

## What the code does

The main workflow compares:

1. `business_as_usual`: observed charging sessions reconstructed from the raw data.
2. `optimized_fixed_window`: observed start and end times are preserved, but charging power is optimized for energy cost.
3. `optimized_flex_30min` and `optimized_flex_60min`: observed start times are preserved and the charging window may extend by 30 or 60 minutes.
4. `peakmin_fixed_window` and `peakmin_flex_60min`: observed start times are preserved, but the objective shifts toward reducing the aggregate EV charging peak as much as possible.

The optimization is formulated as a Pyomo model and evaluates both cost-oriented and peak-oriented dispatch under:

- per-session energy requirements,
- connector power limits,
- fixed observed start times,
- scenario-specific end-time flexibility,
- feeder headroom defined by EV demand plus a representative weekday baseload,
- optional peak-minimization using an auxiliary daily-peak variable.

The repository also evaluates a flat retail tariff for EV users equal to the average daily TOU energy price and reports:

- user-side willingness under the flat tariff versus direct TOU charging,
- operator procurement cost and margin,
- the extra economic room created by flexibility,
- tariff-sensitivity curves for charger-owner profitability.

The pandapower validation layer is used to compare scenarios not only economically but also in terms of:

- transformer loading,
- time spent above a loading threshold,
- minimum low-voltage bus voltage.

## Main entry point

Run:

```bash
MPLCONFIGDIR=/tmp/matplotlib python3 paper_analysis.py
```

This generates:

- scenario outputs in [results/paper_analysis](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/results/paper_analysis)
- paper-ready figures and tables in [Paper Latex/generated](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/generated)

## Paper build

Compile the manuscript with:

```bash
cd "Paper Latex"
latexmk -pdf conference_101719.tex
```

The compiled PDF is:

- [conference_101719.pdf](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/conference_101719.pdf)

## Important files

- [paper_analysis.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/paper_analysis.py): end-to-end analysis driver
- [ev_smart_charging_sessions.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/ev_smart_charging_sessions.py): session-based optimization model
- [loaders/sessions.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/loaders/sessions.py): robust session loader for CSV/parquet data
- [loaders/omie.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/loaders/omie.py): OMIE price loader
- [grid_validation.py](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/grid_validation.py): pandapower-based feeder validation
- [Paper Latex/conference_101719.tex](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Paper%20Latex/conference_101719.tex): manuscript source

## Current study setup

- Charging sessions: [Datasets/sessions_clean.csv](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/sessions_clean.csv)
- Price profile: [Datasets/INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS)
- Baseload workbook: [Datasets/perfis_minuto_a_minuto_agosto2020.xlsx](/Users/natomanzolli/Documents/GitHub/EV-Charging-Grid-Simulator/Datasets/perfis_minuto_a_minuto_agosto2020.xlsx)
- Default study day: `2025-02-28`
- Multi-day sample: the three busiest days found in the cleaned session table

## Notes

- The current paper workflow uses the OMIE daily price file available in the repository, which is a representative daily TOU profile rather than a same-day market file for each charging day.
- The older notebooks remain useful for exploration, but the recommended reproducible workflow is now `paper_analysis.py`.
