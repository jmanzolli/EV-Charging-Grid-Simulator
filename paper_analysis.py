from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd
import seaborn as sns

from ev_smart_charging_sessions import (
    build_model_from_sessions,
    extract_solution_sessions,
    solve_model,
    summarize_flex_usage,
)
from grid_validation import validate_timeseries
from loaders.omie import load_omie_price24_xls
from loaders.sessions import load_sessions_from_table


ROOT = Path(__file__).resolve().parent
DATASETS_DIR = ROOT / "Datasets"
PAPER_DIR = ROOT / "PaperLatex"
GENERATED_DIR = PAPER_DIR / "generated"
RESULTS_DIR = ROOT / "results" / "paper_analysis"

DETAIL_DAY = "2025-02-28"
MULTI_DAY_COUNT = 3
SESSIONS_PATH = DATASETS_DIR / "sessions_clean.csv"
OMIE_XLS_PATH = DATASETS_DIR / "INT_PBC_EV_H_1_01_08_2021_01_08_2021.XLS"
BASELOAD_XLS_PATH = DATASETS_DIR / "perfis_minuto_a_minuto_agosto2020.xlsx"

DT_MINUTES = 1
P_MIN_FRAC = 0.01
GRID_SAMPLE_STEP = 15

SCENARIOS = [
    {"name": "optimized_fixed_window", "label": "Cost-opt, fixed", "extension_minutes": 0, "objective_mode": "cost"},
    {"name": "optimized_flex_30min", "label": "Cost-opt, +30 min", "extension_minutes": 30, "objective_mode": "cost"},
    {"name": "optimized_flex_60min", "label": "Cost-opt, +60 min", "extension_minutes": 60, "objective_mode": "cost"},
    {"name": "peakmin_fixed_window", "label": "Peak-min, fixed", "extension_minutes": 0, "objective_mode": "peak"},
    {"name": "peakmin_flex_60min", "label": "Peak-min, +60 min", "extension_minutes": 60, "objective_mode": "peak"},
]

PLOT_COLORS = {
    "business_as_usual": "#3A86FF",
    "optimized_fixed_window": "#2a9d8f",
    "optimized_flex_30min": "#e9c46a",
    "optimized_flex_60min": "#f4a261",
    "peakmin_fixed_window": "#bc4749",
    "peakmin_flex_60min": "#6a4c93",
}


@dataclass(frozen=True)
class ScenarioResult:
    name: str
    label: str
    extension_minutes: int
    objective_mode: str
    p_schedule: pd.DataFrame
    x_schedule: pd.DataFrame
    aggregate_kw: pd.Series
    procurement_cost_eur: float
    system_peak_kw: float
    flex_summary: pd.DataFrame
    power_summary: pd.DataFrame
    grid_metrics: dict[str, float]


def setup_plot_style() -> None:
    sns.set_theme(style="white", context="paper", font_scale=1.05)
    plt.rcParams["figure.dpi"] = 160
    plt.rcParams["savefig.dpi"] = 240
    plt.rcParams["axes.titleweight"] = "bold"
    plt.rcParams["axes.labelsize"] = 9.5
    plt.rcParams["legend.frameon"] = True
    plt.rcParams["legend.fancybox"] = False
    plt.rcParams["legend.facecolor"] = "white"
    plt.rcParams["legend.edgecolor"] = "#c7c7c7"
    plt.rcParams["legend.framealpha"] = 0.95
    plt.rcParams["legend.fontsize"] = 10.5


def expand_hourly_to_minutes(price24: np.ndarray, T: int) -> np.ndarray:
    price24 = np.asarray(price24, dtype=float)
    hour_idx = (np.floor(np.arange(T) * 24 / T)).astype(int)
    return price24[hour_idx]


def build_bau_schedule(sessions_df: pd.DataFrame, T: int) -> pd.DataFrame:
    schedule = pd.DataFrame(0.0, index=np.arange(T), columns=sessions_df["session_id"])
    dt_h = DT_MINUTES / 60.0

    for row in sessions_df.itertuples(index=False):
        power = float(row.E_kWh) / max((int(row.t_end) - int(row.t_start)) * dt_h, 1e-9)
        schedule.loc[int(row.t_start): int(row.t_end) - 1, row.session_id] = power

    return schedule


