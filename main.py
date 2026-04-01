# main.py (paper-ready)
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from pyomo.environ import value

from loaders.omie import load_omie_price24_xls
from ev_smart_charging import build_model_from_bau, solve_model, extract_solution, plot_results
from grid_validation import validate_timeseries


# -----------------------------
# Helpers
# -----------------------------
def expand_hourly_to_T(price24: np.ndarray, T: int) -> np.ndarray:
    """Expand 24 hourly values to T minutes (e.g., 1440)."""
    price24 = np.asarray(price24, dtype=float)
    hour_idx = (np.floor(np.arange(T) * 24 / T)).astype(int)
    return price24[hour_idx]


def plot_bau_vs_opt_with_price(
    t_hours: np.ndarray,
    bau_kw: pd.Series,
    opt_kw: pd.Series,
    price: pd.Series,
    sys_peak_limit_kw: float | None,
    out_png: Path,
    title: str = "Aggregate EV Power: BAU vs Optimized",
):
    """Paper-ready: BAU vs OPT power + price on secondary axis + optional peak cap."""
    fig, ax1 = plt.subplots(figsize=(10, 5))

    ax1.plot(t_hours, bau_kw.values, label="BAU", linewidth=2.0)
    ax1.plot(t_hours, opt_kw.values, label="OPT", linewidth=2.0)

    if sys_peak_limit_kw is not None:
        ax1.axhline(sys_peak_limit_kw, linestyle="--", linewidth=1.6, label="Peak cap")

    ax1.set_xlabel("Hour")
    ax1.set_ylabel("Aggregate EV power (kW)")
    ax1.set_xlim(0, 24)
    ax1.grid(alpha=0.2)
    ax1.legend(loc="upper left", frameon=False)

    ax2 = ax1.twinx()
    ax2.step(t_hours, price.values, where="post", linestyle=":", linewidth=1.6)
    ax2.set_ylabel("Energy price (EUR/kWh)")

    ax1.set_title(title)
    plt.tight_layout()
    fig.savefig(out_png, dpi=220)
    plt.close(fig)


def plot_trafo_loading(
    t_hours: np.ndarray,
    trafo_bau_pct: pd.Series,
    trafo_opt_pct: pd.Series,
    out_png: Path,
    title: str = "Transformer Loading: BAU vs OPT",
):
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.plot(t_hours, trafo_bau_pct.values, label="BAU", linewidth=2.0)
    ax.plot(t_hours, trafo_opt_pct.values, label="OPT", linewidth=2.0)
    ax.set_xlabel("Hour")
    ax.set_ylabel("Trafo loading (%)")
    ax.set_xlim(0, 24)
    ax.grid(alpha=0.2)
    ax.legend(frameon=False)
    ax.set_title(title)
    plt.tight_layout()
    fig.savefig(out_png, dpi=220)
    plt.close(fig)


def plot_voltage_min(
    t_hours: np.ndarray,
    v_bau_pu: pd.Series,
    v_opt_pu: pd.Series,
    out_png: Path,
    title: str = "Minimum Bus Voltage: BAU vs OPT",
):
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.plot(t_hours, v_bau_pu.values, label="BAU", linewidth=2.0)
    ax.plot(t_hours, v_opt_pu_pu.values, label="OPT", linewidth=2.0)  # typo guard below


# -----------------------------
# Config
# -----------------------------
DAY = "2024-10-18"
BAU_PATH = Path(f"Datasets/bau_by_connector_{DAY}.parquet")
OMIE_XLS_PATH = Path("Datasets/INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS")

FEEDER_LIMIT_KW = 450.0
DT_MINUTES = 1
MIN_ON_THRESHOLD = 1e-6

# Buffers / knobs (change here)
BUFFER_PEAK = 0.0     # peak cap: sys_peak_limit = BAU_peak*(1+BUFFER_PEAK)
BUFFER_TIME = 0.15     # time flexibility: Kmax = ceil((1+BUFFER_TIME)*K_bau)
P_MIN_FRAC = 0.05     # ON => p >= P_MIN_FRAC*Pmax (avoid x=1 with p=0)


