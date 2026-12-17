from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
RC = {'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False}
INPUTS = ['reference_day_profiles.csv']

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
    f = pd.read_csv(data_dir / 'reference_day_profiles.csv', parse_dates=['Data'])
    index = pd.DatetimeIndex(f.Data)
    end = pd.Timestamp('2025-10-07')
    draw = index.append(pd.DatetimeIndex([end]))
    price = f['Tarifa (€/kWh)'].to_numpy()
    fig, axes = plt.subplots(4, 1, figsize=(7.5, 9), sharex=True)
    fig.subplots_adjust(left=0.11, right=0.86, bottom=0.07, top=0.91, hspace=0.4)
    fig.legend(handles=handles + [Line2D([0], [0], color=PRICE, ls='--', lw=1.2, label='Reference energy price')], loc='upper center', bbox_to_anchor=(0.5, 0.995), ncol=3, frameon=False, fontsize=8)
    for ax, (profile, label, strategy, color) in zip(axes, [('BAU', '(a) BAU — cost minimization', 'Min. custo', TEAL), ('Previsão', '(b) Forecast demand — cost minimization', 'Min. custo', TEAL), ('BAU', '(c) BAU — peak minimization', 'Min. pico', PURPLE), ('Previsão', '(d) Forecast demand — peak minimization', 'Min. pico', PURPLE)]):
        for st, c in [('Original', BLUE), (strategy, color)]:
            y = f[profile + ' — ' + st].to_numpy()
            ax.step(draw, np.r_[y, y[-1]], where='post', color=c, ls='--' if st == 'Original' and profile == 'Previsão' else '-', lw=1.3)
        ax.set_title(label, fontsize=10, pad=8)
        ax.set_ylabel('EV power (kW)')
        ax.set_ylim(bottom=0)
        ax.grid(alpha=0.18)
        right = ax.twinx()
        right.step(draw, np.r_[price, price[-1]], where='post', color=PRICE, ls='--', lw=1.2, alpha=0.85)
        right.set_ylabel('Price (EUR/kWh)', color=PRICE)
        right.tick_params(axis='y', labelcolor=PRICE, labelsize=8)
        right.set_ylim(0.06, 0.12)
        right.set_yticks([0.06, 0.08, 0.1, 0.12])
    for ax in axes:
        ax.set_xlim(index[0], end)
        ax.xaxis.set_major_locator(mdates.HourLocator(byhour=range(0, 25, 4)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M'))
    axes[-1].set_xlabel('Time on 6 October 2025')
    for ext in ['pdf', 'png']:
        fig.savefig(output_dir / f'cost_peak_oct06.{ext}', dpi=200, bbox_inches='tight')
    plt.close(fig)