def procurement_cost(schedule: pd.DataFrame | pd.Series, price_minute: pd.Series) -> float:
    dt_h = DT_MINUTES / 60.0
    aggregate = schedule.sum(axis=1) if isinstance(schedule, pd.DataFrame) else schedule
    return float((aggregate.values * price_minute.values * dt_h).sum())


def load_price_vector(T: int) -> pd.Series:
    price24_eur_per_mwh = load_omie_price24_xls(str(OMIE_XLS_PATH)).to_numpy()
    price24_eur_per_kwh = price24_eur_per_mwh / 1000.0
    return pd.Series(
        expand_hourly_to_minutes(price24_eur_per_kwh, T),
        index=np.arange(T),
        name="price_eur_per_kwh",
    )


def build_weekday_baseload_profiles() -> dict[int, pd.Series]:
    xls = pd.ExcelFile(BASELOAD_XLS_PATH)
    daily = []
    for sheet in xls.sheet_names:
        df = pd.read_excel(BASELOAD_XLS_PATH, sheet_name=sheet)
        power = pd.to_numeric(df["Potência (kW)"], errors="coerce").fillna(0.0).to_numpy()
        if len(power) != 1440:
            continue
        date = pd.Timestamp(sheet)
        daily.append((date.weekday(), pd.Series(power, index=np.arange(1440), dtype=float)))

    profiles = {}
    for weekday in range(7):
        items = [series for wd, series in daily if wd == weekday]
        if items:
            profiles[weekday] = pd.concat(items, axis=1).mean(axis=1)
    overall = pd.concat([series for _, series in daily], axis=1).mean(axis=1)
    for weekday in range(7):
        profiles.setdefault(weekday, overall.copy())
    return profiles


def baseload_for_day(day: str, weekday_profiles: dict[int, pd.Series]) -> pd.Series:
    weekday = pd.Timestamp(day).weekday()
    return weekday_profiles[weekday].copy().rename("baseload_kw")


def summarize_power_gap(sessions_df: pd.DataFrame, p_schedule: pd.DataFrame, threshold_kw: float = 1e-6) -> pd.DataFrame:
    session_meta = sessions_df.set_index("session_id").copy()
    bau_duration_h = (session_meta["t_end_original"] - session_meta["t_start_original"]) / 60.0
    bau_avg_power = session_meta["E_kWh"] / bau_duration_h.clip(lower=1e-9)

    opt_minutes = (p_schedule > threshold_kw).sum(axis=0).reindex(session_meta.index)
    opt_duration_h = opt_minutes / 60.0
    opt_avg_power = session_meta["E_kWh"] / opt_duration_h.clip(lower=1e-9)

    summary = pd.DataFrame({
        "session_id": session_meta.index,
        "bau_avg_power_kw": bau_avg_power.values,
        "opt_avg_power_kw": opt_avg_power.values,
    })
    summary["power_gap_kw"] = summary["bau_avg_power_kw"] - summary["opt_avg_power_kw"]
    summary["power_gap_pct"] = 100.0 * summary["power_gap_kw"] / summary["bau_avg_power_kw"].clip(lower=1e-9)
    summary["reduced_power"] = summary["power_gap_kw"] > 1e-6
    return summary


def evaluate_grid_metrics(aggregate_kw: pd.Series, baseload_kw: pd.Series, sample_step: int = GRID_SAMPLE_STEP) -> dict[str, float]:
    sampled_aggregate = aggregate_kw.iloc[::sample_step].reset_index(drop=True)
    sampled_baseload = baseload_kw.iloc[::sample_step].reset_index(drop=True)
    pf = validate_timeseries(sampled_aggregate, sampled_baseload)
    return {
        "trafo_max_pct": float(pf["trafo_loading_percent"].max()),
        "trafo_mean_pct": float(pf["trafo_loading_percent"].mean()),
        "share_above_35pct": float((pf["trafo_loading_percent"] > 35.0).mean()),
        "vmin_pu": float(pf["voltage_pu"].min()),
        "vmean_pu": float(pf["voltage_pu"].mean()),
    }


