"""Replay one 15-minute-ahead forecast against the session-based optimizer."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from pyomo.opt import assert_optimal_termination

from ev_smart_charging_sessions import (
    build_model_from_sessions,
    extract_solution_sessions,
    solve_model,
)
from main_sessions import (
    BASELOAD_COL,
    BASELOAD_SHEET,
    BASELOAD_XLS_PATH,
    FEEDER_LIMIT_KW,
    OMIE_XLS_PATH,
    expand_hourly_to_T,
    load_omie_price24_xls,
)

ROOT = Path(__file__).resolve().parents[1]
FORECAST_ROOT = ROOT / "forecasting"
INTERVAL = pd.Timedelta(minutes=15)
MINUTE = pd.Timedelta(minutes=1)


def load_sessions(workbook):
    raw = pd.read_excel(workbook, sheet_name="raw_clean").drop_duplicates()
    sessions = pd.DataFrame({
        "start": pd.to_datetime(raw["start_dt"], errors="coerce"),
        "end": pd.to_datetime(raw["end_dt"], errors="coerce"),
        "energy_kWh": pd.to_numeric(raw["Energia (Kwh)"], errors="coerce"),
    })
    valid = (
        (sessions["end"] > sessions["start"])
        & np.isfinite(sessions["energy_kWh"])
        & (sessions["energy_kWh"] >= 0)
    )
    return sessions.loc[valid].reset_index(drop=True)


def known_reference_power_15min(sessions, current_time, lead=INTERVAL):
    target = current_time + lead
    known = sessions.loc[
        (sessions["start"] <= current_time) & (sessions["end"] > target)
    ]
    overlap = known["end"].clip(upper=target + INTERVAL) - target
    fraction = overlap / (known["end"] - known["start"])
    return float((known["energy_kWh"] * fraction).sum() / 0.25)


def load_profiles():
    prices = load_omie_price24_xls(str(ROOT / OMIE_XLS_PATH)).to_numpy() / 1000
    base = pd.read_excel(ROOT / BASELOAD_XLS_PATH, sheet_name=BASELOAD_SHEET)
    return expand_hourly_to_T(prices, 1440), expand_hourly_to_T(base[BASELOAD_COL].to_numpy(), 1440)


def optimize(model_sessions, price, effective_load, feeder_limit_kw=FEEDER_LIMIT_KW):
    if (effective_load > feeder_limit_kw).any():
        raise ValueError("Base load and forecast alone exceed the feeder limit.")
    model = build_model_from_sessions(model_sessions, price, effective_load, feeder_limit_kw)
    result = solve_model(model, tee=False)
    assert_optimal_termination(result)
    power, _, summary = extract_solution_sessions(model)
    return power, summary


def run_snapshot(current_time, forecast_csv, workbook):
    if current_time != current_time.floor("15min"):
        raise ValueError("The issue time must align with a 15-minute boundary.")
    target = current_time + INTERVAL
    forecast = pd.read_csv(forecast_csv, parse_dates=["Date"]).set_index("Date")
    if not forecast.index.is_unique:
        raise ValueError("Forecast timestamps must be unique.")
    hub_kw = float(forecast.at[target, "Optimized LSTM"])
    if not np.isfinite(hub_kw) or hub_kw < 0:
        raise ValueError("The hub forecast must be finite and nonnegative.")

    sessions = load_sessions(workbook)
    known_kw = known_reference_power_15min(sessions, current_time)
    reserve_kw = max(0.0, hub_kw - known_kw)

    # Historical replay assumes departure and remaining energy are known.
    # Use observed average power as the proxy rating and round departure up
    # to the minute grid so the estimated remaining energy fits the window.
    active = sessions.loc[
        (sessions["start"] <= current_time) & (sessions["end"] > current_time)
        & (sessions["energy_kWh"] > 0)
    ].copy()
    if active.empty:
        raise ValueError("No active charging sessions at this issue time.")
    remaining = active["end"] - current_time
    average_kw = active["energy_kWh"] / (
        (active["end"] - active["start"]).dt.total_seconds() / 3600
    )
    model_sessions = pd.DataFrame({
        "session_id": active.index,
        "connector": "unknown",
        "t_start": 0,
        "t_end": (remaining.dt.ceil("min") / MINUTE).astype(int),
        "E_kWh": average_kw * remaining.dt.total_seconds() / 3600,
        "Pmax_kW": average_kw,
    })

    horizon = max(30, model_sessions["t_end"].max())
    times = pd.date_range(current_time, periods=horizon, freq="min")
    minute_of_day = times.hour * 60 + times.minute
    prices, base = load_profiles()
    price = pd.Series(prices[minute_of_day])
    baseload = pd.Series(base[minute_of_day])
    reserve = pd.Series(np.where((times >= target) & (times < target + INTERVAL), reserve_kw, 0.0))
    effective_load = baseload + reserve
    power, summary = optimize(model_sessions, price, effective_load)
    expected_energy = model_sessions.set_index("session_id")["E_kWh"]
    np.testing.assert_allclose(power.sum() / 60, expected_energy, atol=1e-6)
    feeder_kw = power.sum(axis=1) + effective_load
    if (feeder_kw > FEEDER_LIMIT_KW + 1e-6).any():
        raise RuntimeError("Optimized schedule exceeded the feeder limit.")
    print(f"{current_time} -> {target}")
    print(f"Hub forecast: {hub_kw:.2f} kW | Known reference: {known_kw:.2f} kW")
    print(f"Reserve: {reserve_kw:.2f} kW | Target headroom: {(FEEDER_LIMIT_KW - effective_load.iloc[15:30]).min():.2f} kW")
    print(f"Optimal: {len(active)} sessions | {expected_energy.sum():.2f} kWh | €{summary['total_cost_eur']:.2f}")
    print(f"Peak feeder load including reserve: {feeder_kw.max():.2f} kW")

    schedule = power.rename(columns=lambda session: f"session_{session}_kw")
    schedule["optimized_ev_kw"] = power.sum(axis=1)
    schedule["baseload_kw"] = baseload
    schedule["reserve_kw"] = reserve
    schedule["feeder_kw"] = feeder_kw
    schedule.index = times.rename("timestamp")

    output_dir = ROOT / "results" / "integration"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_csv = output_dir / f"schedule_{current_time:%Y-%m-%d_%H%M}.csv"
    schedule.to_csv(output_csv)
    print(f"Schedule saved to: {output_csv}")
    return schedule


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issue-time", default="2025-10-06 14:00")
    parser.add_argument("--forecast", type=Path, default=FORECAST_ROOT / "outputs/forecast_comparison_2025-10-06.csv")
    parser.add_argument("--sessions", type=Path, default=FORECAST_ROOT / "input/ev_charging_analysis_output.xlsx")
    args = parser.parse_args()
    run_snapshot(pd.Timestamp(args.issue_time), args.forecast, args.sessions)
