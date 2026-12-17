from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
RC = {'font.size': 9, 'axes.spines.top': False, 'axes.spines.right': False}
INPUTS = ['validation_test_profiles.csv']

def render(data_dir: Path, output_dir: Path):
    p = pd.read_csv(data_dir / 'validation_test_profiles.csv')
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.8), sharex=True, sharey=True, layout='constrained')
    for ax, split, label in zip(axes, ['Validação', 'Teste'], ['(a) Validation (14 days)', '(b) Test (30 days)']):
        d = p[p.Conjunto == split]
        ax.scatter(d['Real (kW)'], d['LSTM diário (kW)'], s=4, alpha=0.25, rasterized=True, color='#3A86FF')
        ax.plot([0, 160], [0, 160], color='black', ls='--', lw=0.8)
        ax.set(xlim=(0, 160), ylim=(0, 160), xlabel='BAU power (kW)', title=label)
        ax.set_aspect('equal', adjustable='box')
        ax.grid(alpha=0.15)
        ax.set_xticks([0, 40, 80, 120, 160])
        ax.set_yticks([0, 40, 80, 120, 160])
    axes[0].set_ylabel('Predicted demand (kW)')
    for ext in ['pdf', 'png']:
        fig.savefig(output_dir / f'forecast_scatter.{ext}', dpi=200, bbox_inches='tight')
    plt.close(fig)
