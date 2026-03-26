import pandas as pd
import numpy as np


def load_sessions_from_parquet(
    path: str,
    day: str,
    dt_minutes: int = 1,
    time_col_start: str = "Reg.hora",
    time_col_end: str = "end_dt",
    connector_col: str = "Código. Ponto (Tomada)",
    energy_col: str = "Energia (Kwh)",
    duration_col: str = "duration_min_cal",
    pavg_col: str = "avg_power_real",
    session_id_col: str = "session_id",
) -> pd.DataFrame:
    """
    Lê sessões reais e devolve um sessions_df compatível com o modelo
    session-based.

    Corrige automaticamente sessões que atravessam a meia-noite,
    mantendo apenas a parte da sessão que pertence ao dia analisado.

    Output columns:
      session_id, connector, t_start, t_end, duration_min, E_kWh, Pmax_kW
    """

    df = pd.read_parquet(path).copy()

    # -------------------------------------------------
    # Parse timestamps
    # -------------------------------------------------

    if time_col_start in df.columns:
        if not np.issubdtype(df[time_col_start].dtype, np.datetime64):
            df["start_dt"] = pd.to_datetime(
                df[time_col_start].astype(str),
                format="%Y%m%d%H%M%S",
                errors="coerce"
            )
        else:
            df["start_dt"] = pd.to_datetime(df[time_col_start], errors="coerce")
    else:
        raise ValueError(f"Column '{time_col_start}' not found.")

    if time_col_end in df.columns:
        df["end_dt_parsed"] = pd.to_datetime(df[time_col_end], errors="coerce")
    else:
        raise ValueError(f"Column '{time_col_end}' not found.")

    # -------------------------------------------------
    # Remove linhas inválidas
    # -------------------------------------------------

    df = df.dropna(subset=[
        "start_dt",
        "end_dt_parsed",
        energy_col,
        connector_col,
        session_id_col
    ])

    # -------------------------------------------------
    # Definir horizonte diário
    # -------------------------------------------------

    day_ts = pd.Timestamp(day)
    next_day = day_ts + pd.Timedelta(days=1)

    # manter sessões que intersectam o dia
    df = df[
        (df["end_dt_parsed"] > day_ts) &
        (df["start_dt"] < next_day)
    ].copy()

    if df.empty:
        raise ValueError(f"No sessions overlapping day {day}.")

    # -------------------------------------------------
    # Guardar timestamps originais
    # -------------------------------------------------

    df["start_dt_orig"] = df["start_dt"]
    df["end_dt_orig"] = df["end_dt_parsed"]

    # -------------------------------------------------
    # Cortar sessão ao intervalo do dia
    # -------------------------------------------------

    df["start_dt_clip"] = df["start_dt_orig"].clip(lower=day_ts, upper=next_day)
    df["end_dt_clip"] = df["end_dt_orig"].clip(lower=day_ts, upper=next_day)

    # -------------------------------------------------
    # Durations
    # -------------------------------------------------

    df["dur_total_h"] = (
        (df["end_dt_orig"] - df["start_dt_orig"]).dt.total_seconds() / 3600.0
    )

    df["dur_clip_h"] = (
        (df["end_dt_clip"] - df["start_dt_clip"]).dt.total_seconds() / 3600.0
    )

    df = df[df["dur_clip_h"] > 0].copy()

    # -------------------------------------------------
    # Energia proporcional ao tempo dentro do dia
    # -------------------------------------------------

    df["E_kWh"] = df[energy_col].astype(float) * (
        df["dur_clip_h"] / df["dur_total_h"]
    )

    # -------------------------------------------------
    # Converter para minuto do dia
    # -------------------------------------------------

    df["t_start"] = (
        (df["start_dt_clip"] - day_ts).dt.total_seconds() // 60
    ).astype(int)

    df["t_end"] = np.ceil(
        (df["end_dt_clip"] - day_ts).dt.total_seconds() / 60.0
    ).astype(int)

    T = int(24 * 60 / dt_minutes)

    df["t_start"] = df["t_start"].clip(lower=0, upper=T - 1)
    df["t_end"] = df["t_end"].clip(lower=1, upper=T)

    df = df[df["t_end"] > df["t_start"]].copy()

    # -------------------------------------------------
    # Duration em minutos (dentro do dia)
    # -------------------------------------------------

    df["duration_min"] = df["dur_clip_h"] * 60.0

    # -------------------------------------------------
    # Potência máxima
    # -------------------------------------------------

    if pavg_col in df.columns:
        df["Pmax_kW"] = df[pavg_col].astype(float)
    else:
        df["Pmax_kW"] = df["E_kWh"] / (df["duration_min"] / 60.0)

    df["Pmax_kW"] = df["Pmax_kW"].clip(lower=1e-3)

    # -------------------------------------------------
    # Output final
    # -------------------------------------------------

    sessions_df = df[[
        session_id_col,
        connector_col,
        "t_start",
        "t_end",
        "duration_min",
        "E_kWh",
        "Pmax_kW"
    ]].copy()

    sessions_df = sessions_df.rename(columns={
        session_id_col: "session_id",
        connector_col: "connector"
    })

    return sessions_df.reset_index(drop=True)

