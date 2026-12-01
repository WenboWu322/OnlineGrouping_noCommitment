#!/usr/bin/env python3
"""Run the Chapter 5 comparative study and the four sensitivity sweeps.

Writes one row per (experiment, setting, seed, strategy) into
``results/ch5_study/<experiment>.csv`` and can be interrupted: rerunning the
same command skips the rows already present.

    python3 run_ch5_study.py                     # everything
    python3 run_ch5_study.py --experiments scenario size
    python3 run_ch5_study.py --seeds 10          # smoke test

The settings are those stated in Section 5.5 of the thesis; see
``online_grouping/ch5_study.py`` for the implementation. Nothing here is
copied into the thesis: these figures are a parallel reproduction of the
study by this code base, kept in this repository until the thesis text is
rewritten around them.
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from online_grouping.ch5_study import (GRIDS, SCENARIOS, SENS_RATE,
                                StudyCase, run_case)

SEEDS = list(range(40, 70))        # the notebook study also starts at seed 40
STRATEGIES = ('M1', 'M2', 'M3')
OUT = Path('results/ch5_study')


def cases(experiment: str) -> list[tuple[dict, str]]:
    """(case kwargs, label) for every setting of one experiment."""
    if experiment == 'scenario':
        out = []
        for cid, (label, I, (lo, hi), per, clus) in SCENARIOS.items():
            out.append((dict(experiment='scenario', config=cid, label=label,
                             n_pmec=I, T=100, rate_low=lo, rate_high=hi,
                             periodic=per, clustered=clus), label))
        return out
    base = dict(T=180, n_pmec=100, rate_low=SENS_RATE[0], rate_high=SENS_RATE[1],
                periodic=True, clustered=False)
    if experiment == 'size':
        return [(dict(experiment='size', config=i, label=f'|I|={i}',
                      **{**base, 'n_pmec': i}), str(i))
                for i in GRIDS['size']['n_pmec']]
    if experiment == 'horizon':
        return [(dict(experiment='horizon', config=t, label=f'T={t}',
                      **{**base, 'T': t}), str(t))
                for t in GRIDS['horizon']['T']]
    if experiment == 'penalty':
        return [(dict(experiment='penalty', config=e, label=f'eta-={e}',
                      **base, eta_minus=float(e), eta_plus=2.0 * e), str(e))
                for e in GRIDS['penalty']['eta_minus']]
    if experiment == 'ratio':
        return [(dict(experiment='ratio', config=int(r * 10),
                      label=f'eta+/eta-={r}',
                      **base, eta_minus=10.0, eta_plus=10.0 * r), str(r))
                for r in GRIDS['ratio']['ratio']]
    if experiment == 'capacity':
        return [(dict(experiment='capacity', config=k, label=f'K={k}',
                      **base, K_clus=k), str(k))
                for k in GRIDS['capacity']['K_clus']]
    raise KeyError(experiment)


def _work(args):
    kw, label, seed = args
    case = StudyCase(seed=seed, **kw)
    return run_case(case, STRATEGIES)


def key(row: dict) -> tuple:
    return (int(row['config']), int(row['seed']), row['strategy'])


def run(experiment: str, seeds: list[int], workers: int) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f'{experiment}.csv'
    done: set[tuple] = set()
    if path.exists():
        with path.open() as fh:
            done = {key(r) for r in csv.DictReader(fh)}
    todo = [(kw, lab, s) for (kw, lab) in cases(experiment) for s in seeds
            if not all((int(kw['config']), s, st) in done for st in STRATEGIES)]
    print(f'[{experiment}] {len(todo)} settings x seeds to run')
    if not todo:
        return
    fields = None
    t0 = time.perf_counter()
    n_done = 0
    with path.open('a', newline='') as fh:
        wr = None
        if path.stat().st_size == 0 or not done:
            pass
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for rows in ex.map(_work, todo):
                if wr is None:
                    wr = csv.DictWriter(fh, fieldnames=list(rows[0]))
                    if not done:
                        wr.writeheader()
                for r in rows:
                    r.pop('windows', None)
                    wr.writerow(r)
                fh.flush()
                n_done += 1
                if n_done % 20 == 0 or n_done == len(todo):
                    print(f'[{experiment}] {n_done}/{len(todo)} '
                          f'({time.perf_counter() - t0:.0f} s)', flush=True)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--experiments', nargs='+',
                    default=['scenario', 'size', 'horizon', 'penalty',
                             'ratio', 'capacity'])
    ap.add_argument('--seeds', type=int, default=len(SEEDS),
                    help='number of seeds (default 30, seeds 40..69)')
    ap.add_argument('--workers', type=int, default=6)
    args = ap.parse_args(argv)
    seeds = SEEDS[:args.seeds]
    summary = {}
    for exp in args.experiments:
        run(exp, seeds, args.workers)
        rows = []
        with (OUT / f'{exp}.csv').open() as fh:
            rows = list(csv.DictReader(fh))
        summary[exp] = dict(rows=len(rows),
                            settings=sorted({r['label'] for r in rows}),
                            seeds=sorted({int(r['seed']) for r in rows}))
    (OUT / 'summary.json').write_text(json.dumps(
        dict(seeds=seeds, strategies=STRATEGIES, per_experiment=summary),
        indent=2) + '\n')
    print('summary written')


if __name__ == '__main__':
    main()