def run_scenario(
    scenario_cfg: dict,
    sessions_df: pd.DataFrame,
    price_minute: pd.Series,
    baseload: pd.Series,
    feeder_limit_kw: float,
) -> ScenarioResult:
    model = build_model_from_sessions(
        sessions_df=sessions_df,
        price_minute=price_minute,
        baseload=baseload,
        feeder_limit_kw=feeder_limit_kw,
        sys_peak_limit_kw=None,
        dt_minutes=DT_MINUTES,
        extension_minutes=scenario_cfg["extension_minutes"],
        p_min_frac=P_MIN_FRAC,
        enforce_start_minute=True,
        objective_mode=scenario_cfg["objective_mode"],
    )
    solve_model(model, preferred_solvers=("gurobi", "glpk"), tee=False)
    p_opt, x_opt, kpi = extract_solution_sessions(model)
    aggregate = p_opt.sum(axis=1).rename(scenario_cfg["name"])
    flex_summary = summarize_flex_usage(model, p_opt)
    power_summary = summarize_power_gap(sessions_df, p_opt)
    grid_metrics = evaluate_grid_metrics(aggregate, baseload)

    return ScenarioResult(
        name=scenario_cfg["name"],
        label=scenario_cfg["label"],
        extension_minutes=scenario_cfg["extension_minutes"],
        objective_mode=scenario_cfg["objective_mode"],
        p_schedule=p_opt,
        x_schedule=x_opt,
        aggregate_kw=aggregate,
        procurement_cost_eur=float(kpi["total_cost_eur"]),
        system_peak_kw=float(kpi["system_peak_kw"]),
        flex_summary=flex_summary,
        power_summary=power_summary,
        grid_metrics=grid_metrics,
    )


def summarize_day(day: str, weekday_profiles: dict[int, pd.Series]) -> tuple[pd.DataFrame, dict[str, ScenarioResult], pd.Series, pd.Series, pd.DataFrame]:
    return summarize_day_with_scenarios(day, weekday_profiles, SCENARIOS)


