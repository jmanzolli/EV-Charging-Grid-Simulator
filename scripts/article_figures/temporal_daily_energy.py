from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
RC = {'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False}
INPUTS = ['temporal_daily_energy.csv']

def render(data_dir: Path, output_dir: Path):
    daily = pd.read_csv(data_dir / 'temporal_daily_energy.csv', parse_dates=['Day'])
    BLUE = '#3A86FF'
    ORANGE = '#f4a261'
    backgrounds = ['#EDF4FF', '#FFF5DF', '#EFF7EE']
    fig, axes = plt.subplots(3, 1, figsize=(8, 7.3), layout='constrained')
    for ax, name, bg in zip(axes, ['Training', 'Validation', 'Test'], backgrounds):
        d = daily[daily.Split == name]
        ax.set_facecolor(bg)
        ax.plot(d.Day, d['BAU energy (kWh)'], color=BLUE, lw=1, label='BAU reference')
        ax.plot(d.Day, d['Forecast energy (kWh)'], color=ORANGE, lw=1.2, label='LSTM daily forecast')
        note = 'in-sample fitted model' if name == 'Training' else 'model selection' if name == 'Validation' else 'held out from fitting and validation'
        ax.set_title(f'{name}: {len(d)} days · {note}', fontsize=10)
        ax.set_ylabel('Energy (kWh/day)')
        ax.set_ylim(bottom=0)
        ax.grid(alpha=0.2)
        ax.set_xlim(d.Day.iloc[0], d.Day.iloc[-1])
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=6))
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(ax.xaxis.get_major_locator()))
    axes[0].legend(loc='upper right', fontsize=8, ncol=2)
    for ext in ['pdf', 'png']:
        fig.savefig(output_dir / f'temporal_daily_energy.{ext}', dpi=180, bbox_inches='tight')
    plt.close(fig)
