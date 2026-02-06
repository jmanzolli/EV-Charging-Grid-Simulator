import pandas as pd
import numpy as np

def build_bau_loader(
    df,
    day=None,
    power_col=None,
    socket_col="Código. Ponto (Tomada)",
    freq="1min"
):
    """
    Constrói o loader BAU para um dia específico, agregando potência minuto a minuto.

    Parâmetros
    ----------
    df : pd.DataFrame
        DataFrame original com start_dt, end_dt e coluna de potência.
    day : date ou str (opcional)
        Dia a processar. Se None, escolhe automaticamente o dia com mais sessões.
    power_col : str (opcional)
        Coluna de potência. Se None, tenta detectar automaticamente.
    socket_col : str
        Coluna que identifica o ponto/tomada.
    freq : str
        Frequência da timeline (default: 1 minuto).

    Retorna
    -------
    bau_df_day : pd.DataFrame
        Matriz minuto × tomada com energia agregada.
    df_day : pd.DataFrame
        Subconjunto do df apenas com sessões do dia.
    metadata : dict
        Informações auxiliares (sockets, timeline, day_start, day_end).
    """

    # --- Preparação das datas ---
    df = df.copy()
    df["start_dt"] = pd.to_datetime(df["start_dt"])
    df["end_dt"] = pd.to_datetime(df["end_dt"])

    # --- Escolha automática da coluna de potência ---
    if power_col is None:
        if "avg_power_real" in df.columns:
            power_col = "avg_power_real"
        elif "avg_power_cal" in df.columns:
            power_col = "avg_power_cal"
        else:
            raise ValueError("Nenhuma coluna de potência encontrada no DataFrame.")

    # --- Escolha automática do dia com mais sessões ---
    if day is None:
        sessions_per_day = df.groupby(df["start_dt"].dt.date).size().sort_values(ascending=False)
        day = sessions_per_day.index[0]

    day_start = pd.Timestamp(day)
    day_end = day_start + pd.Timedelta(days=1)

    # --- Filtrar sessões do dia ---
    df_day = df[df["start_dt"].dt.date == day].copy()
    df_day = df_day[df_day[socket_col].notna()].copy()

    # --- Sockets únicos ---
    sockets = sorted(df_day[socket_col].unique().tolist())

    # --- Timeline minuto a minuto ---
    timeline = pd.date_range(day_start, day_end, freq=freq, inclusive="left")

    # --- Matriz BAU inicializada a zero ---
    bau_df_day = pd.DataFrame(0.0, index=timeline, columns=sockets)

    # --- Loop pelas sessões ---
    for _, row in df_day.iterrows():
        start = row["start_dt"]
        end = row["end_dt"]
        p = float(row[power_col])
        sock = row[socket_col]

        # clamp ao intervalo do dia
        s = max(start, day_start)
        e = min(end, day_end)

        if s >= e or p <= 0:
            continue

        power_per_second = p / 60

        # primeiro minuto
        first_minute = s.replace(second=0, microsecond=0)
        seconds_first = 60 - s.second
        bau_df_day.loc[first_minute, sock] += power_per_second * seconds_first

        # último minuto
        last_minute = e.replace(second=0, microsecond=0)
        seconds_last = e.second

        if last_minute < day_end:
            bau_df_day.loc[last_minute, sock] += power_per_second * seconds_last

        # minutos completos
        current = first_minute + pd.Timedelta(minutes=1)
        while current < last_minute:
            bau_df_day.loc[current, sock] += p
            current += pd.Timedelta(minutes=1)

    metadata = {
        "day": day,
        "day_start": day_start,
        "day_end": day_end,
        "sockets": sockets,
        "timeline": timeline,
        "power_col": power_col,
        "socket_col": socket_col,
    }

    return bau_df_day, df_day, metadata