def summarize_day_with_scenarios(
    day: str,
    weekday_profiles: dict[int, pd.Series],
    scenario_list: list[dict],
) -> tuple[pd.DataFrame, dict[str, ScenarioResult], pd.Series, pd.Series, pd.DataFrame]:
    sessions_df = load_sessions_from_table(SESSIONS_PATH, day=day, dt_minutes=DT_MINUTES)
    T = 1440
    price_minute = load_price_vector(T)
    baseload = baseload_for_day(day, weekday_profiles)

    bau_schedule = build_bau_schedule(sessions_df, T)
    bau_aggregate = bau_schedule.sum(axis=1).rename("business_as_usual")
    bau_cost = procurement_cost(bau_schedule, price_minute)
    bau_power_summary = summarize_power_gap(sessions_df, bau_schedule)
    bau_grid_metrics = evaluate_grid_metrics(bau_aggregate, baseload)

    results = {}
    feeder_limit_kw = float((bau_aggregate + baseload).max())
    for scenario_cfg in scenario_list:
        results[scenario_cfg["name"]] = run_scenario(
            scenario_cfg=scenario_cfg,
            sessions_df=sessions_df,
            price_minute=price_minute,
            baseload=baseload,
            feeder_limit_kw=feeder_limit_kw,
        )

    flat_tariff = float(price_minute.mean())
    energy = float(sessions_df["E_kWh"].sum())
    dt_h = DT_MINUTES / 60.0
    bau_session_cost = (bau_schedule.mul(price_minute, axis=0).sum(axis=0) * dt_h).rename("bau_tou_cost_eur")
    customer_table = pd.DataFrame({
        "session_id": bau_session_cost.index,
        "energy_kwh": sessions_df.set_index("session_id").loc[bau_session_cost.index, "E_kWh"].values,
        "bau_tou_cost_eur": bau_session_cost.values,
    })
    customer_table["flat_tariff_cost_eur"] = customer_table["energy_kwh"] * flat_tariff
    customer_table["customer_savings_eur"] = customer_table["bau_tou_cost_eur"] - customer_table["flat_tariff_cost_eur"]
    customer_table["willing_under_flat_tariff"] = customer_table["customer_savings_eur"] >= -1e-9

    rows = [{
        "day": day,
        "scenario": "business_as_usual",
        "label": "BAU",
        "objective_mode": "bau",
        "extension_minutes": 0,
        "n_sessions": int(len(sessions_df)),
        "energy_kwh": energy,
        "peak_kw": float(bau_aggregate.max()),
        "procurement_cost_eur": bau_cost,
        "cost_change_vs_bau_pct": 0.0,
        "flat_tariff_eur_per_kwh": flat_tariff,
        "willing_sessions_share": float(customer_table["willing_under_flat_tariff"].mean()),
        "operator_margin_eur": flat_tariff * energy - bau_cost,
        "delayed_sessions_share": 0.0,
        "mean_delayed_minutes_if_delayed": 0.0,
        "reduced_power_sessions_share": float(bau_power_summary["reduced_power"].mean()),
        "mean_power_gap_pct_if_reduced": 0.0,
        "trafo_max_pct": bau_grid_metrics["trafo_max_pct"],
        "share_above_35pct": bau_grid_metrics["share_above_35pct"],
        "vmin_pu": bau_grid_metrics["vmin_pu"],
    }]

    for result in results.values():
        delayed = result.flex_summary[result.flex_summary["delayed_minutes"] > 0]
        reduced = result.power_summary[result.power_summary["reduced_power"]]
        rows.append({
            "day": day,
            "scenario": result.name,
            "label": result.label,
            "objective_mode": result.objective_mode,
            "extension_minutes": result.extension_minutes,
            "n_sessions": int(len(sessions_df)),
            "energy_kwh": energy,
            "peak_kw": result.system_peak_kw,
            "procurement_cost_eur": result.procurement_cost_eur,
            "cost_change_vs_bau_pct": 100.0 * (result.procurement_cost_eur - bau_cost) / bau_cost,
            "flat_tariff_eur_per_kwh": flat_tariff,
            "willing_sessions_share": float(customer_table["willing_under_flat_tariff"].mean()),
            "operator_margin_eur": flat_tariff * energy - result.procurement_cost_eur,
            "delayed_sessions_share": float((result.flex_summary["delayed_minutes"] > 0).mean()),
            "mean_delayed_minutes_if_delayed": float(delayed["delayed_minutes"].mean()) if not delayed.empty else 0.0,
            "reduced_power_sessions_share": float(result.power_summary["reduced_power"].mean()),
            "mean_power_gap_pct_if_reduced": float(reduced["power_gap_pct"].mean()) if not reduced.empty else 0.0,
            "trafo_max_pct": result.grid_metrics["trafo_max_pct"],
            "share_above_35pct": result.grid_metrics["share_above_35pct"],
            "vmin_pu": result.grid_metrics["vmin_pu"],
        })

    return pd.DataFrame(rows), results, price_minute, baseload, customer_table


def select_multi_day_sample(path: Path, n_days: int) -> list[str]:
    df = pd.read_csv(path, parse_dates=["start_dt"])
    df["day"] = df["start_dt"].dt.date.astype(str)
    ranked = df.groupby("day").size().sort_values(ascending=False)
    return ranked.head(n_days).index.tolist()


def build_tariff_sensitivity(
    day_summary: pd.DataFrame,
    customer_table: pd.DataFrame,
    energy_kwh: float,
) -> pd.DataFrame:
    flat_base = float(day_summary["flat_tariff_eur_per_kwh"].iloc[0])
    multipliers = np.array([0.85, 0.90, 0.95, 1.00, 1.05, 1.10, 1.15])
    rows = []
    for mult in multipliers:
        tariff = flat_base * mult
        flat_cost = customer_table["energy_kwh"] * tariff
        willing_share = float((flat_cost <= customer_table["bau_tou_cost_eur"] + 1e-9).mean())
        for _, row in day_summary.iterrows():
            rows.append({
                "scenario": row["scenario"],
                "label": row["label"],
                "flat_tariff_eur_per_kwh": tariff,
                "operator_margin_eur": tariff * energy_kwh - row["procurement_cost_eur"],
                "willing_share": willing_share,
            })
    return pd.DataFrame(rows)


