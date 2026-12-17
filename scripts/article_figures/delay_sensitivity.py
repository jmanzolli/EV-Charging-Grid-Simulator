from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
RC = {}
INPUTS = ['delay_sensitivity_summary.csv']

def render(data_dir: Path, output_dir: Path):
    s = pd.read_csv(data_dir / 'delay_sensitivity_summary.csv')
    fig, axes = plt.subplots(2, 1, figsize=(8, 6.3), sharex=True)
    fig.subplots_adjust(left=0.12, right=0.98, bottom=0.1, top=0.84, hspace=0.22)
    for profile, color, marker in [('BAU', '#3A86FF', 'o'), ('LSTM', '#6a4c93', 's')]:
        for obj, ls, label in [('Min. custo', '-', 'cost minimization'), ('Min. pico', '--', 'peak minimization')]:
            d = s[(s.Profile == profile) & (s.Objective == obj)].sort_values('Delay_min')
            for ax, col in zip(axes, ['Cost_mean_EUR', 'Peak_daily_mean_kW']):
                ax.plot(d.Delay_min, d[col], color=color, marker=marker, ls=ls, label=profile + ' — ' + label, lw=1.5)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='upper center', bbox_to_anchor=(0.53, 0.99), ncol=2, frameon=False, fontsize=9)
    axes[0].set_ylabel('Mean daily cost (EUR)')
    axes[1].set_ylabel('Mean daily EV peak (kW)')
    axes[1].set_xlabel('Maximum postponement (min)')
    for ax in axes:
        ax.set_xticks([15, 30, 60])
        ax.grid(alpha=0.2)
    for ext in ['png', 'pdf']:
        fig.savefig(output_dir / f'delay_sensitivity.{ext}', dpi=200, bbox_inches='tight')
    plt.close(fig)
