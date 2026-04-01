# main.py (session-based, paper-ready)
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from loaders.omie import load_omie_price24_xls
from loaders.sessions import load_sessions_from_parquet
from ev_smart_charging_sessions import (
    build_model_from_sessions,
    solve_model,
    extract_solution_sessions,
)
from grid_validation import validate_timeseries


# -----------------------------
# Helpers
# -----------------------------
def expand_hourly_to_T(price24: np.ndarray, T: int) -> np.ndarray:
    """Expand 24 hourly values to T minutes (e.g., 1440)."""
    price24 = np.asarray(price24, dtype=float)
    hour_idx = (np.floor(np.arange(T) * 24 / T)).astype(int)
    return price24[hour_idx]

def build_bau_profile_from_sessions(
    sessions_df: pd.DataFrame,
    T: int,
    dt_minutes: int = 1,
) -> pd.Series:
    """
    Reconstruct BAU profile from sessions assuming constant average
    charging power within each session window.
    """
    bau_sessions = np.zeros(T)
    dt_h = dt_minutes / 60.0

    for _, row in sessions_df.iterrows():
        a = int(row["t_start"])
        b = int(row["t_end"])

        if b <= a:
            continue

        duration_h = (b - a) * dt_h
        p_avg = float(row["E_kWh"]) / duration_h

        bau_sessions[a:b] += p_avg

    return pd.Series(bau_sessions, index=np.arange(T), name="bau_sessions_kw")


def plot_bau_vs_opt_with_price(
    t_hours: np.ndarray,
    bau_kw: pd.Series,
    opt_kw: pd.Series,
    price: pd.Series,
    sys_peak_limit_kw: float | None,
    out_png: Path,
    title: str = "Aggregate EV Power: BAU vs Optimized",
):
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

def build_connector_opt_profile(sessions_df, p_opt, connector):
    """Aggregate optimized power for a specific connector."""
    sids = sessions_df.loc[
        sessions_df["connector"] == connector, "session_id"
    ].tolist()

    if len(sids) == 0:
        return pd.Series(0.0, index=p_opt.index)

    return p_opt[sids].sum(axis=1)


def plot_connector_profile(
    t_hours,
    bau_df,
    sessions_df,
    p_opt,
    connector,
    out_png
):
    """Plot BAU vs OPT power for a specific connector."""

    if connector not in bau_df.columns:
        print(f"Connector {connector} not found in BAU data")
        return

    bau_conn = bau_df[connector]
    opt_conn = build_connector_opt_profile(sessions_df, p_opt, connector)

    fig, ax = plt.subplots(figsize=(10, 4.5))

    ax.plot(t_hours, bau_conn.values, label="BAU", linewidth=2)
    ax.plot(t_hours, opt_conn.values, label="OPT", linewidth=2)

    ax.set_xlabel("Hour")
    ax.set_ylabel("Connector power (kW)")
    ax.set_xlim(0, 24)
    ax.grid(alpha=0.2)
    ax.legend(frameon=False)

    ax.set_title(f"Connector {connector}: BAU vs OPT")

    plt.tight_layout()
    fig.savefig(out_png, dpi=220)
    plt.close(fig)


def plot_connector_sessions_timeline(sessions_df, connector, out_png):
    """Timeline of sessions for a given connector."""

    dfc = sessions_df[sessions_df["connector"] == connector].sort_values("t_start")

    fig, ax = plt.subplots(figsize=(10, 4))

    for i, (_, r) in enumerate(dfc.iterrows()):
        ax.plot(
            [r["t_start"]/60, r["t_end"]/60],
            [i, i],
            linewidth=3
        )

    ax.set_xlabel("Hour")
    ax.set_ylabel("Session")
    ax.set_xlim(0, 24)
    ax.grid(alpha=0.2)

    ax.set_title(f"Session timeline - {connector}")

    plt.tight_layout()
    fig.savefig(out_png, dpi=220)
    plt.close(fig)


def plot_some_optimized_sessions(
    sessions_df,
    p_opt,
    connector,
    t_hours,
    out_png,
    max_sessions=6
):
    """Plot a few optimized session profiles."""

    sids = sessions_df.loc[
        sessions_df["connector"] == connector, "session_id"
    ].tolist()

    sids = sids[:max_sessions]

    if len(sids) == 0:
        return

    fig, ax = plt.subplots(figsize=(10, 4.5))

    for sid in sids:
        ax.plot(t_hours, p_opt[sid].values, linewidth=1.5)

    ax.set_xlabel("Hour")
    ax.set_ylabel("Charging power (kW)")
    ax.set_xlim(0, 24)
    ax.grid(alpha=0.2)

    ax.set_title(f"Optimized session profiles - {connector}")

    plt.tight_layout()
    fig.savefig(out_png, dpi=220)
    plt.close(fig)