def save_table_as_tex(df: pd.DataFrame, path: Path, float_format: str = "%.2f") -> None:
    def fmt(value):
        if isinstance(value, (float, np.floating)):
            text = float_format % float(value)
        else:
            text = str(value)
        return text.replace("&", "\\&").replace("%", "\\%").replace("_", "\\_")

    lines = [
        "\\begin{tabular}{@{}" + "l" * len(df.columns) + "@{}}",
        "\\hline",
        " & ".join(fmt(col) for col in df.columns) + " \\\\",
        "\\hline",
    ]
    for row in df.itertuples(index=False):
        lines.append(" & ".join(fmt(v) for v in row) + " \\\\")
    lines.extend(["\\hline", "\\end{tabular}"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def place_legend_bottom(ax, ncol: int = 2, y: float = -0.32) -> None:
    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ax.legend(handles, labels, loc="lower center", bbox_to_anchor=(0.5, y), ncol=ncol)


def place_figure_legend_bottom(fig, handles, labels, ncol: int, y: float) -> None:
    fig.legend(
        handles,
        labels,
        loc="lower center",
        bbox_to_anchor=(0.5, y),
        ncol=ncol,
    )


def place_title_top(ax, text: str) -> None:
    ax.text(0.5, 1.03, text, ha="center", va="bottom", transform=ax.transAxes, fontsize=13, fontweight="bold")


def plot_vertical_profiles(price_minute: pd.Series, bau_aggregate: pd.Series, results: dict[str, ScenarioResult], out_path: Path) -> None:
    t_hours = np.arange(len(bau_aggregate)) / 60.0
    fig, axes = plt.subplots(4, 1, figsize=(8.2, 9.2), sharex=True)
    panels = [
        ("(S1) Business-as-usual", bau_aggregate, "business_as_usual"),
        ("(S2) Cost-opt, fixed end", results["optimized_fixed_window"].aggregate_kw, "optimized_fixed_window"),
        ("(S3) Cost-opt, +30 min", results["optimized_flex_30min"].aggregate_kw, "optimized_flex_30min"),
        ("(S4) Cost-opt, +60 min", results["optimized_flex_60min"].aggregate_kw, "optimized_flex_60min"),
    ]
    legend_handles = None
    legend_labels = None
    for ax, (title, series, key) in zip(axes, panels):
        ax.plot(t_hours, bau_aggregate.values, linewidth=1.6, color=PLOT_COLORS["business_as_usual"], alpha=0.95,zorder=2, label="BAU reference")
        ax.plot(t_hours, series.values, linewidth=1.4, color=PLOT_COLORS[key], label="Scenario")
        ax.set_ylabel("kW", fontsize=12)
        ax.tick_params(axis="both", labelsize=11)
        ax.set_xlim(0, 24)
        ax.set_xticks(np.arange(1, 25, 1))
        ax.set_xticklabels([str(h) for h in range(1, 25)])
        ax.tick_params(axis="both", labelsize=11) # NEW: Increase tick label size
        place_title_top(ax, title)
        twin = ax.twinx()
        twin.step(t_hours, price_minute.values, where="post", linewidth=1.3, color="#2F3E46", linestyle="--", alpha=0.8, label="TOU price")
        twin.set_yticks([])
        h1, l1 = ax.get_legend_handles_labels()
        h2, l2 = twin.get_legend_handles_labels()
        legend_handles = h1 + h2
        legend_labels = l1 + l2
    axes[-1].set_xlabel("Hour of day", fontsize=12)
    fig.subplots_adjust(bottom=0.16, hspace=0.6)
    """
    if legend_handles and legend_labels:
        place_figure_legend_bottom(fig, legend_handles, legend_labels, ncol=3, y=0.02)"""

    legend_handles = [ Line2D([0], [0], color=PLOT_COLORS["business_as_usual"], lw=1.4, label="(S1) BAU reference"),
                       Line2D([0], [0], color="#495057", lw=1.3, linestyle="--", label="TOU tariff"),
                       Line2D([0], [0], color=PLOT_COLORS["optimized_fixed_window"], lw=1.6, label="(S2)"),
                       Line2D([0], [0], color=PLOT_COLORS["optimized_flex_30min"], lw=1.6, label="(S3)"),
                       Line2D([0], [0], color=PLOT_COLORS["optimized_flex_60min"], lw=1.6, label="(S4)"),]

    # First legend row
    fig.legend(handles=legend_handles[:2], loc="lower center", bbox_to_anchor=(0.5, 0.055), ncol=2, frameon=True,)
    
    # Second legend row
    fig.legend(handles=legend_handles[2:], loc="lower center", bbox_to_anchor=(0.5, 0.01), ncol=3, frameon=True,)                   
    
    fig.savefig(out_path, bbox_inches="tight")
    fig.savefig(out_path.with_suffix(".png"), dpi=300, bbox_inches="tight") # NEW: Save as PNG for better compatibility

    plt.close(fig)


def plot_peak_comparison(day_summary: pd.DataFrame, out_path: Path) -> None:
    plot_df = day_summary[day_summary["scenario"] != "business_as_usual"].copy()
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.8))
    sns.barplot(data=plot_df, x="label", y="peak_kw", hue="objective_mode", palette="deep", ax=axes[0])
    axes[0].set_ylabel("Peak charging power (kW)")
    axes[0].set_xlabel("")
    axes[0].tick_params(axis="x", rotation=75)
    place_title_top(axes[0], "(a) Peak outcome")
    axes[0].legend_.remove()

    sns.barplot(data=plot_df, x="label", y="trafo_max_pct", hue="objective_mode", palette="deep", ax=axes[1])
    axes[1].set_ylabel("Transformer max loading (%)")
    axes[1].set_xlabel("")
    axes[1].tick_params(axis="x", rotation=75)
    place_title_top(axes[1], "(b) Grid outcome")
    handles, labels = axes[1].get_legend_handles_labels()
    axes[1].legend_.remove()
    fig.subplots_adjust(bottom=0.48, wspace=0.20)
    place_figure_legend_bottom(fig, handles, labels, ncol=2, y=0.02)
    fig.savefig(out_path, bbox_inches="tight")
    fig.savefig(out_path.with_suffix(".png"), dpi=300, bbox_inches="tight") # NEW: Save as PNG for better compatibility
    plt.close(fig)


