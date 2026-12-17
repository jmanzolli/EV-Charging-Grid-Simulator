from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
RC = {'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False}
INPUTS = ['daily_metrics.csv']

def render(data_dir: Path, output_dir: Path):
    d = pd.read_csv(data_dir / 'daily_metrics.csv')
    d = d[d.Conjunto == 'Teste']
    names = ['LSTM diário (kW)', 'Véspera causal (kW)', 'Semana anterior causal (kW)']
    fig, axes = plt.subplots(2, 1, figsize=(7, 6.2), layout='constrained')
    for ax, metric, ylabel in zip(axes, ['Erro energia (kWh)', 'Erro pico (kW)'], ['Daily energy error (kWh)', 'Daily peak error (kW)']):
        ax.boxplot([d.loc[d.Modelo == name, metric].to_numpy() for name in names], tick_labels=['LSTM', 'Previous day', 'Previous week'], showmeans=True)
        ax.axhline(0, color='gray', ls='--', lw=0.8)
        ax.set_ylabel(ylabel)
        ax.grid(axis='y', alpha=0.2)
    for ext in ['pdf', 'png']:
        fig.savefig(output_dir / f'daily_errors.{ext}', dpi=180, bbox_inches='tight')
    plt.close(fig)
