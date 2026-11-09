# Coimbra LSTM — manual Jupyter run

## Contents

- `LSTM_Coimbra_Original_vs_Optimized_V2_raw_clean.ipynb`: V2 using `raw_clean`
- `input/ev_charging_analysis_output.xlsx`: V2 input workbook
- `requirements.txt`: Python dependencies

## Run

1. Open a terminal in this folder.
2. Create or activate a Python environment.
3. Copy the local V2 workbook to `input/ev_charging_analysis_output.xlsx` and run `pip install -r requirements.txt`.
4. Open the notebook in Jupyter and run all cells in order.

The default forecast date is **2025-10-06**. To test another date, change `FORECAST_DAY` in the configuration cell. The source data must cover the complete date.

The final chart shows actual load, the baseline LSTM, and the optimized LSTM. The optimized workflow uses a chronological split, training-only scaling, leakage-safe lag and rolling features, three candidate architectures, and validation-based selection. The final cell creates `outputs` with the plot, CSV files, configuration, and trained models.

Previous results for 2025-10-06: baseline LSTM, MAE 6.575 kW and RMSE 7.919 kW; optimized LSTM, MAE 5.257 kW and RMSE 6.813 kW. Minor differences may occur across hardware and TensorFlow versions.
