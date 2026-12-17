from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
RC = {'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False}
INPUTS = ['temporal_test_power.csv']

def render(data_dir: Path, output_dir: Path):
    detail = pd.read_csv(data_dir / 'temporal_test_power.csv', parse_dates=['Time'])
    BLUE = '#3A86FF'
    ORANGE = '#f4a261'
    backgrounds = ['#EDF4FF', '#FFF5DF', '#EFF7EE']
    fig, axes = plt.subplots(6, 1, figsize=(8, 9), layout='constrained', sharey=True)
    for j, ax in enumerate(axes):
        start = pd.Timestamp('2025-09-07') + pd.Timedelta(days=5 * j)
        end = start + pd.Timedelta(days=5)
        d = detail[(detail.Time >= start) & (detail.Time < end)]
        ax.set_facecolor(backgrounds[2])
        tt = pd.DatetimeIndex(d.Time).append(pd.DatetimeIndex([end]))
        for col, color, label in [('BAU power (kW)', BLUE, 'BAU reference'), ('Forecast power (kW)', ORANGE, 'LSTM daily forecast')]:
            y = d[col].to_numpy()
            ax.step(tt, np.r_[y, y[-1]], where='post', color=color, lw=0.8, label=label)
        ax.set_title(f'Test: {start:%d %b}–{end - pd.Timedelta(days=1):%d %b %Y}', fontsize=10)
        ax.set_ylabel('Power (kW)')
        ax.set_xlim(start, end)
        ax.set_ylim(bottom=0)
        ax.grid(alpha=0.2)
        ax.xaxis.set_major_locator(mdates.DayLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%d %b'))
    axes[0].legend(loc='upper center', bbox_to_anchor=(0.5, 1.65), ncol=2, frameon=False, fontsize=9)
    for ext in ['pdf', 'png']:
        fig.savefig(output_dir / f'temporal_test_power.{ext}', dpi=180, bbox_inches='tight')
    plt.close(fig)
