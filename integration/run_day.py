"""Replay a day with a new charging decision every 15 minutes."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from integration.run_snapshot import (
    FORECAST_ROOT, ROOT, INTERVAL, MINUTE, FEEDER_LIMIT_KW,
    load_sessions, known_reference_power_15min, load_profiles, optimize,
)

TOL = 1e-6


def run_day(day, forecast_csv, workbook, *, use_forecast=True, feeder_limit_kw=FEEDER_LIMIT_KW, departure_buffer_frac=0.0, finish_sessions=False, horizon_csv=None, horizon_minutes=15, save=True):
    if not np.isfinite(departure_buffer_frac) or departure_buffer_frac < 0:
        raise ValueError("Departure buffer must be finite and nonnegative.")
    day = pd.Timestamp(day).normalize()
    end = day + pd.Timedelta(days=1)
    forecast = pd.read_csv(forecast_csv, parse_dates=["Date"]).set_index("Date")
    forecast = forecast["Optimized LSTM"]
    issues = pd.date_range(day, end, freq=INTERVAL, inclusive="left")
    expected = issues[1:]
    if not forecast.index.is_unique:
        raise ValueError("Forecast timestamps must be unique.")
    predictions = forecast.reindex(expected)
    if not np.isfinite(predictions).all() or (predictions < 0).any():
        raise ValueError("A finite nonnegative forecast is required for every in-day target.")

    if horizon_minutes not in (15, 30, 60) or (horizon_csv is None and horizon_minutes != 15):
        raise ValueError("Use a multi-horizon forecast for 30- and 60-minute horizons.")
    leads = tuple(range(15, horizon_minutes + 1, 15))
    if horizon_csv is not None:
        profiles = pd.read_csv(horizon_csv, parse_dates=["issue_time", "target_time"])
        if (profiles.target_time != profiles.issue_time + pd.to_timedelta(profiles.lead_minutes, unit="min")).any():
            raise ValueError("Multi-horizon target times must match issue times and leads.")
        profiles = profiles.set_index(["issue_time", "lead_minutes"], verify_integrity=True).forecast_kw
        required = [(issue, lead) for issue in issues for lead in leads
                    if issue + pd.Timedelta(minutes=lead) < end]
        values = profiles.reindex(required)
        if not np.isfinite(values).all() or (values < 0).any():
            raise ValueError("Missing or invalid multi-horizon forecasts.")

    sessions = load_sessions(workbook)
    sessions = sessions.loc[
        (sessions.start < end) & (sessions.end > day) & (sessions.energy_kWh > 0)
    ].copy()
    average = sessions.energy_kWh / ((sessions.end - sessions.start) / pd.Timedelta(hours=1))
    extra_minutes = np.ceil(departure_buffer_frac * ((sessions.end - sessions.start) / MINUTE))
    deadline = sessions.end.dt.ceil("min") + pd.to_timedelta(extra_minutes, unit="min")
    first_issue = sessions.start.dt.ceil("15min").clip(lower=day)
    # Arrivals between decisions follow observed average power until the next
    # decision. Pre-day charging uses the same historical reference.
    reference_end = pd.concat([first_issue, sessions.end], axis=1).min(axis=1)
    remaining = average * ((sessions.end - reference_end) / pd.Timedelta(hours=1))
    prices, base = load_profiles()
    replay_end = end
    if finish_sessions and not deadline.empty:
        replay_end = max(end, deadline.max().ceil("15min"))
    issues = pd.date_range(day, replay_end, freq=INTERVAL, inclusive="left")
    minutes = pd.date_range(day, replay_end, freq=MINUTE, inclusive="left")
    applied = pd.DataFrame(0.0, index=minutes, columns=sessions.index)
    arrival_power = applied.copy()
    for sid, session in sessions.iterrows():
        starts = minutes[(minutes < reference_end[sid]) & (minutes + MINUTE > session.start)]
        overlap = (starts + MINUTE).where(starts + MINUTE < reference_end[sid], reference_end[sid])
        overlap -= starts.where(starts > session.start, session.start)
        arrival_power.loc[starts, sid] = average[sid] * (overlap / MINUTE)
    uncontrolled = arrival_power.sum(axis=1)

    records = []
    applied_reserve = pd.Series(0.0, index=minutes)
    previous_reserve = 0.0
    for issue in issues:
        target = issue + INTERVAL
        known_kw = known_reference_power_15min(sessions, issue)
        hub_kw = forecast.get(target, np.nan)
        if horizon_csv is not None:
            hub_kw = profiles.get((issue, 15), np.nan) if target < end else np.nan
        future_reserves = []
        for lead in leads:
            lead_delta = pd.Timedelta(minutes=lead)
            prediction = hub_kw if lead == 15 else profiles.get((issue, lead), np.nan)
            if use_forecast and pd.notna(prediction) and (horizon_csv is None or issue + lead_delta < end):
                reference = known_kw if lead == 15 else known_reference_power_15min(sessions, issue, lead_delta)
                future_reserves.append(max(0.0, float(prediction) - reference))
            else:
                future_reserves.append(0.0)
        next_reserve = future_reserves[0]
        # Remove the reference demand of arrivals now known from the prior
        # forecast's residual before reserving capacity for further arrivals.
        new_known = sessions.loc[(sessions.start > issue - INTERVAL) & (sessions.start <= issue)]
        # The helper evaluates the next interval. For the current interval,
        # use the overlap directly for the newly known sessions.
        overlap = (new_known.end.clip(upper=target) - issue).clip(lower=pd.Timedelta(0))
        new_reference = float((average.loc[new_known.index] * (overlap / INTERVAL)).sum())
        current_reserve = max(0.0, previous_reserve - new_reference)
        active = sessions.index[(first_issue <= issue) & (deadline > issue) & (remaining > TOL)]
        applied_reserve.loc[issue:target - MINUTE] = current_reserve
        planned_peak = float(np.max(base[issue.hour * 60 + issue.minute:issue.hour * 60 + issue.minute + 15] + current_reserve))
        if len(active):
            model_sessions = pd.DataFrame({
                "session_id": active,
                "connector": "unknown",
                "t_start": 0,
                "t_end": ((deadline.loc[active] - issue) / MINUTE).astype(int),
                "E_kWh": remaining.loc[active],
                "Pmax_kW": average.loc[active],
            })
            horizon = max(15 + horizon_minutes, model_sessions.t_end.max())
            times = pd.date_range(issue, periods=horizon, freq=MINUTE)
            minute_of_day = times.hour * 60 + times.minute
            reserve = np.zeros(horizon)
            reserve[:15] = current_reserve
            reserve[15:15 + horizon_minutes] = np.repeat(future_reserves, 15)
            try:
                power, _ = optimize(model_sessions, pd.Series(prices[minute_of_day]),
                                    pd.Series(base[minute_of_day] + reserve), feeder_limit_kw)
            except Exception as exc:
                raise RuntimeError(f"Optimization failed at {issue}") from exc
            planned_peak = float((power.sum(axis=1) + base[minute_of_day] + reserve).max())
            executed = power.iloc[:15].set_axis(times[:15])
            applied.loc[executed.index, active] = executed
            remaining.loc[active] -= executed.sum() / 60
        records.append({
            "issue_time": issue, "forecast_time": target,
            "active_sessions": len(active), "hub_forecast_kw": hub_kw,
            "known_reference_kw": known_kw, "next_reserve_kw": next_reserve,
            "applied_reserve_kw": current_reserve, "planned_peak_kw": planned_peak,
        })
        previous_reserve = next_reserve

    if (remaining[deadline <= replay_end].abs() > TOL).any():
        raise RuntimeError("Some sessions departed before their energy was delivered.")
    minute_of_day = minutes.hour * 60 + minutes.minute
    schedule = applied.rename(columns=lambda sid: f"session_{sid}_kw")
    schedule["optimized_ev_kw"] = applied.sum(axis=1)
    schedule["uncontrolled_arrivals_kw"] = uncontrolled
    schedule["price_eur_per_kwh"] = prices[minute_of_day]
    schedule["baseload_kw"] = base[minute_of_day]
    schedule["reserve_kw"] = applied_reserve
    schedule["realized_feeder_kw"] = schedule.baseload_kw + schedule.optimized_ev_kw + uncontrolled
    schedule.index.name = "timestamp"
    decisions = pd.DataFrame(records)
    output_dir = ROOT / "results/integration"
    limit_suffix = "" if feeder_limit_kw == FEEDER_LIMIT_KW else f"_{feeder_limit_kw:g}kW"
    if departure_buffer_frac:
        limit_suffix += f"_buffer{departure_buffer_frac * 100:g}pct"
    if finish_sessions:
        limit_suffix += "_complete_sessions"
    if horizon_csv is not None:
        limit_suffix += f"_lstm{horizon_minutes}min"
    scenario_suffix = limit_suffix + ("" if use_forecast else "_zero_reserve")
    if save:
        output_dir.mkdir(parents=True, exist_ok=True)
        schedule.to_csv(output_dir / f"rolling_schedule_{day:%Y-%m-%d}{scenario_suffix}.csv")
        decisions.to_csv(output_dir / f"rolling_decisions_{day:%Y-%m-%d}{scenario_suffix}.csv", index=False)
        print(f"{len(decisions)} decisions | {(decisions.active_sessions > 0).sum()} solves")
        print(f"Optimized energy: {schedule.optimized_ev_kw.sum() / 60:.2f} kWh")
        print(f"Arrival energy before first decision: {uncontrolled.sum() / 60:.2f} kWh")
        if finish_sessions:
            delivered = applied + arrival_power
            session_totals = pd.DataFrame({
                "delivered_kwh": delivered.sum() / 60,
                "cost_eur": delivered.mul(schedule.price_eur_per_kwh, axis=0).sum() / 60,
            }).rename_axis("session_id")
            session_totals.to_csv(output_dir / f"rolling_sessions_{day:%Y-%m-%d}{scenario_suffix}.csv")
        print(f"Energy remaining at end of replay: {remaining.clip(lower=0).sum():.2f} kWh")
        print(f"Peak realized feeder load: {schedule.realized_feeder_kw.max():.2f} kW")
        print(f"Minutes exceeding feeder limit: {(schedule.realized_feeder_kw > feeder_limit_kw + TOL).sum()}")
        print(f"Results saved to: {output_dir}")
    schedule.attrs["remaining_kwh"] = float(remaining.clip(lower=0).sum())
    return schedule, decisions


def compare_reserves(day, forecast_csv, workbook, *, feeder_limit_kw=FEEDER_LIMIT_KW, departure_buffer_frac=0.0, finish_sessions=False, horizon_csv=None, horizon_minutes=15):
    """Compare energy actually delivered in the two rolling replays."""
    rows = {}
    plans = {}
    for name, use_forecast in (("Reserva zero", False), ("LSTM sem margem", True)):
        print(f"\n{name}")
        schedule, _ = run_day(day, forecast_csv, workbook, use_forecast=use_forecast,
                              feeder_limit_kw=feeder_limit_kw, departure_buffer_frac=departure_buffer_frac, finish_sessions=finish_sessions,
                              horizon_csv=horizon_csv, horizon_minutes=horizon_minutes)
        plans[name] = schedule.filter(regex=r"^session_")
        ev_kw = schedule.optimized_ev_kw + schedule.uncontrolled_arrivals_kw
        rows[name] = {
            "Custo de energia (€)": (ev_kw * schedule.price_eur_per_kwh).sum() / 60,
            "Energia entregue (kWh)": ev_kw.sum() / 60,
            "Pico do alimentador (kW)": schedule.realized_feeder_kw.max(),
            "Minutos acima do limite": int((schedule.realized_feeder_kw > feeder_limit_kw + TOL).sum()),
            ("Energia pendente no fim (kWh)" if finish_sessions else "Energia pendente à meia-noite (kWh)"): schedule.attrs["remaining_kwh"],
        }
    session_delta = plans["LSTM sem margem"] - plans["Reserva zero"]
    changed = session_delta.abs().gt(TOL).any(axis=1)
    print(f"Minutos com alterações por sessão: {changed.sum()}")
    if changed.any():
        print(f"Primeira alteração: {changed.index[changed][0]}")
    print(f"Maior diferença na potência EV agregada: {session_delta.sum(axis=1).abs().max():.2f} kW")
    comparison = pd.DataFrame.from_dict(rows, orient="index").rename_axis("Cenário")
    comparison.loc["Diferença (LSTM − zero)"] = (
        comparison.loc["LSTM sem margem"] - comparison.loc["Reserva zero"]
    )
    limit_suffix = "" if feeder_limit_kw == FEEDER_LIMIT_KW else f"_{feeder_limit_kw:g}kW"
    if departure_buffer_frac:
        limit_suffix += f"_buffer{departure_buffer_frac * 100:g}pct"
    if finish_sessions:
        limit_suffix += "_complete_sessions"
    if horizon_csv is not None:
        limit_suffix += f"_lstm{horizon_minutes}min"
    output_csv = ROOT / "results/integration" / f"rolling_comparison_{pd.Timestamp(day):%Y-%m-%d}{limit_suffix}.csv"
    comparison.to_csv(output_csv)
    comparison.attrs["plan_changes"] = {
        "Minutos com alterações por sessão": int(changed.sum()),
        "Primeira alteração": changed.index[changed][0] if changed.any() else None,
        "Maior diferença na potência EV agregada (kW)": float(session_delta.sum(axis=1).abs().max()),
    }
    return comparison


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--day", default="2025-10-06")
    parser.add_argument("--forecast", type=Path, default=FORECAST_ROOT / "outputs/forecast_comparison_2025-10-06.csv")
    parser.add_argument("--sessions", type=Path, default=FORECAST_ROOT / "input/ev_charging_analysis_output.xlsx")
    args = parser.parse_args()
    run_day(args.day, args.forecast, args.sessions)