def plot_tariff_sensitivity(sensitivity_df: pd.DataFrame, out_path: Path) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(8.0, 6.3), sharex=True)
    plot_df = sensitivity_df[
        sensitivity_df["scenario"].isin(["optimized_fixed_window", "optimized_flex_60min"])
    ].copy()
    sns.lineplot(
        data=plot_df,
        x="flat_tariff_eur_per_kwh",
        y="operator_margin_eur",
        hue="label",
        marker="o",
        linewidth=1.6,
        ax=axes[0],
    )
    axes[0].set_ylabel("Operator margin (EUR/day)")
    axes[0].set_xlabel("")
    place_title_top(axes[0], "(a) Operator margin")
    handles, labels = axes[0].get_legend_handles_labels()
    axes[0].legend_.remove()

    willing_df = (
        sensitivity_df[["flat_tariff_eur_per_kwh", "willing_share"]]
        .drop_duplicates()
        .sort_values("flat_tariff_eur_per_kwh")
    )
    sns.lineplot(
        data=willing_df,
        x="flat_tariff_eur_per_kwh",
        y=100.0 * willing_df["willing_share"],
        marker="o",
        linewidth=1.6,
        color="#6a4c93",
        ax=axes[1],
    )
    axes[1].set_ylabel("Willing sessions (%)")
    axes[1].set_xlabel("Flat tariff (EUR/kWh)")
    place_title_top(axes[1], "(b) User willingness")
    fig.subplots_adjust(bottom=0.12, hspace=0.52)
    place_figure_legend_bottom(fig, handles, labels, ncol=2, y=0.47)
    fig.savefig(out_path, bbox_inches="tight")
    fig.savefig(out_path.with_suffix(".png"), dpi=300, bbox_inches="tight")
    fig.savefig(out_path.with_suffix(".png"), dpi=300, bbox_inches="tight") # NEW: Save as PNG for better compatibility
    plt.close(fig)


