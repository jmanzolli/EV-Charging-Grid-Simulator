import numpy as np
import pandas as pd
from loaders.omie import load_omie_price24_xls
from ev_smart_charging import (
    build_model_from_bau, solve_model, extract_solution, plot_results
)

# 1) Load BAU (minute x vehicles, kW)
bau_df = pd.read_excel("Datasets/perfis_minuto_a_minuto_agosto2020.xlsx",
                       sheet_name=0).select_dtypes("number")
bau_df.index = pd.RangeIndex(0, len(bau_df))   # minute rows

print(f"T = {len(bau_df)} minutes | V = {bau_df.shape[1]} vehicles") # Sanity check do BAU  e.g., T=1440, V=100  


# 2) Build price per minute (if you have hourly price)
def expand_hourly_to_T(price24, T):
    price24 = np.asarray(price24, dtype=float)
    hour_idx = (np.floor(np.arange(T) * 24 / T)).astype(int)
    return price24[hour_idx]

"""price24 = pd.read_excel("INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS",
                        sheet_name=0).select_dtypes("number").iloc[:,0].to_numpy()"""

price24 = load_omie_price24_xls("Datasets/INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS").to_numpy()
price24 = price24 / 1000.0  # convert from €/MWh to €/kWh
print("price24 length:", len(price24), "|price24 (EUR/kWh) first/last:", price24[0], price24[-1])


price_minute = pd.Series(expand_hourly_to_T(price24, len(bau_df)), index=bau_df.index)

# 3) Baseload per minute (measured or synthetic). Example synthetic:
feeder_limit_kw = 500.0
p_norm = (price_minute - price_minute.min()) / max(1e-9, (price_minute.max() - price_minute.min()))
baseload = pd.Series((0.4 + 0.6*p_norm) * feeder_limit_kw * 0.7, index=bau_df.index)

# 4) Build & solve
m = build_model_from_bau(
    bau_df=bau_df,
    price_minute=price_minute,
    baseload=baseload,
    feeder_limit_kw=feeder_limit_kw,
    pmax_kw=None,             # or dict per vehicle
    dt_minutes=1,
    min_on_threshold=1e-6
)
res = solve_model(m, preferred_solvers=("gurobi","glpk","cbc"))

# 5) Results
p_opt, x_opt, kpi = extract_solution(m)
print(kpi)  # total_cost_usd, system_peak_kw, per-vehicle E and K

# 6) Plots (also saves PNGs when you pass a prefix)
from pathlib import Path

out_dir = Path("results")
out_dir.mkdir(exist_ok=True)

save_prefix = str(out_dir / "coimbra_day1")
plot_results(m, p_opt, x_opt, save_prefix=save_prefix)

# If you want to display figures interactively:
import matplotlib.pyplot as plt
plt.show()
