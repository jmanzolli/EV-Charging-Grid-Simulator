# Sustainability article: analysis notebooks

These are the **English-language notebooks for the current daily aggregate study**.
Run the four main notebooks in numerical order, with every code cell executed from top to
bottom in a fresh kernel for each notebook. Notebook 05 is an optional appendix branch.

## Execution order and dependencies

| Order | Notebook | Prerequisite | What it does / generated outputs |
| --- | --- | --- | --- |
| 1 | [01_data_and_day_ahead_forecasting.ipynb](01_data_and_day_ahead_forecasting.ipynb) | Local raw workbook | Cleans records, reconstructs BAU, constructs causal features, fits training-only scalers, trains the 96-output LSTM and issues the 30 frozen daily forecasts. Saves model, scalers, losses, forecasts and cutoff checks under `forecasting/outputs/corrected_30days_profilepeaks_delay60/`. |
| 2 | [02_cost_minimization_30_days.ipynb](02_cost_minimization_30_days.ipynb) | 01 | Optimizes BAU and forecasts for cost with 60-minute postponement and their own original peak caps. Audits the 60 optimization cases and calculates validation/test forecasting metrics, energy errors and peak errors. Uses the same output folder; forecasting indicators are under `article_metrics/`. |
| 3 | [03_cost_vs_peak_minimization.ipynb](03_cost_vs_peak_minimization.ipynb) | 01 → 02 | Adds minimum-peak schedules with cost tie-breaking, using the same inputs and prices. Saves 180 scenario rows, all daily curves, flows and independent minimum-peak certificates under `results/corrected_30days_cost_vs_peak_delay60/`. |
| 4 | [04_postponement_sensitivity.ipynb](04_postponement_sensitivity.ipynb) | 01 → 02 → 03 | Compares 15-, 30- and 60-minute postponement for both inputs and objectives (360 optimized cases). Checks the 60-minute values against step 03. Saves outputs under `results/sensitivity_delay_15_30_60/`. |
| Appendix | [05_daily_model_comparison_appendix.ipynb](05_daily_model_comparison_appendix.ipynb) | 01 only | Compares daily forecasting candidates using validation RMSE for selection and the same 30 test days for reporting. Reuses the frozen LSTM saved in 01 and does not replace the main study's model. Caches fitted candidates and predictions under `forecasting/outputs/daily_model_comparison/`. |

**Main path:** `01 → 02 → 03 → 04`. **Optional branch:** `01 → 05`.
Do not run the archived fixed-ceiling stress test before this workflow: it is not a
prerequisite. Notebook 01 contains the complete training stage needed by the article.
Step 02 loads the exact fixed reference-price vector from the versioned
`Paper Latex/sustainability_mdpi_manuscript/data/reference_day_profiles.csv`;
no earlier BAU-audit output or OMIE-loader notebook is required.

## Local input data

Place the non-versioned source workbook here:

```text
forecasting/input/ev_charging_analysis_output.xlsx
```

The `raw_clean` sheet must provide `start_dt`, `end_dt` and `Energia (Kwh)`.
The workbook is intentionally not distributed with the repository. Obtain the project
source data before running notebook 01. No raw-data redistribution permission is implied.
Duplicate consolidation uses these three fields because persistent session/connector IDs
are absent; exact timestamp overlap and constant mean session power reconstruct the BAU.

## Python environment

The recorded environment is Python 3.12. From the repository root, create a local environment
if needed, then install the analysis dependencies:

```bash
python3.12 -m venv forecasting/.venv
source forecasting/.venv/bin/activate
python -m pip install -r notebooks/article/requirements.txt
python -m ipykernel install --user --name ev-article --display-name "EV Article (Python)"
```

In VS Code, select **EV Article (Python)** (or the matching `forecasting/.venv/bin/python`)
for each notebook. For JupyterLab:

```bash
python -m jupyter lab notebooks/article
```

Notebook 05 additionally needs:

```bash
python -m pip install -r notebooks/article/requirements-model-comparison.txt
```

On macOS, the XGBoost/LightGBM packages require OpenMP. If their import reports a missing
`libomp.dylib`, install `libomp` with the machine's package manager (e.g. `brew install libomp`
when Homebrew is available). The notebook can also use an already installed local runtime
at `forecasting/runtime/libomp.dylib`; that binary remains ignored by Git. It is not required
for notebooks 01–04. The appendix uses chronological stacking implemented with scikit-learn;
`mlxtend` is not a dependency of this workflow.

## Scientific protocol and interpretation

- Training: 13 January 2023–23 August 2025, 954 daily samples.
- Validation: 24 August–6 September 2025, 14 days; selects the LSTM epoch and appendix candidates.
- Test: 7 September–6 October 2025, 30 days; 2,880 quarter-hours.
- All 96 daily predictions are issued together at midnight using only completed-session
  information available then. Model weights and scalers remain frozen throughout evaluation.
- The test dates had been explored earlier; this is a retrospective assessment, not an
  untouched confirmatory sample. Historical training/validation targets retain the study's
  completed-by-first-test-issue policy.
- Each optimization conserves every source block's energy, prohibits anticipation and
  delivery after midnight, and uses the original peak of the same input profile and day.
  BAU and forecasts retain different energy totals and may have different numerical caps.
- The same OMIE reference-price vector of 1 August 2021 is repeated for every test day.
  These are aggregate planning costs, not historical billing or realized forecast savings.
- Language changes affect explanatory text and presentation. Legacy CSV field names remain
  compatible with the original exports; notebook 04 already uses English CSV fields.

## Re-running analyses versus reproducing the published figures

Notebook 01 performs a new fit. It overwrites generated model/forecast artifacts in its
ignored output folder. Record or back up a previous experiment if you need to preserve it.
The seed, split, architecture and hyperparameters are fixed, but numerical training results
can differ with TensorFlow builds and hardware. Notebooks 02–04 use whichever run step 01
produced. Notebook 05 reuses cached candidates if present; choose a fresh `OUT` directory
when you intend to rerun all candidate fits.

The manuscript's **versioned CSVs and figures are the published snapshot**. The notebooks
write analysis outputs under ignored `forecasting/outputs/` and `results/`, rather than
silently replacing that snapshot. Inspect new results before exporting revised article data.

To regenerate the nine final figures *exactly from the saved article data*, use the separate
[figure reproduction guide](../../scripts/article_figures/README.md):

```bash
python scripts/article_figures/build_figures.py
```

This produces `results/article_figures/`, requires no training or solver, and checks its
inputs against the published metrics. The analysis notebooks produce working plots;
`scripts/article_figures/` contains the final article formatting and palette.

## Other notebooks

- [`../conference/`](../conference/): original session-based conference-paper exploration,
  price loading and BAU construction notebooks. Different scientific workflow.
- [`../exploratory/`](../exploratory/): preserved historical trials, seven-day and isolated-day
  studies, the superseded fixed-ceiling test and earlier Portuguese notebooks. Their outputs
  are historical and they are not the article execution order.
- `forecasting/`: original and intermediate forecasting notebooks, kept in their original
  location as model-development history.
- `integration/notebooks/`: intraday/session replay experiments; not prerequisites of the
  daily aggregate Sustainability analysis.

The original notebook paths and their preserved locations are recorded in
[`scripts/article_analysis/notebook_path_map.json`](../../scripts/article_analysis/notebook_path_map.json).
Published numerical results and optimization constraints are not changed by the notebook
organization or English presentation layer.
