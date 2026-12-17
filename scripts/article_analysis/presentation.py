"""English presentation of legacy result schemas, without changing saved CSV keys."""
import builtins
import pandas as pd
from IPython.display import display as _display

_TRANSLATIONS = {
    'Selecionado pela validação:': 'Selected by validation:',
    'preço de referência de': 'reference price on',
    'Redução': 'Reduction', 'redução': 'reduction', ' dias': ' days',
    'Potência agregada (kW)': 'Aggregate power (kW)',
    'Energia conservada': 'Energy preserved',
    'Redução média nos dias viáveis (€)': 'Mean saving on feasible days (EUR)',
    'Custo original nos dias viáveis (€)': 'Original cost on feasible days (EUR)',
    'Custo otimizado nos dias viáveis (€)': 'Optimized cost on feasible days (EUR)',
    'Redução total nos dias viáveis (€)': 'Total saving on feasible days (EUR)',
    'Redução pico vs min. custo (kW)': 'Peak reduction vs cost minimization (kW)',
    'Acréscimo custo vs min. custo (€)': 'Extra cost vs cost minimization (EUR)',
    'Acréscimo médio custo (€)': 'Mean extra cost (EUR)',
    'Previsão diária (kW)': 'Daily forecast (kW)',
    'LSTM diário (kW)': 'Daily LSTM (kW)',
    'Véspera causal (kW)': 'Causal previous day (kW)',
    'Semana anterior causal (kW)': 'Causal previous week (kW)',
    'Pico médio min. custo (kW)': 'Mean daily cost-minimized peak (kW)',
    'Pico médio min. pico (kW)': 'Mean daily peak-minimized peak (kW)',
    'Pico médio original (kW)': 'Mean original daily peak (kW)',
    'Custo médio min. custo (€)': 'Mean cost-minimized cost (EUR)',
    'Custo médio min. pico (€)': 'Mean peak-minimized cost (EUR)',
    'Custo médio original (€)': 'Mean original cost (EUR)',
    'Previsão otimizada': 'Optimized forecast', 'BAU otimizado': 'Optimized BAU',
    'BAU corrigido': 'Corrected BAU', 'Previsão diária': 'Daily forecast',
    'Previsão perfeita': 'Perfect agreement', 'Época escolhida': 'Selected epoch',
    'RMSE global': 'RMSE', 'R² global': 'R²',
    'MAE energia diária': 'Daily energy MAE', 'RMSE energia diária': 'Daily energy RMSE',
    'Viés energia diário': 'Daily energy bias', 'MAE pico diário': 'Daily peak MAE',
    'Energia real': 'BAU energy', 'Energia prevista': 'Forecast energy',
    'Erro energia': 'Energy error', 'Erro pico': 'Peak error',
    'Potência real': 'BAU power', 'Potência prevista': 'Predicted power',
    'Huber loss normalizada': 'Huber loss (standardized targets)',
    'Dias com custo menor': 'Days with lower cost', 'Dias com custo maior': 'Days with higher cost',
    'Dias avaliados': 'Evaluated days', 'Dias viáveis': 'Feasible days',
    'Dias inviáveis': 'Infeasible days', 'Redução média pico': 'Mean peak reduction',
    'Custo min. custo': 'Cost-minimized cost', 'Custo min. pico': 'Peak-minimized cost',
    'Pico min. custo': 'Cost-minimized peak', 'Pico min. pico': 'Peak-minimized peak',
    'Custo original': 'Original cost', 'Pico original': 'Original peak',
    'Bloco origem': 'Source slot', 'Bloco destino': 'Delivery slot',
    'Data origem': 'Source time', 'Data destino': 'Delivery time',
    'Adiamento': 'Postponement', 'Tarifa': 'Reference price',
    'Pico médio 15 min': '15-min peak', 'Pico 15 min': '15-min peak',
    'Energia do perfil': 'Input energy', 'Limite original': 'Original ceiling',
    'Dias': 'Days', 'Dia': 'Day', 'Conjunto': 'Split', 'Modelo': 'Model',
    'Cenário': 'Scenario', 'Estratégia': 'Strategy', 'Estado': 'Status',
    'Perfil': 'Profile', 'Blocos': 'Intervals', 'Energia': 'Energy',
    'Custo': 'Cost', 'Pico': 'Peak', 'Limite': 'Ceiling', 'Data': 'Time',
    'Validação': 'Validation', 'Teste': 'Test', 'Treino': 'Training', 'Época': 'Epoch',
    'Previsão': 'Forecast', 'Previsto': 'Forecast', 'Real': 'BAU',
    'Min. custo': 'Cost minimization', 'Min. pico': 'Peak minimization',
    'minimizar custo versus minimizar pico': 'cost versus peak minimization',
    'minimizar custo': 'cost minimization', 'minimizar pico': 'peak minimization',
    'dias fora do treino': 'days excluded from fitting',
    'duplicados corrigidos': 'duplicates corrected',
    'adiamento máximo': 'maximum postponement',
    'Cada otimização respeita o pico do próprio perfil de entrada':
        "Each optimization respects its input profile's original peak",
    'energia conservada': 'energy preserved', 'minimização do pico': 'peak minimization',
    'desempate por menor custo': 'cost tie-breaking',
    'potência dos veículos': 'EV power', 'perfis agregados': 'aggregate profiles',
    'quatro cenários agregados': 'four aggregate scenarios',
    'Picos limitados ao respetivo original': 'Peaks capped by their corresponding original',
    'preço de referência': 'reference price', 'Preço OMIE referência': 'OMIE reference price',
    'Resumo': 'Summary', 'poupança': 'saving', 'viável': 'feasible',
    'custo original': 'original cost', 'custo otimizado': 'optimized cost',
    'custo': 'cost', 'pico': 'peak', 'original': 'original',
}


def english(value):
    if isinstance(value, (list, tuple)):
        return type(value)(english(v) for v in value)
    if not isinstance(value, str):
        return value
    for source in sorted(_TRANSLATIONS, key=len, reverse=True):
        value = value.replace(source, _TRANSLATIONS[source])
    return value


def display_english(*objects, **kwargs):
    converted = []
    for value in objects:
        if isinstance(value, pd.DataFrame):
            value = value.copy()
            value.columns = [english(c) for c in value.columns]
            value.index = value.index.map(english)
            if value.index.name:
                value.index.name = english(value.index.name)
            for col in value.columns:
                if pd.api.types.is_string_dtype(value[col].dtype):
                    value[col] = value[col].map(english)
        elif isinstance(value, pd.Series):
            value = value.copy()
            value.index = value.index.map(english)
        converted.append(value)
    return _display(*converted, **kwargs)


def print_english(*objects, **kwargs):
    return builtins.print(*(english(o) for o in objects), **kwargs)