if __name__ == "__main__":

    import matplotlib.pyplot as plt
    import seaborn as sns

    sns.set_style("whitegrid")

    SESSIONS_PATH = "Datasets/cleaned_charging_sessions_coimbra.parquet"
    DAY = "2024-10-18"

    sessions_df = load_sessions_from_parquet(
        path=SESSIONS_PATH,
        day=DAY,
        dt_minutes=1
    )

    print("\n--- Sessions DF ---")
    print("Number of sessions:", len(sessions_df))
    print("Total energy (kWh):", sessions_df["E_kWh"].sum())
    print(sessions_df.head())

    # -------------------------------------------------
    # 1. Duration distribution
    # -------------------------------------------------

    plt.figure(figsize=(6,4))

    sns.histplot(
        sessions_df["duration_min"],
        bins=30
    )

    plt.xlabel("Session duration (minutes)")
    plt.ylabel("Count")
    plt.title("Distribution of session durations")

    plt.tight_layout()
    plt.show()

    # -------------------------------------------------
    # 2. Energy per session
    # -------------------------------------------------

    plt.figure(figsize=(6,4))

    sns.histplot(
        sessions_df["E_kWh"],
        bins=30
    )

    plt.xlabel("Energy per session (kWh)")
    plt.ylabel("Count")
    plt.title("Energy distribution per session")

    plt.tight_layout()
    plt.show()

    # -------------------------------------------------
    # 3. Power distribution
    # -------------------------------------------------

    plt.figure(figsize=(6,4))

    sns.histplot(
        sessions_df["Pmax_kW"],
        bins=30
    )

    plt.xlabel("Average charging power (kW)")
    plt.ylabel("Count")
    plt.title("Charging power distribution")

    plt.tight_layout()
    plt.show()

    # -------------------------------------------------
    # 4. Timeline of sessions
    # -------------------------------------------------

    plt.figure(figsize=(10,6))

    for i, row in sessions_df.iterrows():

        plt.plot(
            [row["t_start"]/60, row["t_end"]/60],
            [i, i],
            linewidth=2
        )

    plt.xlabel("Hour of day")
    plt.ylabel("Session index")
    plt.title("Timeline of charging sessions")

    plt.xlim(0,24)

    plt.tight_layout()
    plt.show()

    # -------------------------------------------------
    # 5. Number of active sessions
    # -------------------------------------------------

    T = 1440
    active_sessions = np.zeros(T)

    for _, row in sessions_df.iterrows():
        active_sessions[row["t_start"]:row["t_end"]] += 1

    plt.figure(figsize=(10,4))

    plt.plot(active_sessions)

    plt.xlabel("Minute of day")
    plt.ylabel("Active sessions")
    plt.title("Number of active charging sessions")

    plt.tight_layout()
    plt.show()