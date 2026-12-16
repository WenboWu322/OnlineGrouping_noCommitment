#!/usr/bin/env python3
"""Accuracy indicators for the estimation layer, on the chapter's operating point.

The chapter argues that the risk in this procedure is calibration rather than model
order, and it states that argument from one traced run.  This module turns the same
argument into a table a referee can read: how close the filtered pressure is to the
truth compared with the raw report, whether the filter bends the data, whether the
uncertainty it states matches the error it makes, and how far the date it announces
sits from the date the alarm is actually reached.  Every figure is averaged over
runs of the four instances the computational study uses.

    PYTHONHASHSEED=0 python3 -m online_grouping.filter_metrics            # shocks off
    PYTHONHASHSEED=0 python3 -m online_grouping.filter_metrics --shock-rate 0.001

Two kinds of quantity are reported.  Accuracy and attenuation need the truth, so
they exist only because the instances are simulated.  The spread of the standardised
residuals needs only the filter's own variance, so the same columns can be computed
from field records.
"""
from __future__ import annotations

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from .config import Config
from .controller import World
from .experiment import VARIANTS
from .method_study import POLICY, VARIANT_ORDER, policy_config
from .policies import strategies
from .plot_artifacts import Recording


def _rmse(x):
    x = np.asarray(x, dtype=float)
    return float(np.sqrt(np.mean(x ** 2))) if x.size else float('nan')


def _one_run(variant: str, seed: int, shock_rate: float) -> dict:
    pol = policy_config()
    if shock_rate:
        pol = replace(pol, shock_rate=shock_rate)
    cfg = Config(scenario=VARIANTS[variant], policy=pol, seed=seed)
    strategy = next(s for s in strategies() if s.name == POLICY)
    runner = Recording(cfg, World(cfg), strategy)
    res = runner.run()

    # one record per compartment-day, with the estimate the filter held that morning
    est = {(r['asset'], r['day']): r for r in runner.filter_rows}
    cycle_start = {}
    for r in runner.filter_rows:
        key = (r['asset'], r['cycle'])
        if key not in cycle_start or r['day'] < cycle_start[key]:
            cycle_start[key] = r['day']
    # the simulation flags a compartment as shocked from the day the rate steps
    # until it is refilled, so the step day of a cycle is its first flagged day
    shock_age = {}
    for t in res.truth_log:
        if not t.get('shocks'):
            continue
        key = (t['pmec'], t['cycle'])
        if key not in shock_age or t['day'] < shock_age[key]:
            shock_age[key] = t['day']
    rows, resid_by_asset = [], {}
    for t in res.truth_log:
        if t['cycle'] <= 0:
            continue                      # the initial cycle starts from an assumed state
        e = est.get((t['pmec'], t['day']))
        if e is None or t['observation'] is None:
            continue
        p_hat = e['p_hat']
        sd = float(np.sqrt(max(e['P_pp'], 1e-16)))
        age = t['day'] - cycle_start.get((t['pmec'], t['cycle']), t['day'])
        resid_by_asset.setdefault(t['pmec'], []).append(t['observation'] - p_hat)
        rows.append(dict(age=age,
                         resid=t['observation'] - p_hat,
                         z=(t['observation'] - p_hat) / sd,
                         e_obs=t['observation'] - t['pressure'],
                         e_est=p_hat - t['pressure'],
                         e_alpha=e['alpha_hat'] - t['alpha'],
                         since_shock=(t['day'] - shock_age[(t['pmec'], t['cycle'])]
                                      if (t['pmec'], t['cycle']) in shock_age else -1)))
    R = {k: np.array([r[k] for r in rows], dtype=float) for k in
         ('age', 'resid', 'z', 'e_obs', 'e_est', 'e_alpha')}
    out = dict(variant=variant, instance=variant[0], seed=seed,
               n_records=len(rows),
               rmse_obs=_rmse(R['e_obs']), rmse_est=_rmse(R['e_est']),
               mae_obs=float(np.mean(np.abs(R['e_obs']))),
               mae_est=float(np.mean(np.abs(R['e_est']))),
               bias_est=float(np.mean(R['e_est'])),
               atten=_rmse(R['e_obs']) / _rmse(R['e_est']),
               z_sd=float(np.std(R['z'])),
               z_out=float(np.mean(np.abs(R['z']) > 1.96)),
               alpha_mae=float(np.mean(np.abs(R['e_alpha']))))
    lag = [float(np.corrcoef(v[:-1], v[1:])[0, 1]) for v in resid_by_asset.values()
           if len(v) > 3]
    out['lag1'] = float(np.mean(lag)) if lag else float('nan')
    for lo, hi, tag in ((0, 3, 'age0_3'), (4, 9, 'age4_9'), (10, 10_000, 'age10p')):
        m = (R['age'] >= lo) & (R['age'] <= hi)
        out[f'z_sd_{tag}'] = float(np.std(R['z'][m])) if m.any() else float('nan')
        out[f'z_out_{tag}'] = (float(np.mean(np.abs(R['z'][m]) > 1.96))
                               if m.any() else float('nan'))
        out[f'alpha_mae_{tag}'] = (float(np.mean(np.abs(R['e_alpha'][m])))
                                   if m.any() else float('nan'))
    # after a leak-rate step the model is wrong for a few days; the filter says so
    ss = np.array([r['since_shock'] for r in rows], dtype=float)
    out['n_shocked_cycles'] = float(len({k for k in shock_age if k[1] > 0}))
    if shock_rate and (ss >= 0).any():
        m = (ss >= 0) & (ss <= 4)
        out['z_sd_post_shock'] = float(np.std(R['z'][m])) if m.any() else float('nan')
        # the same stretch of a cycle, with and without a rate step: the age effect
        # is large, so the step is only visible against records of the same age
        mid = (R['age'] >= 4) & (R['age'] <= 20)
        hit = mid & (ss >= 0) & (ss <= 4)
        quiet = mid & (ss < 0)
        out['z_sd_mid_shock'] = float(np.std(R['z'][hit])) if hit.any() else float('nan')
        out['z_sd_mid_quiet'] = float(np.std(R['z'][quiet])) if quiet.any() else float('nan')
        out['rmse_est_mid_shock'] = _rmse(R['e_est'][hit]) if hit.any() else float('nan')
        out['rmse_est_mid_quiet'] = _rmse(R['e_est'][quiet]) if quiet.any() else float('nan')
        out['alpha_mae_mid_shock'] = (float(np.mean(np.abs(R['e_alpha'][hit])))
                                      if hit.any() else float('nan'))
        out['alpha_mae_mid_quiet'] = (float(np.mean(np.abs(R['e_alpha'][quiet])))
                                      if quiet.any() else float('nan'))
        out['n_post_shock'] = float(m.sum())
        out['n_mid_shock'] = float(hit.sum())
        out['n_mid_quiet'] = float(quiet.sum())
        out['z_out_post_shock'] = (float(np.mean(np.abs(R['z'][m]) > 1.96))
                                   if m.any() else float('nan'))
        out['alpha_mae_post_shock'] = (float(np.mean(np.abs(R['e_alpha'][m])))
                                       if m.any() else float('nan'))
    # the date the plan held against the date the alarm was really reached
    err = [e['reference_real'] - e['reference_hat'] for e in res.execution_log
           if e.get('reference_hat') is not None and e.get('reference_real') is not None]
    if err:
        err = np.array(err, dtype=float)
        out['ref_mae'] = float(np.mean(np.abs(err)))
        out['ref_bias'] = float(np.mean(err))
        out['ref_late'] = float(np.mean(err < 0))       # crossed before the plan's date
        out['ref_max'] = float(np.max(np.abs(err)))
    return out