def plot_multiday_summary(multiday_df: pd.DataFrame, out_path: Path) -> None:
    plot_df = multiday_df[multiday_df["objective_mode"] == "cost"].copy()
    fig, axes = plt.subplots(1, 2, figsize=(8.5, 4.0))
    sns.boxplot(data=plot_df, x="label", y="cost_change_vs_bau_pct", ax=axes[0], color="#8ecae6")
    axes[0].set_ylabel("Cost change vs BAU (%)")
    axes[0].set_xlabel("")
    axes[0].tick_params(axis="x", rotation=20)
    place_title_top(axes[0], "(a) Economic outcome")

    sns.boxplot(data=plot_df, x="label", y="peak_kw", ax=axes[1], color="#ffb703")
    axes[1].set_ylabel("Peak charging power (kW)")
    axes[1].set_xlabel("")
    axes[1].tick_params(axis="x", rotation=20)
    place_title_top(axes[1], "(b) Multi-day peak outcome")
    plt.tight_layout()
    fig.savefig(out_path, bbox_inches="tight")
    fig.savefig(out_path.with_suffix(".png"), dpi=300, bbox_inches="tight") # NEW: Save as PNG for better compatibility
    plt.close(fig)


def build_tables(single_day_summary: pd.DataFrame, multiday_summary: pd.DataFrame, customer_table: pd.DataFrame, tariff_sensitivity: pd.DataFrame, out_dir: Path) -> None:
    operations = single_day_summary[[
        "label", "procurement_cost_eur", "cost_change_vs_bau_pct", "peak_kw",
        "delayed_sessions_share", "mean_delayed_minutes_if_delayed",
        "reduced_power_sessions_share", "mean_power_gap_pct_if_reduced",
    ]].rename(columns={
        "label": "Scenario",
        "procurement_cost_eur": "Cost (EUR)",
        "cost_change_vs_bau_pct": "Delta cost (%)",
        "peak_kw": "Peak (kW)",
        "delayed_sessions_share": "Delayed share",
        "mean_delayed_minutes_if_delayed": "Delay (min)",
        "reduced_power_sessions_share": "Reduced-power share",
        "mean_power_gap_pct_if_reduced": "Power gap (%)",
    })
    save_table_as_tex(operations, out_dir / "operations_summary.tex")

    grid = single_day_summary[[
        "label", "trafo_max_pct", "share_above_35pct", "vmin_pu"
    ]].rename(columns={
        "label": "Scenario",
        "trafo_max_pct": "Trafo max (%)",
        "share_above_35pct": "Share >35%",
        "vmin_pu": "Vmin (p.u.)",
    })
    save_table_as_tex(grid, out_dir / "grid_summary.tex")

    customer = pd.DataFrame([{
        "Flat tariff": single_day_summary["flat_tariff_eur_per_kwh"].iloc[0],
        "Willing share": float(customer_table["willing_under_flat_tariff"].mean()),
        "Total savings": float(customer_table["customer_savings_eur"].sum()),
        "Median savings": float(customer_table["customer_savings_eur"].median()),
    }])
    save_table_as_tex(customer, out_dir / "customer_summary.tex")

    op_rows = []
    for scenario in ["optimized_fixed_window", "optimized_flex_60min"]:
        label = single_day_summary.loc[single_day_summary["scenario"] == scenario, "label"].iloc[0]
        energy = single_day_summary.loc[single_day_summary["scenario"] == scenario, "energy_kwh"].iloc[0]
        procurement = single_day_summary.loc[single_day_summary["scenario"] == scenario, "procurement_cost_eur"].iloc[0]
        break_even = procurement / energy
        avg_tariff = float(single_day_summary["flat_tariff_eur_per_kwh"].iloc[0])
        avg_margin = float(tariff_sensitivity.loc[
            (tariff_sensitivity["scenario"] == scenario) & np.isclose(tariff_sensitivity["flat_tariff_eur_per_kwh"], avg_tariff),
            "operator_margin_eur"
        ].iloc[0])
        high_margin = float(tariff_sensitivity.loc[
            (tariff_sensitivity["scenario"] == scenario) & np.isclose(tariff_sensitivity["flat_tariff_eur_per_kwh"], avg_tariff * 1.10),
            "operator_margin_eur"
        ].iloc[0])
        op_rows.append({
            "Scenario": label,
            "Break-even": break_even,
            "Margin @ avg": avg_margin,
            "Margin @ +10%": high_margin,
        })
    save_table_as_tex(pd.DataFrame(op_rows), out_dir / "tariff_sensitivity.tex")

    multi = (
        multiday_summary[multiday_summary["objective_mode"] == "cost"]
        .groupby("label", as_index=False)
        .agg(
            mean_cost_change_pct=("cost_change_vs_bau_pct", "mean"),
            mean_peak_kw=("peak_kw", "mean"),
            mean_trafo_max_pct=("trafo_max_pct", "mean"),
        )
        .rename(columns={
            "label": "Scenario",
            "mean_cost_change_pct": "Mean dCost (%)",
            "mean_peak_kw": "Mean peak (kW)",
            "mean_trafo_max_pct": "Mean trafo (%)",
        })
    )
    save_table_as_tex(multi, out_dir / "multiday_summary.tex")


