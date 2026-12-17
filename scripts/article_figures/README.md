# Reproduce the Sustainability article figures

This folder contains the final plotting code for the nine figures actually referenced by
`Paper Latex/sustainability_mdpi_manuscript/main.tex`. The scripts preserve the BAU labels,
conference palette, side-by-side validation/test scatter plots, single-panel training loss,
external scheduling legends, and price overlays of the published draft.

## Quick start

From the repository root, with Python 3.12:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r scripts/article_figures/requirements.txt
python scripts/article_figures/build_figures.py
```

If the existing forecasting environment is already installed, use it instead:

```bash
forecasting/.venv/bin/python scripts/article_figures/build_figures.py
```

The default output is `results/article_figures/`, which is ignored by Git. It contains nine
PDFs, nine PNGs, the framework SVG, and `figure_build_manifest.json`. No tracked figure or
manuscript is overwritten by the default command. Paths to the input data are resolved
relative to the script, rather than the shell's working directory.

List the available figure names or render a subset:

```bash
python scripts/article_figures/build_figures.py --list
python scripts/article_figures/build_figures.py --only training_loss forecast_scatter
python scripts/article_figures/build_figures.py --output-dir /tmp/ev-article-figures
```

## Figures, input data and definitions

All input filenames below are relative to
`Paper Latex/sustainability_mdpi_manuscript/data/`.

| Figure stem / Python module | Versioned inputs | What is plotted |
| --- | --- | --- |
| `methodological_framework` | `training_protocol.json` validates the fixed study dates; layout/text are in the module | Methodological diagram; 60 min is the reference scheduling case; sensitivity is documented separately in the article. |
| `training_loss` | `training_history.csv` | Actual TensorFlow Huber losses on standardized targets for each epoch, training and validation on the same axis. Saved weights are from epoch 30, although training continued to epoch 40. |
| `forecast_scatter` | `validation_test_profiles.csv` | All 1,344 validation and 2,880 test pairs: BAU on x, daily LSTM forecast on y. The diagonal is exact agreement. |
| `temporal_daily_energy` | `temporal_daily_energy.csv` | Daily energy, BAU and LSTM, across 954 training, 14 validation and 30 test days, in separate panels. Training predictions are in-sample predictions from the final fitted model. |
| `temporal_test_power` | `temporal_test_power.csv` | All 2,880 test quarter-hours, in six consecutive five-day panels with a common power scale. |
| `daily_errors` | `daily_metrics.csv` | Distributions of daily forecast-minus-BAU energy and peak errors for LSTM and the two causal historical references. |
| `cost_peak_thirty_days` | `cost_peak_all_scenarios.csv` | Original, cost-minimized and peak-minimized daily outcomes, separately for BAU and forecast demand, with 60-minute postponement. |
| `delay_sensitivity` | `delay_sensitivity_summary.csv` | Mean daily cost and mean daily peak across 15-, 30- and 60-minute postponement bounds, for both objectives and inputs. |
| `cost_peak_oct06` | `reference_day_profiles.csv` | Original and optimized quarter-hour curves on 6 October 2025, separated by objective and demand input; the unchanged reference price uses the right axis. |

Every module exposes `render(data_dir, output_dir)`, `INPUTS` and `RC`. Use the common runner
so that the backend, style reset, data validation and build manifest are applied consistently.
The nine-figure registry is checked against the actual figure references in `main.tex`;
unused legacy exports such as `example_oct06` and `thirty_days` are not required by the article.

Energy is the sum of quarter-hour power multiplied by 0.25 hours. A daily peak is the maximum
mean quarter-hour EV power within that day. A mean daily peak is not the maximum over the
whole month. The price is the fixed OMIE reference vector of 1 August 2021, not the actual
September–October 2025 price history. BAU and LSTM preserve their own energy totals and
original peak caps; the forecast-based results are plans, not execution on actual demand.

## Where these inputs came from

The plotting code reads the derived, versioned data as-is; it does not train a model, infer
new forecasts, solve an LP, edit the article, or read ignored `forecasting/outputs/` folders.
The current English analysis notebooks are under `notebooks/article/`:

1. `01_data_and_day_ahead_forecasting.ipynb`: corrected records, causal inputs and daily LSTM training.
2. `02_cost_minimization_30_days.ipynb`: own-peak cost schedules and forecasting metrics.
3. `03_cost_vs_peak_minimization.ipynb`: peak minimization with cost tie-breaking.
4. `04_postponement_sensitivity.ipynb`: the 15/30/60-minute sensitivity.
5. `05_daily_model_comparison_appendix.ipynb`: optional appendix comparison; requires step 1 only.

See the [analysis execution guide](../../notebooks/article/README.md). Historical originals,
including the superseded fixed-ceiling experiment, are preserved under `notebooks/exploratory/`;
they are not prerequisites for the current workflow.

The added `training_history.csv` is the recorded history of the frozen LSTM, and
`reference_day_profiles.csv` is the exact six-curve export used by the final reference-day
figure. The temporal CSVs contain the already computed final-model predictions.
Regenerating these *analysis results* from raw sessions is a separate workflow requiring
the local workbook and modelling environment. Re-rendering the article figures requires
only the three plotting dependencies and this Git checkout.

## Validation and reproducibility

Before rendering, the runner verifies the epoch selection; validation/test RMSE; sample
counts; temporal continuity; agreement between daily test energy and quarter-hour profiles;
energy preservation and original-peak ceilings in the 60-minute scheduling data; and
consistent energy across sensitivity bounds. The build manifest records package versions,
SHA-256 hashes of each figure's inputs and module, output hashes, and any plotting warnings.
The limited validation-period date range may trigger a harmless Matplotlib AutoDateLocator
warning; its warning is recorded without altering the underlying dates or values.

Use the pinned dependencies to match the original rendering environment. The study inputs
and numerical values are fixed. PDF creation dates, font/rendering differences and package
versions can change output bytes without changing the plotted results; the manifest is an
audit record, not a promise of byte-identical PDFs across platforms.

## Replace the manuscript figures and compile

First inspect the default output. To replace the existing figures with the regenerated files:

```bash
python scripts/article_figures/build_figures.py \
  --output-dir "Paper Latex/sustainability_mdpi_manuscript/figures"
```

Existing tracked figures remain tracked despite the repository-wide PDF/PNG ignore rules.
The local `figure_build_manifest.json` is a generated audit artifact; keep it in `results/`
or explicitly choose to version it when updating article artifacts.

In Overleaf, upload the regenerated files into the existing project's `figures/` folder,
replace files with the same names, and recompile `main.tex` with pdfLaTeX. No model is run
by Overleaf. To compile locally with a complete TeX installation:

```bash
cd "Paper Latex/sustainability_mdpi_manuscript"
latexmk -pdf -interaction=nonstopmode -halt-on-error main.tex
```

The article uses the supplied `Definitions/mdpi.cls` and `references.bib` with the MDPI
BibTeX style. Building figures does not require LaTeX, TensorFlow, a solver, or XGBoost.