def run(variants, seeds, shock_rate, jobs) -> list[dict]:
    jobs_list = [(v, s, shock_rate) for v in variants for s in seeds]
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            futures = [pool.submit(_one_run, *j) for j in jobs_list]
            return [f.result() for f in futures]
    return [_one_run(*a) for a in jobs_list]


def _agg(rows, keys):
    out = {}
    for k in keys:
        v = np.array([r[k] for r in rows if k in r], dtype=float)
        v = v[~np.isnan(v)]
        if v.size:
            out[k] = (float(np.mean(v)), float(np.percentile(v, 10)),
                      float(np.percentile(v, 90)))
    return out


KEYS = ['rmse_obs', 'rmse_est', 'atten', 'bias_est', 'lag1', 'z_sd', 'z_out',
        'z_sd_age0_3', 'z_sd_age4_9', 'z_sd_age10p', 'z_out_age10p',
        'alpha_mae', 'alpha_mae_age0_3', 'alpha_mae_age10p',
        'ref_mae', 'ref_bias', 'ref_late', 'ref_max']
SHOCK_KEYS = ['z_sd_post_shock', 'z_out_post_shock', 'alpha_mae_post_shock',
              'z_sd_mid_shock', 'z_sd_mid_quiet', 'rmse_est_mid_shock',
              'rmse_est_mid_quiet', 'alpha_mae_mid_shock', 'alpha_mae_mid_quiet']


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', type=int, default=30)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--shock-rate', type=float, default=0.0)
    ap.add_argument('--out', default='results_filter_metrics')
    a = ap.parse_args()
    seeds = list(range(a.seeds))
    rows = run(list(VARIANT_ORDER), seeds, a.shock_rate, a.jobs)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    fields = sorted({k for r in rows for k in r})
    with (out / 'per_run.csv').open('w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    keys = KEYS + (SHOCK_KEYS if a.shock_rate else [])
    summary = {inst: _agg([r for r in rows if r['instance'] == inst], keys)
               for inst in 'ABCD'}
    summary['ALL'] = _agg(rows, keys)
    with (out / 'summary.csv').open('w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['instance', 'measure', 'mean', 'p10', 'p90'])
        for inst, agg in summary.items():
            for k, (m, lo, hi) in agg.items():
                w.writerow([inst, k, round(m, 5), round(lo, 5), round(hi, 5)])

    print(f'{len(rows)} runs, shock_rate={a.shock_rate:g}')
    print(f"{'measure':22s}{'A':>18s}{'B':>18s}{'C':>18s}{'D':>18s}{'all':>18s}")
    for k in keys:
        cells = []
        for inst in ('A', 'B', 'C', 'D', 'ALL'):
            v = summary[inst].get(k)
            cells.append(f'{v[0]:7.4f}[{v[1]:5.2f},{v[2]:5.2f}]' if v else ' ' * 17)
        print(f'{k:22s}' + ''.join(cells))
    print(f'\nwritten: {out}/per_run.csv, {out}/summary.csv')


if __name__ == '__main__':
    main()
