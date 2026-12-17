from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
RC = {'font.family': 'DejaVu Sans', 'pdf.fonttype': 42, 'svg.fonttype': 'none'}
INPUTS = ['training_protocol.json']

def render(data_dir: Path, output_dir: Path):
    fig, ax = plt.subplots(figsize=(7.2, 8.7))
    fig.subplots_adjust(left=0.02, right=0.98, top=0.985, bottom=0.02)
    ax.set_xlim(0, 8.6)
    ax.set_ylim(0, 10.4)
    ax.axis('off')
    ink = '#17344B'
    blue = '#0072B2'
    orange = '#BF7900'
    gray = '#627484'
    arrowcolor = '#647A8B'

    def box(x, y, w, h, title, body, face='#EDF5FA', edge=blue, body_size=9.8, title_size=11):
        p = FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.025,rounding_size=0.10', facecolor=face, edgecolor=edge, linewidth=1.1, zorder=3)
        ax.add_patch(p)
        ax.text(x + w / 2, y + h - 0.23, title, ha='center', va='center', fontsize=title_size, fontweight='bold', color=ink, zorder=4)
        if body:
            ax.text(x + w / 2, y + (h - 0.35) / 2, body, ha='center', va='center', fontsize=body_size, color=ink, linespacing=1.4, zorder=4)
        return p

    def arrow(points, color=arrowcolor):
        for a, b in zip(points[:-2], points[1:-1]):
            ax.plot([a[0], b[0]], [a[1], b[1]], color=color, lw=1.3, zorder=1)
        ax.add_patch(FancyArrowPatch(points[-2], points[-1], arrowstyle='-|>', mutation_scale=12, color=color, lw=1.3, zorder=2))
    box(0.6, 9.43, 7.4, 0.74, '1. Charging-session data', 'Coimbra: start/end timestamps and total session energy', body_size=10.4)
    arrow([(4.3, 9.4), (4.3, 9.12)])
    box(0.6, 8.18, 7.4, 0.9, '2. Data preparation', 'Validate records and consolidate duplicate event keys\nAllocate energy by exact overlap to 15-minute bins', body_size=10.2)
    arrow([(4.3, 8.15), (4.3, 7.88)])
    p = FancyBboxPatch((0.35, 6.7), 7.9, 1.14, boxstyle='round,pad=.025,rounding_size=.10', facecolor='#F5F7F9', edgecolor=gray, lw=1.1, zorder=3)
    ax.add_patch(p)
    ax.text(4.3, 7.59, '3. Chronological separation', ha='center', fontsize=11, fontweight='bold', color=ink, zorder=4)
    for i, (title, dates, note) in enumerate([('Training', '13 Jan 2023 - 23 Aug 2025', 'Fit weights and scalers'), ('Validation', '24 Aug - 6 Sep 2025', 'Select the model epoch'), ('Test: 30 days', '7 Sep - 6 Oct 2025', 'Frozen model; daily issues')]):
        x = 0.45 + i * 2.58
        if i:
            ax.plot([x - 0.03, x - 0.03], [6.79, 7.37], color='#C8D1D8', lw=0.8, zorder=4)
        ax.text(x + 1.23, 7.28, title, ha='center', fontsize=10.1, fontweight='bold', color=ink, zorder=4)
        ax.text(x + 1.23, 7.04, dates, ha='center', fontsize=8.6, color=ink, zorder=4)
        ax.text(x + 1.23, 6.83, note, ha='center', fontsize=8.5, color=gray, zorder=4)
    arrow([(2.17, 6.67), (2.17, 6.29)], blue)
    arrow([(6.43, 6.67), (6.43, 6.29)], orange)
    box(0.35, 4.91, 3.65, 1.34, 'BAU aggregate demand', 'BAU reference: S1\nEx-post reference for the test day\nUsed for evaluation and benchmarking', body_size=9.1, face='#ECF6FC', edge=blue)
    box(4.6, 4.91, 3.65, 1.34, 'Day-ahead aggregate forecast', 'LSTM: 96 outputs at 00:00 - S3\nInputs: sessions completed by issue\nFrozen weights; no target-day inputs', body_size=9.1, face='#FFF6E6', edge=orange)
    arrow([(2.17, 4.88), (2.17, 4.58)], blue)
    arrow([(6.43, 4.88), (6.43, 4.58)], orange)
    box(0.35, 3.37, 7.9, 1.16, '4. Shared aggregate scheduling rules', 'Conserve energy from every source block; no anticipation\nPostpone by at most 60 min; no transfer beyond midnight\nEach optimized peak ≤ its corresponding original profile peak\nSame reference-price vector for both inputs and objectives', body_size=9.3, face='#F2F6F4', edge='#42836A')
    arrow([(2.17, 3.34), (2.17, 3.03)], blue)
    arrow([(6.43, 3.34), (6.43, 3.03)], orange)
    box(0.35, 1.84, 3.65, 1.14, '5a. Optimize BAU demand', 'Minimize energy cost: S2\nMinimize peak, then cost: S5\nRetain original BAU (S1)', body_size=9.5, face='#ECF6FC', edge=blue)
    box(4.6, 1.84, 3.65, 1.14, '5b. Optimize forecast demand', 'Minimize energy cost: S4\nMinimize peak, then cost: S6\nRetain original forecast (S3)', body_size=9.5, face='#FFF6E6', edge=orange)
    arrow([(2.17, 1.81), (2.17, 1.46), (3.1, 1.46), (3.1, 1.31)], blue)
    arrow([(6.43, 1.81), (6.43, 1.46), (5.5, 1.46), (5.5, 1.31)], orange)
    box(0.35, 0.15, 7.9, 1.11, '6. Two complementary evaluations', 'Forecast accuracy: S1 vs S3 - MAE, RMSE, bias, energy and peak errors\nScheduling: original vs cost-minimized vs peak-minimized, for each input\nCompare daily cost, conserved energy and peak; report the 30-day trade-off', body_size=9.0, face='#F1F3F8', edge='#626E91')
    for ext in ['pdf', 'svg', 'png']:
        fig.savefig(output_dir / ('methodological_framework.' + ext), dpi=220, bbox_inches='tight', pad_inches=0.05)
    plt.close(fig)
    p = output_dir / 'methodological_framework.svg'
    p.write_text('\n'.join((line.rstrip() for line in p.read_text().splitlines())) + '\n')
