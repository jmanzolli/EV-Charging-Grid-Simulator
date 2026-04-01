import numpy as np
import pandas as pd

from loaders.omie import load_omie_price24_xls
from ev_smart_charging import build_model_from_bau, solve_model, extract_solution, plot_results


# ---------- Config ----------
DAY = "2025-02-28"  # <-- muda para o dia que guardaste no notebook 05

BAU_PATH = f"Datasets/bau_by_connector_{DAY}.parquet"
OMIE_XLS_PATH = "Datasets/INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS"

FEEDER_LIMIT_KW = 500.0
BASELOAD_KW = 150.0  # por agora constante; podes trocar por um perfil real depois

DT_MINUTES = 1
MIN_ON_THRESHOLD = 1e-6


# ---------- Helpers ----------
def expand_hourly_to_T(price24, T):
    price24 = np.asarray(price24, dtype=float)
    hour_idx = (np.floor(np.arange(T) * 24 / T)).astype(int)
    return price24[hour_idx]


# ---------- 1) Load BAU (minute x connectors) ----------
bau_df = pd.read_parquet(BAU_PATH)

# O modelo do colega usa index 0..T-1
bau_df.index = pd.RangeIndex(0, len(bau_df))

print("BAU shape:", bau_df.shape)
print("BAU peak (kW):", float(bau_df.sum(axis=1).max()))
print("BAU energy (kWh):", float(bau_df.sum(axis=1).sum() / 60.0))


# ---------- 2) Price per minute ----------
price24_eur_per_mwh = load_omie_price24_xls(OMIE_XLS_PATH).to_numpy()

# converter para EUR/kWh
price24_eur_per_kwh = price24_eur_per_mwh / 1000.0

price_minute = pd.Series(
    expand_hourly_to_T(price24_eur_per_kwh, len(bau_df)),
    index=bau_df.index
)

print("Price24 length:", len(price24_eur_per_kwh), "| first/last:",
      float(price24_eur_per_kwh[0]), float(price24_eur_per_kwh[-1]))


# ---------- 3) Baseload & feeder headroom ----------
baseload = pd.Series(BASELOAD_KW, index=bau_df.index)


# ---------- 4) Per-connector Pmax (defensável: max observado no BAU) ----------
pmax_kw = {col: float(max(1e-3, bau_df[col].max())) for col in bau_df.columns}


# ---------- 5) Build & solve ----------
m = build_model_from_bau(
    bau_df=bau_df,
    price_minute=price_minute,
    baseload=baseload,
    feeder_limit_kw=FEEDER_LIMIT_KW,
    pmax_kw=pmax_kw,
    dt_minutes=DT_MINUTES,
    min_on_threshold=MIN_ON_THRESHOLD
)

#res = solve_model(m, preferred_solvers=("gurobi", "glpk", "cbc"))
res = solve_model(m, preferred_solvers=["gurobi"])

print("Status:", res.solver.status, "| Termination:", res.solver.termination_condition)


# ---------- 6) Results ----------
p_opt, x_opt, kpi = extract_solution(m)
print(kpi)

# Comparação de custo BAU vs OPT
dt_h = DT_MINUTES / 60.0
bau_cost = float((bau_df.sum(axis=1) * price_minute * dt_h).sum())
opt_cost = float(kpi["total_cost_usd"])  # “currency units” (EUR se price está em EUR/kWh)

print("BAU cost:", bau_cost)
print("OPT cost:", opt_cost)
print("Saving:", bau_cost - opt_cost)

print("BAU peak (kW):", float(bau_df.sum(axis=1).max()))
print("OPT peak (kW):", float(p_opt.sum(axis=1).max()))


# ---------- 7) Plots ----------
plot_results(m, p_opt, x_opt, save_prefix=f"results_{DAY}")
import matplotlib.pyplot as plt
plt.show()