# -----------------------------
# Config
# -----------------------------
DAY = "2024-10-18"

BAU_PATH = Path(f"Datasets/bau_by_connector_{DAY}.parquet")
SESSIONS_PATH = Path("Datasets/cleaned_charging_sessions_coimbra.parquet")
OMIE_XLS_PATH = Path("Datasets/INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS")

BASELOAD_XLS_PATH = "Datasets/Base_Load_Winter_Analy_teatrao.xlsx"
BASELOAD_SHEET = "Baseload_winter"
BASELOAD_COL = "power_real [kW]"

FEEDER_LIMIT_KW = 450.0
DT_MINUTES = 1

BUFFER_PEAK = 0.7
BUFFER_TIME = 0.1      # agora significa alargar a janela da sessão
P_MIN_FRAC = 0.01       # ON => p >= 1% de Pmax


def main():
    out_dir = Path("results") / DAY / "session_based"
    out_dir.mkdir(parents=True, exist_ok=True)

    # -----------------------------
    # 1) Load BAU (apenas para comparação)
    # -----------------------------
    if not BAU_PATH.exists():
        raise FileNotFoundError(f"BAU parquet not found: {BAU_PATH}")

    bau_df = pd.read_parquet(BAU_PATH)

    print(f"T = {len(bau_df)} minutes | V = {bau_df.shape[1]} connectors")
    print("BAU shape:", bau_df.shape)

    bau_agg = bau_df.sum(axis=1)
    print("BAU aggregate (kW) min/mean/max:", float(bau_agg.min()), float(bau_agg.mean()), float(bau_agg.max()))
    dt_h = DT_MINUTES / 60.0
    bau_peak = float(bau_agg.max())
    bau_energy_kwh = float((bau_agg * dt_h).sum())

    print("BAU peak (kW):", bau_peak)
    print("BAU energy (kWh):", bau_energy_kwh)

    # -----------------------------
    # 2) Load sessions (real session-based input)
    # -----------------------------
    sessions_df = load_sessions_from_parquet(
        path=str(SESSIONS_PATH),
        day=DAY,
        dt_minutes=DT_MINUTES,
    )
    

    df_all = pd.read_parquet(SESSIONS_PATH).copy()
    

    pmax_by_connector = (
        df_all.groupby("Código. Ponto (Tomada)")["avg_power_real"].max().to_dict()
    )

    sessions_df["Pmax_kW"] = sessions_df["connector"].map(pmax_by_connector)

    print("\n--- Sessions DF ---")
    print("n_sessions:", len(sessions_df))
    print(sessions_df.head())
    print("Total session energy (kWh):", float(sessions_df["E_kWh"].sum()))

    # -----------------------------
