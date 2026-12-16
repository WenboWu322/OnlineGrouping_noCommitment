#!/usr/bin/env python3
"""What the estimation layer is up against: smoothing the readings instead.

A referee asks why a filter rather than a moving average.  On this signal the answer is
that the signal is sloping, so averaging a trailing window trades noise for a lag bias of
about slope times the window length, which on the dense instances is tens of milli-bar.
The centred average is included as the offline reference: it reads the next day's report,
which the procedure cannot do.

    PYTHONHASHSEED=0 python3 -m online_grouping.smoothing_baselines
"""
from __future__ import annotations

import argparse

import numpy as np

from .config import Config
from .controller import OnlineRunner, World
from .experiment import VARIANTS
from .method_study import POLICY, VARIANT_ORDER, policy_config
from .policies import strategies
from .plot_artifacts import Recording

KINDS = ('obs', 'filter', 'ma3', 'ma5', 'ma3_centred', 'fit5', 'fit7')


def _rmse(x, truth):
    x = np.asarray(x, dtype=float)
    return float(np.sqrt(np.mean((x - truth) ** 2)))


def one(variant: str, seed: int) -> dict:
    cfg = Config(scenario=VARIANTS[variant], policy=policy_config(), seed=seed)
    runner = Recording(cfg, World(cfg), next(s for s in strategies() if s.name == POLICY))
    res = runner.run()
    est = {(r['asset'], r['day']): r['p_hat'] for r in runner.filter_rows}
    series: dict[str, list] = {}
    for t in res.truth_log:
        if t['cycle'] > 0:
            series.setdefault(t['pmec'], []).append((t['day'], t['observation'], t['pressure']))
    acc = {k: [] for k in KINDS}
    truth = []
    for pmec, rows in series.items():
        rows.sort()
        for i, (day, y, p) in enumerate(rows):
            if y is None or (pmec, day) not in est:
                continue
            acc['obs'].append(y)
            acc['filter'].append(est[(pmec, day)])
            for w, key in ((3, 'ma3'), (5, 'ma5')):
                win = [v for _, v, _ in rows[max(0, i - w + 1):i + 1] if v is not None]
                acc[key].append(float(np.mean(win)))
            ce = [v for _, v, _ in rows[max(0, i - 1):i + 2] if v is not None]
            acc['ma3_centred'].append(float(np.mean(ce)))
            for w, key in ((5, 'fit5'), (7, 'fit7')):
                win = [v for _, v, _ in rows[max(0, i - w + 1):i + 1] if v is not None]
                x = np.arange(len(win)) - (len(win) - 1)      # today sits at x = 0
                y_w = np.asarray(win, dtype=float)
                acc[key].append(float(np.polyfit(x, y_w, 1)[1])
                                if len(win) >= 3 else float(y_w.mean()))
            truth.append(p)
    truth = np.asarray(truth, dtype=float)
    return {k: _rmse(v, truth) * 1000 for k, v in acc.items()} | {'n': len(truth)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', type=int, default=3)
    a = ap.parse_args()
    print('pressure RMSE against the truth, in milli-bar '
          '(centred average and the fits at large windows use or approximate future reports)')
    head = f"{'instance':9s}" + ''.join(f'{k:>15s}' for k in KINDS)
    print(head)
    for variant in VARIANT_ORDER:
        runs = [one(variant, s) for s in range(a.seeds)]
        mean = {k: float(np.mean([r[k] for r in runs])) for k in KINDS}
        print(f'{variant[0]:9s}' + ''.join(f'{mean[k]:15.2f}' for k in KINDS))
    print(f'\n{a.seeds} seeds per instance, cycles after the first one.')


if __name__ == '__main__':
    main()
