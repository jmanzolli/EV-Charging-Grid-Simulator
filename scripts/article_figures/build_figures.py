#!/usr/bin/env python3
"""Render every figure used by the Sustainability manuscript from versioned data."""
from pathlib import Path
import argparse
import hashlib
import importlib
import json
import platform
import re
import sys
import warnings

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
ARTICLE = ROOT / 'Paper Latex/sustainability_mdpi_manuscript'
FIGURES = (
    'methodological_framework', 'training_loss', 'forecast_scatter',
    'temporal_daily_energy', 'temporal_test_power', 'daily_errors',
    'cost_peak_thirty_days', 'delay_sensitivity', 'cost_peak_oct06',
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_data(data):
    """Check dimensions, reported metrics, dates and shared energy inputs."""
    history = pd.read_csv(data / 'training_history.csv')
    protocol = json.loads((data / 'training_protocol.json').read_text())
    assert len(history) == protocol['training_epochs'] == 40
    assert int(history.val_loss.argmin()) + 1 == protocol['best_epoch'] == 30
    pairs = pd.read_csv(data / 'validation_test_profiles.csv')
    for split, expected, rmse in [('Validação', 1344, 24.618824005389822),
                                   ('Teste', 2880, 24.68478669)]:
        d = pairs[pairs.Conjunto == split]
        assert len(d) == expected
        error = d['LSTM diário (kW)'] - d['Real (kW)']
        np.testing.assert_allclose(np.sqrt(np.mean(error**2)), rmse, atol=1e-6)
    daily = pd.read_csv(data / 'temporal_daily_energy.csv', parse_dates=['Day'])
    assert daily.groupby('Split').size().to_dict() == {
        'Training': 954, 'Validation': 14, 'Test': 30}
    assert daily.Day.is_unique and daily.Day.is_monotonic_increasing
    assert str(daily.Day.iloc[0].date()) == '2023-01-13'
    assert str(daily.Day.iloc[-1].date()) == '2025-10-06'
    detail = pd.read_csv(data / 'temporal_test_power.csv', parse_dates=['Time'])
    assert len(detail) == 2880 and detail.Time.is_unique
    assert (detail.Time.diff().dropna() == pd.Timedelta(minutes=15)).all()
    energy = detail.groupby(detail.Time.dt.normalize())[
        ['BAU power (kW)', 'Forecast power (kW)']].sum() * .25
    np.testing.assert_allclose(energy.to_numpy(), daily[daily.Split == 'Test'][
        ['BAU energy (kWh)', 'Forecast energy (kWh)']].to_numpy(), atol=1e-7)
    scheduling = pd.read_csv(data / 'cost_peak_all_scenarios.csv')
    assert len(scheduling) == 180
    assert (scheduling.groupby(['Dia', 'Perfil']).size() == 3).all()
    for _, g in scheduling.groupby(['Dia', 'Perfil']):
        np.testing.assert_allclose(g['Energia (kWh)'], g['Energia (kWh)'].iloc[0], atol=1e-6)
        assert (g['Pico 15 min (kW)'] <= g['Limite original (kW)'] + 1e-6).all()
    sensitivity = pd.read_csv(data / 'delay_sensitivity_summary.csv')
    assert len(sensitivity) == 18
    assert set(sensitivity.Delay_min) == {15, 30, 60}
    for _, g in sensitivity.groupby('Profile'):
        np.testing.assert_allclose(g.Energy_mean_kWh, g.Energy_mean_kWh.iloc[0], atol=1e-6)
    reference = pd.read_csv(data / 'reference_day_profiles.csv')
    assert len(reference) == 96
    for profile in ['BAU', 'Previsão']:
        powers = reference[[profile + ' — ' + s for s in ['Original', 'Min. custo', 'Min. pico']]]
        np.testing.assert_allclose(powers.sum().to_numpy(), powers.sum().iloc[0], atol=1e-6)
    return {'history_epochs': 40, 'best_epoch': 30, 'training_days': 954,
            'validation_quarter_hours': 1344, 'test_quarter_hours': 2880,
            'optimization_profile_strategy_days': 180, 'checks_passed': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--only', nargs='+', choices=FIGURES, help='Render selected figure stems.')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'results/article_figures',
                        help='Default: results/article_figures (ignored by Git).')
    parser.add_argument('--list', action='store_true', help='List all manuscript figures and exit.')
    args = parser.parse_args()
    if args.list:
        print('\n'.join(FIGURES))
        return
    referenced = set(re.findall(r'\{figures/([^{}]+)\.pdf\}', (ARTICLE / 'main.tex').read_text()))
    if referenced != set(FIGURES):
        raise ValueError(f'Manuscript/renderer mismatch: {referenced.symmetric_difference(FIGURES)}')
    audit = validate_data(ARTICLE / 'data')
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    selected = args.only or FIGURES
    manifest = {'python': platform.python_version(), 'matplotlib': matplotlib.__version__,
                'numpy': np.__version__, 'pandas': pd.__version__, 'data_audit': audit,
                'manuscript_sha256': sha256(ARTICLE / 'main.tex'), 'figures': {}}
    for name in selected:
        module = importlib.import_module(name)
        sources = {f: sha256(ARTICLE / 'data' / f) for f in module.INPUTS}
        # Reset style for each figure, independent of order or the user's matplotlibrc.
        try:
            with plt.rc_context():
                plt.rcdefaults()
                plt.rcParams.update(module.RC)
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter('always')
                    module.render(ARTICLE / 'data', out)
        finally:
            plt.close('all')
        formats = ['pdf', 'png', 'svg'] if name == 'methodological_framework' else ['pdf', 'png']
        generated = {}
        for extension in formats:
            path = out / f'{name}.{extension}'
            if not path.is_file() or path.stat().st_size == 0:
                raise RuntimeError(f'Missing/empty figure: {path}')
            generated[path.name] = sha256(path)
        manifest['figures'][name] = {'inputs_sha256': sources,
                                    'script_sha256': sha256(Path(module.__file__)),
                                    'output_sha256': generated,
                                    'warnings': sorted(set(str(w.message) for w in caught))}
        print(f'Generated {name}: {", ".join(formats)}', flush=True)
    (out / 'figure_build_manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n')
    print(f'Complete: {len(selected)} figures. Data checks passed. Output: {out}')


if __name__ == '__main__':
    main()