# Rebuild BAU from sessions (energy-consistent baseline)
# -----------------------------
    T = len(bau_df)


    bau_sessions_agg = build_bau_profile_from_sessions(
        sessions_df=sessions_df,
        T=T,

        dt_minutes=DT_MINUTES,
    )
    print("print bau_sessions_agg length:", len(bau_sessions_agg))

    bau_sessions_peak = float(bau_sessions_agg.max())
    bau_sessions_energy_kwh = float((bau_sessions_agg * dt_h).sum())

    print("\n--- BAU reconstructed from sessions ---")
    print("BAU_sessions peak (kW):", bau_sessions_peak)
    print("BAU_sessions energy (kWh):", bau_sessions_energy_kwh)

    # peak cap policy
    #sys_peak_limit_kw = bau_peak * (1.0 + BUFFER_PEAK)
    sys_peak_limit_kw = bau_sessions_peak * (1.0 + BUFFER_PEAK)


    print("\n--- Peak cap ---")
    print(
        f"System peak cap = BAU_peak*(1+BUFFER_PEAK) = "
        f"{sys_peak_limit_kw:.2f} kW (BUFFER_PEAK={BUFFER_PEAK:.2f})"
    )

    # -----------------------------
    # 3) Prices (OMIE hourly -> minute)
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
    # 4) Baseload real
    # -----------------------------
    base_hourly = (
        pd.read_excel(BASELOAD_XLS_PATH, sheet_name=BASELOAD_SHEET)
        .loc[:, ["hour", BASELOAD_COL]]
        .rename(columns={BASELOAD_COL: "baseload_kw"})
    )

    baseload_24 = base_hourly["baseload_kw"].astype(float).to_numpy()
    assert len(baseload_24) == 24, f"Esperava 24 valores horários, recebi {len(baseload_24)}"

    baseload = pd.Series(
        expand_hourly_to_T(baseload_24, len(bau_df)),
        index=bau_df.index,
        name="baseload_kw",
    )

    print(
        "Baseload real (kW) min/mean/max:",
        float(baseload.min()), float(baseload.mean()), float(baseload.max())
    )

    headroom = (FEEDER_LIMIT_KW - baseload).clip(lower=0.0)
    print(
        "Headroom EV (kW) min/mean/max:",
        float(headroom.min()), float(headroom.mean()), float(headroom.max())
    )
    
    chk = sessions_df.copy()
    chk["window_min"] = chk["t_end"] - chk["t_start"]
    chk["window_hr"] = chk["window_min"] / 60.0
    chk["E_max_possible_kWh"] = chk["Pmax_kW"] * chk["window_hr"]
    chk["session_feasible"] = chk["E_kWh"] <= chk["E_max_possible_kWh"] + 1e-9
    chk["slack_kWh"] = chk["E_max_possible_kWh"] - chk["E_kWh"]

    print("\n--- Individual session feasibility check ---")
    print("Infeasible sessions:", int((~chk["session_feasible"]).sum()))

    if (~chk["session_feasible"]).any():
        print(
            chk.loc[~chk["session_feasible"],
                    ["session_id", "connector", "t_start", "t_end", "E_kWh", "Pmax_kW", "E_max_possible_kWh", "slack_kWh"]]
            .sort_values("slack_kWh")
            .head(20)
        )
        raise ValueError("Existem sessões com energia requerida maior do que o máximo possível dentro da janela e potência máxima. Ver detalhes acima.")
    # -----------------------------
    # 5) Build & solve session-based MILP
    # -----------------------------
    m = build_model_from_sessions(
        sessions_df=sessions_df,
        price_minute=price_minute,
        baseload=baseload,
        feeder_limit_kw=FEEDER_LIMIT_KW,
        sys_peak_limit_kw=sys_peak_limit_kw,
        dt_minutes=DT_MINUTES,
        buffer_time_frac=BUFFER_TIME,
        p_min_frac=P_MIN_FRAC,
    )

    res = solve_model(m, preferred_solvers=("gurobi", "glpk", "cbc"), tee=True)
    print("\nStatus:", res.solver.status, "| Termination:", res.solver.termination_condition)

    # -----------------------------
    # 6) Extract solution
    # -----------------------------
    p_opt, x_opt, kpi = extract_solution_sessions(m)
    print(kpi)

    p_opt_agg = p_opt.sum(axis=1)

    # energia total
    opt_energy_kwh = float(p_opt_agg.sum() * dt_h)
    sessions_energy_kwh = float(sessions_df["E_kWh"].sum())

    print("\n--- Energy check ---")
    print(f"Total session energy (input): {sessions_energy_kwh:.2f} kWh")
    print(f"Total optimized energy:       {opt_energy_kwh:.2f} kWh")

    # minutos ON por sessão
    minutes_charging = (p_opt > 1e-6).sum(axis=0)
    minutes_x_on = (x_opt > 0.5).sum(axis=0)

    print("\n--- Session ON consistency ---")
    print("Minutes with p>0:\n", minutes_charging.describe())
    print("Minutes with x=1:\n", minutes_x_on.describe())
    print("Max gap (x_on - p>0):", int((minutes_x_on - minutes_charging).max()))

    # -----------------------------
    # 7) Costs + peak
    # -----------------------------
    """bau_cost = float((bau_agg.values * price_minute.values * dt_h).sum())
    opt_energy_cost = float((p_opt_agg.values * price_minute.values * dt_h).sum())
    opt_peak = float(p_opt_agg.max())"""
    
    bau_sessions_cost = float((bau_sessions_agg.values * price_minute.values * dt_h).sum())
    opt_energy_cost = float((p_opt_agg.values * price_minute.values * dt_h).sum())
    opt_peak = float(p_opt_agg.max())

    """print("\n--- Comparison ---")
    print(f"BAU cost (energy only): {bau_cost:.2f} €")
    print(f"OPT energy cost only:   {opt_energy_cost:.2f} €")
    print(f"Cost difference:        {opt_energy_cost - bau_cost:.2f} €")

    print(f"\nBAU peak: {bau_peak:.2f} kW")
    print(f"OPT peak: {opt_peak:.2f} kW")"""

    print("\n--- Comparison (energy-consistent) ---")
    print(f"BAU_sessions cost (energy only): {bau_sessions_cost:.2f} €")
    print(f"OPT energy cost only:            {opt_energy_cost:.2f} €")
    print(f"Cost difference:                 {opt_energy_cost - bau_sessions_cost:.2f} €")

    print(f"\nBAU_sessions peak: {bau_sessions_peak:.2f} kW")
    print(f"OPT peak:          {opt_peak:.2f} kW")

    print(f"Cap:      {sys_peak_limit_kw:.2f} kW")
    print(f"Peak cap OK? {opt_peak <= sys_peak_limit_kw + 1e-6}")

    # Peak diagnostic
    t_peak = int(p_opt_agg.idxmax())
    print("\n--- Peak diagnostic ---")
    print("Minute of OPT peak:", t_peak)
    print("OPT peak (EV):", float(p_opt_agg.iloc[t_peak]))
    print("Baseload at peak:", float(baseload.iloc[t_peak]))
    print("Headroom at peak:", float(headroom.iloc[t_peak]))

    # -----------------------------
    # 8) Pandapower validation
    # -----------------------------
    print("\nRunning power flow validation...")
    pf_opt = validate_timeseries(p_opt_agg, baseload)
    #pf_bau = validate_timeseries(bau_agg, baseload)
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
    # 9) Save outputs
    # -----------------------------
    T = len(bau_df)
    t_hours = np.arange(T) * dt_h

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

    # resumo por sessão
    per_session = sessions_df.copy()
    per_session["minutes_opt"] = minutes_x_on.reindex(per_session["session_id"]).values
    per_session.to_csv(out_dir / "per_session_summary.csv", index=False)

    # KPI summary
    kpi_summary = {
        "DAY": DAY,
        "DT_MINUTES": DT_MINUTES,
        "FEEDER_LIMIT_KW": FEEDER_LIMIT_KW,
        "BUFFER_PEAK": BUFFER_PEAK,
        "BUFFER_TIME": BUFFER_TIME,
        "P_MIN_FRAC": P_MIN_FRAC,
        "n_sessions": int(len(sessions_df)),
        "session_energy_kwh": sessions_energy_kwh,
        "bau_cost_eur": bau_sessions_cost,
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

    # -----------------------------
    # 10) Plots
    # -----------------------------
    plot_bau_vs_opt_with_price(
        t_hours=t_hours,
        bau_kw=bau_agg,
        opt_kw=p_opt_agg,
        price=price_minute,
        sys_peak_limit_kw=sys_peak_limit_kw,
        out_png=out_dir / "fig_bau_vs_opt_with_price.png",
        title="Aggregate EV Power: BAU vs Session-Based OPT",
    )

    plot_trafo_loading(
        t_hours=t_hours,
        trafo_bau_pct=pf_bau.trafo_loading_percent,
        trafo_opt_pct=pf_opt.trafo_loading_percent,
        out_png=out_dir / "fig_trafo_loading_bau_vs_opt.png",
        title="Transformer Loading: BAU vs Session-Based OPT",
    )

    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.plot(t_hours, pf_bau.voltage_pu.values, label="BAU", linewidth=2.0)
    ax.plot(t_hours, pf_opt.voltage_pu.values, label="OPT", linewidth=2.0)
    ax.set_xlabel("Hour")
    ax.set_ylabel("Voltage (p.u.)")
    ax.set_xlim(0, 24)
    ax.grid(alpha=0.2)
    ax.legend(frameon=False)
    ax.set_title("Minimum Bus Voltage: BAU vs Session-Based OPT")
    plt.tight_layout()
    fig.savefig(out_dir / "fig_vmin_bau_vs_opt.png", dpi=220)
    plt.close(fig)

    print(f"\nSaved results to: {out_dir}")

    # -----------------------------
# 11) Connector-level plots
# -----------------------------

    TARGET_CONNECTOR = sessions_df["connector"].iloc[2]
    print("\nGenerating connector plots for:", TARGET_CONNECTOR)

    plot_connector_profile(
        t_hours,
        bau_df,
        sessions_df,
        p_opt,
        TARGET_CONNECTOR,
        out_dir / f"fig_connector_{TARGET_CONNECTOR}_bau_vs_opt.png"
    )

    plot_connector_sessions_timeline(
        sessions_df,
        TARGET_CONNECTOR,
        out_dir / f"fig_connector_{TARGET_CONNECTOR}_timeline.png"
    )

    plot_some_optimized_sessions(
        sessions_df,
        p_opt,
        TARGET_CONNECTOR,
        t_hours,
        out_dir / f"fig_connector_{TARGET_CONNECTOR}_optimized_sessions.png"
    )


if __name__ == "__main__":
    main()

