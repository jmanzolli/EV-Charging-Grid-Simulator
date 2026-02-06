import numpy as np
import pandas as pd

from loaders.omie import load_omie_price24_xls
#from loaders.bau import build_bau_loader as bau_loader

from ev_smart_charging import (
    build_model_from_bau, solve_model, extract_solution, plot_results
)
# 0) ---------- Config ----------
DAY = "2024-10-18" 

BAU_PATH = f"Datasets/bau_by_connector_{DAY}.parquet"


OMIE_XLS_PATH = "Datasets/INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS"

FEEDER_LIMIT_KW = 500.0
BASELOAD_KW = 150.0  # por agora constante; podes trocar por um perfil real depois

DT_MINUTES = 1
MIN_ON_THRESHOLD = 1e-6



# 1) Load BAU (minute x vehicles, kW)

bau_df = pd.read_excel("Datasets/perfis_minuto_a_minuto_agosto2020.xlsx",
                       sheet_name=0).select_dtypes("number")
bau_df.index = pd.RangeIndex(0, len(bau_df))   # minute rows

bau_df = pd.read_parquet(BAU_PATH)


print(f"T = {len(bau_df)} minutes | V = {bau_df.shape[1]} vehicles") # Sanity check do BAU  e.g., T=1440, V=100  
print("BAU shape:", bau_df.shape)
print("BAU peak (kW):", float(bau_df.sum(axis=1).max()))
print("BAU energy (kWh):", float(bau_df.sum(axis=1).sum() / 60.0))

# 2) Build price per minute (if you have hourly price)
def expand_hourly_to_T(price24, T):
    price24 = np.asarray(price24, dtype=float)
    hour_idx = (np.floor(np.arange(T) * 24 / T)).astype(int)
    return price24[hour_idx]

"""price24 = pd.read_excel("INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS",
                        sheet_name=0).select_dtypes("number").iloc[:,0].to_numpy()"""

price24_eur_per_mwh = load_omie_price24_xls(OMIE_XLS_PATH).to_numpy()
price24_eur_per_kwh = price24_eur_per_mwh / 1000.0  # convert from €/MWh to €/kWh
price_minute = pd.Series(expand_hourly_to_T(price24_eur_per_kwh, len(bau_df)), index=bau_df.index)
print("price24 length:", len(price24_eur_per_kwh), "|price24 (EUR/kWh) first/last:", price24_eur_per_kwh[0], price24_eur_per_kwh[-1])

# 3) Baseload per minute (measured or synthetic). Example synthetic:
feeder_limit_kw = FEEDER_LIMIT_KW
p_norm = (price_minute - price_minute.min()) / max(1e-9, (price_minute.max() - price_minute.min()))
baseload = pd.Series((0.4 + 0.6*p_norm) * feeder_limit_kw * 0.7, index=bau_df.index)

# 4) Build & solve
m = build_model_from_bau(
    bau_df=bau_df,
    price_minute=price_minute,
    baseload=baseload,
    feeder_limit_kw=feeder_limit_kw,
    pmax_kw=None,             # or dict per vehicle
    dt_minutes=DT_MINUTES,
    min_on_threshold=MIN_ON_THRESHOLD
)
res = solve_model(m, preferred_solvers=("gurobi","glpk","cbc"))

print("Status:", res.solver.status, "| Termination:", res.solver.termination_condition)

# 5) Results
p_opt, x_opt, kpi = extract_solution(m)
print(kpi)  # total_cost_eur, system_peak_kw, per-vehicle E and K

# 6) Plots (also saves PNGs when you pass a prefix)
from pathlib import Path

out_dir = Path("results")
out_dir.mkdir(exist_ok=True)

#save_prefix = str(out_dir / "coimbra_day1")
plot_results(m, p_opt, x_opt, save_prefix= f"{out_dir}/coimbra_{DAY}")

# If you want to display figures interactively:
import matplotlib.pyplot as plt
plt.show()
