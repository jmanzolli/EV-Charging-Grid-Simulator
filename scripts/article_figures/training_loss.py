from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
RC = {}
INPUTS = ['training_history.csv']

def render(data_dir: Path, output_dir: Path):
    h = pd.read_csv(data_dir / 'training_history.csv')
    fig, ax = plt.subplots(figsize=(11, 3.8), layout='constrained')
    ax.plot(h.epoch_zero_based + 1, h.loss, color='#3A86FF', lw=2, label='Training')
    ax.plot(h.epoch_zero_based + 1, h.val_loss, color='#f4a261', lw=2, label='Validation')
    ax.set(xlabel='Epoch', ylabel='Huber loss', ylim=(0, 0.45), xlim=(1, len(h)))
    ax.set_yticks([0, 0.1, 0.2, 0.3, 0.4])
    ax.legend(loc='upper right', fontsize=11)
    ax.tick_params(labelsize=10)
    ax.xaxis.label.set_size(12)
    ax.yaxis.label.set_size(12)
    for ext in ['pdf', 'png']:
        fig.savefig(output_dir / f'training_loss.{ext}', dpi=200, bbox_inches='tight')
    plt.close(fig)
