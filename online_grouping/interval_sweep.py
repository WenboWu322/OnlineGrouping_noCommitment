"""Sweep of the maximum-interval condition alone, at the operating point of the
study of Section 6.6.

Only ``L^per`` moves; the small risk margin stays at the value the study uses, and
so does everything else.  The point is to see what the interval is actually
responsible for: the exposure of a run is almost flat across the sensible range of
the parameter, while the number of window problems and the number of plan dates
that get moved are not.  Results go to ``results_interval/sweep.csv``.

    PYTHONHASHSEED=0 python3 -m online_grouping.interval_sweep --jobs 8
"""
from __future__ import annotations

import argparse
import csv
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .config import Config, PolicyConfig
from .controller import OnlineRunner, World
from .experiment import VARIANTS
from .policies import strategies
from .method_study import VARIANT_ORDER

#: the intervals compared, in days
INTERVALS = (3, 5, 7, 10, 14)
SEEDS = range(30)


def run_one(args):
    """One run of the proposed procedure at one interval."""
    variant, seed, interval = args
    cfg = Config(scenario=VARIANTS[variant],
                 policy=PolicyConfig(replan_max_interval=interval,
                                     solver_threads=1),
                 seed=seed)
    res = OnlineRunner(cfg, World(cfg),
                       next(s for s in strategies() if s.name == 'S5_proposed')).run()
    c = res.cost
    solved = sorted(e['day'] for e in res.solver_log)
    # who asked for each solution: the sweep is the evidence for L^per, and the
    # safety condition is the thing that is supposed to take over as it grows
    reasons = Counter()
    for e in res.solver_log:
        r = set(filter(None, str(e.get('reasons', '')).split(';')))
        if {'unsafe', 'periodic'} <= r:
            reasons['both'] += 1
        elif 'unsafe' in r:
            reasons['unsafe'] += 1
        elif 'periodic' in r:
            reasons['interval'] += 1
        else:
            reasons['other'] += 1
    return dict(variant=variant, seed=seed, replan_max_interval=interval,
                solver_calls=c['solver_calls'], total_cost=c['total_cost'],
                solves_unsafe=reasons['unsafe'],
                solves_interval=reasons['interval'],
                solves_both=reasons['both'],
                unsafe_records=len(res.unsafe_log),
                min_plan_slack=res.min_plan_slack,
                below_ref_days=c['below_ref_days'],
                below_min_days=c['below_min_days'],
                plan_changes=c['plan_changes'],
                dispatches=c['dispatches'],
                tasks_per_dispatch=c['tasks_per_dispatch'],
                emergency=c['emergency'], unserviced_alarms=c['unserviced_alarms'],
                max_gap=max((b - a for a, b in zip(solved, solved[1:])), default=0))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument('--out', default='results_interval/sweep.csv')
    ap.add_argument('--seeds', type=int, default=len(SEEDS))
    args = ap.parse_args(argv)

    seeds = range(args.seeds)
    jobs = [(v, s, L) for L in INTERVALS for v in VARIANT_ORDER for s in seeds]
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(run_one, jobs))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', newline='') as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f'wrote {out} ({len(rows)} runs)')

    print('\nvalues the text refers to '
          '(mean over the seeds, averaged over the four instances):')
    for L in INTERVALS:
        sel = [r for r in rows if r['replan_max_interval'] == L]
        m = lambda k: sum(r[k] for r in sel) / len(sel)
        print(f'  L^per={L:>2} d: solves {m("solver_calls"):>5.1f}, '
              f'dates changed {m("plan_changes"):>6.1f}, '
              f'days below alarm {m("below_ref_days"):>5.1f} '
              f'(worst run {max(r["below_ref_days"] for r in sel):>3.0f}), '
              f'below floor {max(r["below_min_days"] for r in sel):.2f}, '
              f'cost {m("total_cost"):>5.0f}, '
              f'tasks per mobilization {m("tasks_per_dispatch"):>4.2f}')


if __name__ == '__main__':
    main()
