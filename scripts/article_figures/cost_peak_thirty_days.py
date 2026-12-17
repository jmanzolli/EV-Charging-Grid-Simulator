from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
RC = {'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False}
INPUTS = ['cost_peak_all_scenarios.csv']

def render(data_dir: Path, output_dir: Path):
    BLUE = '#3A86FF'
    TEAL = '#2a9d8f'
    GOLD = '#e9c46a'
    ORANGE = '#f4a261'
    RED = '#bc4749'
    PURPLE = '#6a4c93'
    PRICE = '#495057'
    strategies = [('Original', 'Original', BLUE, '-'), ('Min. custo', 'Cost minimization', TEAL, '-'), ('Min. pico', 'Peak minimization', PURPLE, '-')]
    handles = [Line2D([0], [0], color=BLUE, lw=1.6, label='BAU reference'), Line2D([0], [0], color=BLUE, ls='--', lw=1.6, label='Original forecast'), Line2D([0], [0], color=TEAL, lw=1.6, label='Cost minimization'), Line2D([0], [0], color=PURPLE, lw=1.6, label='Peak minimization')]
    r = pd.read_csv(data_dir / 'cost_peak_all_scenarios.csv')
    fig, axes = plt.subplots(4, 1, figsize=(7.5, 9), sharex=True)
    fig.subplots_adjust(left=0.12, right=0.98, bottom=0.07, top=0.88, hspace=0.42)
    fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.54, 0.99), ncol=2, frameon=False, fontsize=9)
    for j, (profile, label) in enumerate([('BAU', 'BAU'), ('Previsão', 'Forecast demand')]):
        for k, (metric, ylabel) in enumerate([('Custo (€)', 'Daily cost (EUR)'), ('Pico 15 min (kW)', 'Daily EV peak (kW)')]):
            ax = axes[2 * j + k]
            for strategy, display, color, style in strategies:
                v = r[(r.Perfil == profile) & (r.Estratégia == strategy)]
                ax.plot(pd.to_datetime(v.Dia), v[metric], color=color, ls='--' if strategy == 'Original' and profile == 'Previsão' else style, lw=1.3, marker='o', ms=2.3, label=display)
            ax.set_title(label + ' — ' + ('cost' if k == 0 else 'peak'), fontsize=10, pad=8)
            ax.set_ylabel(ylabel)
            ax.grid(alpha=0.18)
    for ax in axes:
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=5))
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%d %b'))
    axes[-1].set_xlim(pd.Timestamp('2025-09-07'), pd.Timestamp('2025-10-06'))
    for ext in ['pdf', 'png']:
        fig.savefig(output_dir / f'cost_peak_thirty_days.{ext}', dpi=200, bbox_inches='tight')
    plt.close(fig)