def main():
    out_dir = Path("results") / DAY
    out_dir.mkdir(parents=True, exist_ok=True)

    # -----------------------------
    # 1) Load BAU
    # -----------------------------
    if not BAU_PATH.exists():
        raise FileNotFoundError(f"BAU parquet not found: {BAU_PATH}")

    bau_df = pd.read_parquet(BAU_PATH)

    print(f"T = {len(bau_df)} minutes | V = {bau_df.shape[1]} vehicles")
    print("BAU shape:", bau_df.shape)

    bau_agg = bau_df.sum(axis=1)  # kW per minute
    bau_peak = float(bau_agg.max())
    dt_h = DT_MINUTES / 60.0
    bau_energy_kwh = float((bau_agg * dt_h).sum())

    print("BAU peak (kW):", bau_peak)
    print("BAU energy (kWh):", bau_energy_kwh)

    sys_peak_limit_kw = bau_peak * (1.0 + BUFFER_PEAK)
    print("\n--- Peak cap ---")
    print(
        f"System peak cap = BAU_peak*(1+BUFFER_PEAK) = "
        f"{sys_peak_limit_kw:.2f} kW (BUFFER_PEAK={BUFFER_PEAK:.2f})"
    )

    # -----------------------------
    # 2) Prices (OMIE hourly -> minute)
    # -----------------------------
    price24_eur_per_mwh = load_omie_price24_xls(str(OMIE_XLS_PATH)).to_numpy()
    price24_eur_per_kwh = price24_eur_per_mwh / 1000.0

    price_minute = pd.Series(
        expand_hourly_to_T(price24_eur_per_kwh, len(bau_df)),
        index=bau_df.index,
        name="price_eur_per_kwh",
    )

    print(
        "\nprice24 length:", len(price24_eur_per_kwh),
        "| price24 (EUR/kWh) first/last:", price24_eur_per_kwh[0], price24_eur_per_kwh[-1]
    )

    # -----------------------------
    # 3) Baseload (synthetic)
    # -----------------------------
    """p_norm = (price_minute - price_minute.min()) / max(1e-9, (price_minute.max() - price_minute.min()))
    baseload = pd.Series(
        (0.4 + 0.6 * p_norm) * FEEDER_LIMIT_KW * 0.7,
        index=bau_df.index,
        name="baseload_kw",
    )"""
    BASELOAD_XLS_PATH = "Datasets/Base_Load_Winter_Analy_teatrao.xlsx"
    BASELOAD_SHEET = "Baseload_winter"          # ou o nome da sheet
    BASELOAD_COL =  "power_real [kW]" # a coluna B (confirma o cabeçalho exacto)

    # Ler 24 valores (um por hora)
    base_hourly = (
        pd.read_excel(BASELOAD_XLS_PATH, sheet_name=BASELOAD_SHEET)
        .loc[:, ["hour", BASELOAD_COL]]          # se "hour" existir
        .rename(columns={BASELOAD_COL: "baseload_kw"})
    )

    baseload_24 = base_hourly["baseload_kw"].astype(float).to_numpy()
    assert len(baseload_24) == 24, f"Esperava 24 valores horários, recebi {len(baseload_24)}"

    # Expandir para 1440 minutos (perfil em degraus)
    baseload = pd.Series(
        expand_hourly_to_T(baseload_24, len(bau_df)),
        index=bau_df.index,
        name="baseload_kw",
    )

    print("Baseload real (kW) min/mean/max:",
        float(baseload.min()), float(baseload.mean()), float(baseload.max()))

    # -----------------------------
    # 4) Build & solve MILP
    # -----------------------------
    m = build_model_from_bau(
        bau_df=bau_df,
        price_minute=price_minute,
        baseload=baseload,
        feeder_limit_kw=FEEDER_LIMIT_KW,
        sys_peak_limit_kw=sys_peak_limit_kw,
        pmax_kw=None,
        dt_minutes=DT_MINUTES,
        min_on_threshold=MIN_ON_THRESHOLD,
        buffer_frac=BUFFER_TIME,
        p_min_frac=P_MIN_FRAC,
    )

    res = solve_model(m, preferred_solvers=("gurobi", "glpk", "cbc"), tee=True)
    print("\nStatus:", res.solver.status, "| Termination:", res.solver.termination_condition)

    # -----------------------------
    # 5) Extract solution + MODEL-consistent buffers
    # -----------------------------
    p_opt, x_opt, kpi = extract_solution(m)
    print(kpi)

    # MODEL-consistent K_bau/Kmax
    K_bau_model = pd.Series({v: int(value(m.K[v])) for v in m.V})
    K_max_model = pd.Series({v: int(value(m.Kmax[v])) for v in m.V})

    print("\n--- Buffer validation (MODEL, consistent) ---")
    print("Mean K_bau_model:", float(K_bau_model.mean()))
    print("Mean K_max_model:", float(K_max_model.mean()))
    print("Max extra minutes possible:", int((K_max_model - K_bau_model).max()))
    print("Top 5 longest K_bau_model:\n", K_bau_model.sort_values(ascending=False).head())

    # Check x/p alignment
    P_THRESH = 1e-6
    minutes_charging = (p_opt > P_THRESH).sum(axis=0)
    minutes_x_on = (x_opt > 0.5).sum(axis=0)
    print("\nMinutes with p>0:\n", minutes_charging.describe())
    print("Minutes with x=1:\n", minutes_x_on.describe())
    print("Max gap (x_on - p>0):", int((minutes_x_on - minutes_charging).max()))

    # Real buffer used (MODEL-consistent)
    k_opt = minutes_x_on.astype(int)
    extra = (k_opt - K_bau_model).sort_values(ascending=False)

    print("\n--- Real buffer usage (MODEL-consistent) ---")
    print("Average extra minutes used:", float(extra.mean()))
    print("Max extra minutes used:", int(extra.max()))
    print("Vehicles using buffer:\n", extra[extra > 0])

    # -----------------------------
    # 6) Costs + peak
    # -----------------------------
    p_opt_agg = p_opt.sum(axis=1)
    opt_energy_cost = float((p_opt_agg.values * price_minute.values * dt_h).sum())
    opt_peak = float(p_opt_agg.max())
    bau_cost = float((bau_agg.values * price_minute.values * dt_h).sum())

    print("\n--- Comparison ---")
    print(f"BAU cost (energy only): {bau_cost:.2f} €")
    print(f"OPT energy cost only:   {opt_energy_cost:.2f} €")
    print(f"Cost difference:        {opt_energy_cost - bau_cost:.2f} €")

    print(f"\nBAU peak: {bau_peak:.2f} kW")
    print(f"OPT peak: {opt_peak:.2f} kW")
    print(f"Cap:      {sys_peak_limit_kw:.2f} kW")
    print(f"Peak cap OK? {opt_peak <= sys_peak_limit_kw + 1e-6}")

    # -----------------------------
    # 7) Pandapower validation
    # -----------------------------
    print("\nRunning power flow validation...")
    pf_opt = validate_timeseries(p_opt_agg, baseload)
    pf_bau = validate_timeseries(bau_agg, baseload)

    trafo_max_bau = float(pf_bau.trafo_loading_percent.max())
    trafo_max_opt = float(pf_opt.trafo_loading_percent.max())
    vmin_bau = float(pf_bau.voltage_pu.min())
    vmin_opt = float(pf_opt.voltage_pu.min())

    print("\n--- Electrical Validation ---")
    print("Max trafo loading BAU:", trafo_max_bau)
    print("Max trafo loading OPT:", trafo_max_opt)
    print("Min voltage BAU:", vmin_bau)
    print("Min voltage OPT:", vmin_opt)

    # -----------------------------
    # 8) Save outputs (CSV + JSON) + plots
    # -----------------------------
    # Time axis in hours
    T = len(bau_df)
    t_hours = np.arange(T) * dt_h

    # CSV: timeseries (paper + debugging)
    ts = pd.DataFrame(
        {
            "t_min": np.arange(T),
            "t_hour": t_hours,
            "price_eur_per_kwh": price_minute.values,
            "baseload_kw": baseload.values,
            "bau_ev_kw": bau_agg.values,
            "opt_ev_kw": p_opt_agg.values,
            "sys_peak_cap_kw": np.full(T, sys_peak_limit_kw),
        }
    )
    ts.to_csv(out_dir / "timeseries_bau_opt_price_baseload.csv", index=False)

    # CSV: per-vehicle minutes/energy
    per_vehicle = pd.DataFrame(
        {
            "K_bau_model": K_bau_model,
            "K_max_model": K_max_model,
            "K_opt": k_opt,
            "extra_minutes_used": extra,
            "E_kwh": pd.Series(kpi["energy_kwh_per_vehicle"]),
        }
    ).sort_values("extra_minutes_used", ascending=False)
    per_vehicle.to_csv(out_dir / "per_vehicle_summary.csv")

    # JSON: headline KPIs
    kpi_summary = {
        "DAY": DAY,
        "DT_MINUTES": DT_MINUTES,
        "FEEDER_LIMIT_KW": FEEDER_LIMIT_KW,
        "BUFFER_PEAK": BUFFER_PEAK,
        "BUFFER_TIME": BUFFER_TIME,
        "P_MIN_FRAC": P_MIN_FRAC,
        "bau_cost_eur": bau_cost,
        "opt_cost_eur": opt_energy_cost,
        "bau_peak_kw": bau_peak,
        "opt_peak_kw": opt_peak,
        "sys_peak_cap_kw": sys_peak_limit_kw,
        "trafo_max_bau_pct": trafo_max_bau,
        "trafo_max_opt_pct": trafo_max_opt,
        "vmin_bau_pu": vmin_bau,
        "vmin_opt_pu": vmin_opt,
    }
    (out_dir / "kpi_summary.json").write_text(json.dumps(kpi_summary, indent=2), encoding="utf-8")

    # Your multi-plot helper (keeps as-is)
    plot_results(m, p_opt, x_opt, save_prefix=str(out_dir / "coimbra"))

    # Paper-ready plot: BAU vs OPT + price + cap
    plot_bau_vs_opt_with_price(
        t_hours=t_hours,
        bau_kw=bau_agg,
        opt_kw=p_opt_agg,
        price=price_minute,
        sys_peak_limit_kw=sys_peak_limit_kw,
        out_png=out_dir / "fig_bau_vs_opt_with_price.png",
    )

    # Paper-ready plot: trafo loading (timeseries)
    # (Assumes validate_timeseries returns a dataframe-like object with same length)
    plot_trafo_loading(
        t_hours=t_hours,
        trafo_bau_pct=pf_bau.trafo_loading_percent,
        trafo_opt_pct=pf_opt.trafo_loading_percent,
        out_png=out_dir / "fig_trafo_loading_bau_vs_opt.png",
    )

    # Paper-ready plot: min voltage (timeseries)
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.plot(t_hours, pf_bau.voltage_pu.values, label="BAU", linewidth=2.0)
    ax.plot(t_hours, pf_opt.voltage_pu.values, label="OPT", linewidth=2.0)
    ax.set_xlabel("Hour")
    ax.set_ylabel("Voltage (p.u.)")
    ax.set_xlim(0, 24)
    ax.grid(alpha=0.2)
    ax.legend(frameon=False)
    ax.set_title("Minimum Bus Voltage: BAU vs OPT")
    plt.tight_layout()
    fig.savefig(out_dir / "fig_vmin_bau_vs_opt.png", dpi=220)
    plt.close(fig)

    print(f"\nSaved results to: {out_dir}")


if __name__ == "__main__":
    main()