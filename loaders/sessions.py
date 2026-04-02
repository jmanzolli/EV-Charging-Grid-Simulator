from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def _read_table(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    suffix = path.suffix.lower()

    if suffix == ".parquet":
        return pd.read_parquet(path).copy()
    if suffix == ".csv":
        return pd.read_csv(path).copy()

    raise ValueError(f"Unsupported sessions file format: {path}")


def _parse_timestamp_column(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        raise ValueError(f"Column '{col}' not found.")

    series = df[col]
    if np.issubdtype(series.dtype, np.datetime64):
        return pd.to_datetime(series, errors="coerce")

    # Raw charging exports often store timestamps as YYYYMMDDHHMMSS integers/strings.
    parsed = pd.to_datetime(series.astype(str), format="%Y%m%d%H%M%S", errors="coerce")
    if parsed.notna().any():
        return parsed

    return pd.to_datetime(series, errors="coerce")


def load_sessions_from_table(
    path: str | Path,
    day: str,
    dt_minutes: int = 1,
    time_col_start: str = "Reg.hora",
    time_col_end: str = "end_dt",
    connector_col: str = "Código. Ponto (Tomada)",
    energy_col: str = "Energia (Kwh)",
    pavg_col: str = "avg_power_real",
    power_rating_col: str = "Potência Sessão",
    session_id_col: str = "session_id",
) -> pd.DataFrame:
    """
    Load charging sessions from CSV or parquet and return a model-ready session table.

    Output columns:
      session_id, connector, t_start, t_end, t_start_original, t_end_original,
      duration_min, E_kWh, Pmax_kW, observed_avg_power_kW, original_end_minute
    """

    df = _read_table(path)

    df["start_dt"] = _parse_timestamp_column(df, time_col_start)
    df["end_dt_parsed"] = _parse_timestamp_column(df, time_col_end)

    required = ["start_dt", "end_dt_parsed", connector_col, energy_col, session_id_col]
    df = df.dropna(subset=required).copy()
    df = df.drop_duplicates(
        subset=[session_id_col, connector_col, "start_dt", "end_dt_parsed", energy_col],
        keep="first",
    ).copy()

    day_ts = pd.Timestamp(day)
    next_day = day_ts + pd.Timedelta(days=1)

    # Keep sessions that overlap the analysis day.
    df = df[(df["end_dt_parsed"] > day_ts) & (df["start_dt"] < next_day)].copy()
    if df.empty:
        raise ValueError(f"No sessions overlapping day {day}.")

    df["start_dt_orig"] = df["start_dt"]
    df["end_dt_orig"] = df["end_dt_parsed"]
    df["start_dt_clip"] = df["start_dt_orig"].clip(lower=day_ts, upper=next_day)
    df["end_dt_clip"] = df["end_dt_orig"].clip(lower=day_ts, upper=next_day)

    df["dur_total_h"] = (df["end_dt_orig"] - df["start_dt_orig"]).dt.total_seconds() / 3600.0
    df["dur_clip_h"] = (df["end_dt_clip"] - df["start_dt_clip"]).dt.total_seconds() / 3600.0
    df = df[df["dur_clip_h"] > 0].copy()

    df["E_kWh"] = df[energy_col].astype(float) * (df["dur_clip_h"] / df["dur_total_h"])

    df["t_start"] = ((df["start_dt_clip"] - day_ts).dt.total_seconds() // 60).astype(int)
    df["t_end"] = np.ceil((df["end_dt_clip"] - day_ts).dt.total_seconds() / 60.0).astype(int)

    horizon_minutes = int(24 * 60 / dt_minutes)
    df["t_start"] = df["t_start"].clip(lower=0, upper=horizon_minutes - 1)
    df["t_end"] = df["t_end"].clip(lower=1, upper=horizon_minutes)
    df = df[df["t_end"] > df["t_start"]].copy()

    df["duration_min"] = df["dur_clip_h"] * 60.0
    df["observed_avg_power_kW"] = df[pavg_col].astype(float) if pavg_col in df.columns else (
        df["E_kWh"] / (df["duration_min"] / 60.0)
    )

    # Prefer the charger rating when available, but never below the observed session average.
    if power_rating_col in df.columns:
        rated = pd.to_numeric(df[power_rating_col], errors="coerce").fillna(0.0)
    else:
        rated = pd.Series(0.0, index=df.index)

    connector_rated_max = rated.groupby(df[connector_col]).transform("max")
    df["Pmax_kW"] = np.maximum.reduce([
        df["observed_avg_power_kW"].clip(lower=1e-3).to_numpy(),
        rated.to_numpy(),
        connector_rated_max.to_numpy(),
    ])

    sessions_df = df[[
        session_id_col,
        connector_col,
        "t_start",
        "t_end",
        "duration_min",
        "E_kWh",
        "Pmax_kW",
        "observed_avg_power_kW",
    ]].copy()

    sessions_df = sessions_df.rename(columns={
        session_id_col: "session_id",
        connector_col: "connector",
    })

    sessions_df["t_start_original"] = sessions_df["t_start"]
    sessions_df["t_end_original"] = sessions_df["t_end"]
    sessions_df["original_end_minute"] = sessions_df["t_end"]

    return sessions_df.reset_index(drop=True)


def load_sessions_from_parquet(*args, **kwargs) -> pd.DataFrame:
    """Backward-compatible wrapper kept for older scripts."""
    return load_sessions_from_table(*args, **kwargs)
