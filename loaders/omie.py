from __future__ import annotations
import pandas as pd

def load_omie_price24_xls(
    path: str,
    row_label_contains: str = "Precio marginal en el sistema portugués",
) -> pd.Series:
    """
    Lê um ficheiro OMIE .XLS em que:
      - a 1ª coluna tem a métrica (texto)
      - as colunas 1..24 (muitas vezes 'Unnamed: 1'..'Unnamed: 24') têm as horas

    Devolve Series com 24 valores (EUR/MWh), index 0..23.
    """
    # Lê sem header para evitar problemas com 'Unnamed' e cabeçalhos em linhas deslocadas
    df = pd.read_excel(path, sheet_name=0, header=None)

    # A coluna 0 deve conter as labels (métricas)
    col0 = df.iloc[:, 0].astype(str)

    mask = col0.str.contains(row_label_contains, case=False, na=False)
    if not mask.any():
        candidates = df.iloc[:, 0].dropna().astype(str).unique().tolist()
        raise ValueError(
            f"Não encontrei a linha com '{row_label_contains}' em {path}.\n"
            f"Algumas labels disponíveis:\n- " + "\n- ".join(candidates[:30])
        )

    row = df.loc[mask].iloc[0]

    # Em OMIE típico, as 24 horas estão nas colunas 1..24
    vals = row.iloc[1:25].tolist()
    price24 = pd.Series(vals, index=range(24), name="price_eur_per_mwh")
    price24 = pd.to_numeric(price24, errors="coerce")

    if price24.isna().any():
        raise ValueError(
            f"Falha ao extrair 24 preços numéricos de {path}. "
            f"Valores obtidos (podem incluir NaN):\n{price24}"
        )

    return price24