def main() -> None:
    setup_plot_style()
    GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    weekday_profiles = build_weekday_baseload_profiles()
    multi_days = select_multi_day_sample(SESSIONS_PATH, MULTI_DAY_COUNT)

    single_day_summary, single_results, price_minute, baseload, customer_table = summarize_day_with_scenarios(
        DETAIL_DAY,
        weekday_profiles,
        SCENARIOS,
    )
    multi_day_frames = [single_day_summary]
    cost_scenarios = [cfg for cfg in SCENARIOS if cfg["objective_mode"] == "cost"]
    for day in multi_days:
        if day == DETAIL_DAY:
            continue
        day_summary, _, _, _, _ = summarize_day_with_scenarios(day, weekday_profiles, cost_scenarios)
        multi_day_frames.append(day_summary)
    multiday_summary = pd.concat(multi_day_frames, ignore_index=True)

    energy_kwh = float(single_day_summary["energy_kwh"].iloc[0])
    tariff_sensitivity = build_tariff_sensitivity(single_day_summary, customer_table, energy_kwh)

    single_day_summary.to_csv(RESULTS_DIR / "scenario_summary.csv", index=False)
    multiday_summary.to_csv(RESULTS_DIR / "multiday_summary.csv", index=False)
    customer_table.to_csv(RESULTS_DIR / "customer_willingness.csv", index=False)
    tariff_sensitivity.to_csv(RESULTS_DIR / "tariff_sensitivity.csv", index=False)
    (RESULTS_DIR / "run_metadata.json").write_text(json.dumps({
        "detail_day": DETAIL_DAY,
        "multi_day_sample": multi_days,
        "flat_tariff_eur_per_kwh": float(single_day_summary["flat_tariff_eur_per_kwh"].iloc[0]),
    }, indent=2), encoding="utf-8")

    bau_aggregate = single_results["optimized_fixed_window"].aggregate_kw * 0 + single_day_summary.loc[single_day_summary["scenario"] == "business_as_usual", "peak_kw"].iloc[0]
    # Use reconstructed BAU from a fresh pass for plotting.
    detail_sessions = load_sessions_from_table(SESSIONS_PATH, day=DETAIL_DAY, dt_minutes=DT_MINUTES)
    bau_schedule = build_bau_schedule(detail_sessions, 1440)
    bau_aggregate = bau_schedule.sum(axis=1)

    plot_vertical_profiles(price_minute, bau_aggregate, single_results, GENERATED_DIR / "aggregate_profiles.pdf")
    plot_peak_comparison(single_day_summary, GENERATED_DIR / "peak_comparison.pdf")
    plot_tariff_sensitivity(tariff_sensitivity, GENERATED_DIR / "tariff_sensitivity.pdf")
    plot_multiday_summary(multiday_summary, GENERATED_DIR / "multiday_summary.pdf")

    build_tables(single_day_summary, multiday_summary, customer_table, tariff_sensitivity, GENERATED_DIR)


if __name__ == "__main__":
    main()
