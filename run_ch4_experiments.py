"""Computational study for the thesis chapter "TASK SCHEDULING PROBLEM".

Three experiments, all written under ``results/ch4/``:

``main``
    the grid of the chapter (|I| in 3..9, |T| in {15,30,45}) with three
    initial-pressure draws per cell.  In every cell the MILP is solved twice
    (with and without the leakage cap, the cap at the chapter value
    q_bar = 2.5 |I| |T| / 30), and both operator benchmarks are simulated:
    the condition-based policy and the fixed-calendar preventive policy.
    Cost, leakage, intervention counts, solver status, gap and time are
    recorded row by row.

``scale``
    how far the monolithic scheduling MILP goes (|I| up to 20, |T| up to
    180) under a hard time limit, which is what motivates the decomposition
    of the next two chapters.

``sensitivity``
    what the modelling choices do: the tightness of the leakage allowance,
    the relative price of a repair, the crew availability, and the width of
    the historical window with the number of refillings it allows.

Solve results are appended to the CSV as they land, so an interrupted run
loses nothing already computed.  Run with --quick for a small smoke test.
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from online_grouping.ch4 import (Instance, Plan, SchedParams, make_instance,
                                 q_bar, simulate_condition_based,
                                 simulate_periodic, solve_min_leakage,
                                 solve_scheduling)

OUT = Path('results/ch4')
BASE = SchedParams()

MAIN_I = [3, 4, 5, 6, 7, 8, 9]
MAIN_T = [15, 30, 45]
SCALE = [(9, 30), (9, 90), (9, 180), (12, 30), (12, 90), (12, 180),
         (15, 30), (15, 90), (15, 180), (20, 30), (20, 90), (20, 180)]


def cell_seeds(I: int) -> list[int]:
    return [1, 2, 3] if I <= 6 else [1, 2]


def row(tag: str, inst: Instance, params: SchedParams, plan: Plan) -> dict:
    return {
        'experiment': tag,
        'seed': inst.seed, 'I': inst.I, 'T': inst.T,
        'policy': '', 'cap_kg': plan.cap_kg if plan.cap_kg is not None else '',
        'q_multiplier': params.q_multiplier if params.q_multiplier is not None else 'none',
        'c_re': params.c_re, 'c_gr': params.c_gr,
        'rho_bar_gr': params.rho_bar_gr, 'rho_bar_re': params.rho_bar_re,
        'H': params.H, 'r_hist_bar': params.r_hist_bar,
        'omega': params.omega,
        'status': plan.status, 'gap': plan.gap if plan.gap is not None else '',
        'seconds': round(plan.seconds, 3),
        'cost': plan.cost if plan.cost is not None else '',
        'leakage_kg': round(plan.leakage_kg, 4) if plan.leakage_kg is not None else '',
        'n_gr': plan.n_gr, 'n_re': plan.n_re, 'alarms': plan.alarms,
        'variant': '',
    }


def run_cell(job) -> list[dict]:
    tag, I, T, seed, tl, params_over = job
    inst = make_instance(seed, I, T)
    out = []
    P = replace(BASE, **params_over)
    if tag == 'leakfloor':
        # the least mass this instance can leak, allowance aside: answers
        # whether the allowance can be met at all
        pl = solve_min_leakage(inst, P, time_limit=tl)
        r = row(tag, inst, P, pl)
        r['policy'] = 'min_leakage'
        out.append(r)
        return out
    if tag in ('main', 'sensitivity'):
        milp = solve_scheduling(inst, P, time_limit=tl)
        r = row(tag, inst, P, milp); r['policy'] = 'milp'; r['variant'] = 'capped'
        out.append(r)
        if tag == 'main':
            Pn = replace(P, q_multiplier=None)
            free = solve_scheduling(inst, Pn, time_limit=tl)
            r2 = row(tag, inst, Pn, free); r2['policy'] = 'milp'
            r2['variant'] = 'no_cap'
            out.append(r2)
        cbm = simulate_condition_based(inst, P)
        r3 = row(tag, inst, P, cbm); r3['policy'] = 'condition_based'
        out.append(r3)
        per = simulate_periodic(inst, P)
        r4 = row(tag, inst, P, per); r4['policy'] = 'preventive'
        out.append(r4)
    else:                                    # scale: milp only, hard limit
        milp = solve_scheduling(inst, P, time_limit=tl,
                                tie_break_leakage=False)
        r = row(tag, inst, P, milp); r['policy'] = 'milp'; r['variant'] = 'capped'
        out.append(r)
    return out


def jobs_main(quick: bool):
    tl = 60 if quick else 240
    Is = MAIN_I[:3] if quick else MAIN_I
    Ts = MAIN_T[:1] if quick else MAIN_T
    seeds = [1] if quick else None
    for I in Is:
        for T in Ts:
            for s in (seeds or cell_seeds(I)):
                yield ('main', I, T, s, tl, {})


def jobs_scale(quick: bool):
    tl = 60 if quick else 300
    cells = SCALE[:2] if quick else SCALE
    for I, T in cells:
        yield ('scale', I, T, 1, tl, {})


def jobs_leakfloor(quick: bool):
    """One draw per cell: the least achievable leakage is a property of the
    instance, and the cells differ mainly through fleet and horizon."""
    tl = 60 if quick else 100
    Is = MAIN_I[:3] if quick else MAIN_I
    Ts = MAIN_T[:1] if quick else MAIN_T
    for I in Is:
        for T in Ts:
            yield ('leakfloor', I, T, 1, tl, {})


def jobs_sensitivity(quick: bool):
    tl = 60 if quick else 240
    seeds = [1] if quick else [1, 2]
    variants = [('q_mult', {'q_multiplier': v})
                for v in (0.5, 1.0, 2.0, 4.0, None)]
    variants += [('c_re', {'c_re': v}) for v in (30.0, 100.0, 300.0)]
    variants += [('crew', {'rho_bar_gr': v, 'rho_bar_re': 1.5 * v})
                 for v in (6.0, 9.0)]
    # daily crew budget one person short of a repair crew: no repair can start
    variants += [('crew_re_short', {'rho_bar_re': 4.5})]
    variants += [('window', {'H': H, 'r_hist_bar': r})
                 for (H, r) in ((15, 1), (15, 2), (15, 3), (30, 2), (30, 3))]
    variants += [('omega', {'omega': v}) for v in (0.5, 3.6)]
    for name, over in variants:
        if quick and name not in ('q_mult',):
            continue
        for s in seeds:
            yield ('sensitivity', 6, 45, s, tl, over)


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # union of the keys seen so far, so a file written by an earlier version of
    # this script can be extended with new columns
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with path.open('w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=fields, restval='')
        w.writeheader()
        w.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open() as fh:
        return list(csv.DictReader(fh))


def main() -> None:
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--experiments', default='main,scale,leakfloor,sensitivity')
    ap.add_argument('--out', default=str(OUT),
                    help='results directory; a fresh directory recomputes every cell')
    args = ap.parse_args()

    OUT = Path(args.out)
    wanted = args.experiments.split(',')
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for tag in wanted:
            gen = {'main': jobs_main, 'scale': jobs_scale,
                   'leakfloor': jobs_leakfloor,
                   'sensitivity': jobs_sensitivity}[tag]
            path = OUT / f'{tag}.csv'
            done = read_csv(path)

            def txt(v) -> str:
                return 'none' if v is None else str(v)

            def key(r) -> tuple:
                return (r['experiment'], int(r['I']), int(r['T']),
                        int(r['seed']), r['policy'], r['variant'],
                        r['q_multiplier'], r['c_re'], r['rho_bar_gr'],
                        r['rho_bar_re'], r['H'], r['r_hist_bar'],
                        # files written before the omega variant existed hold
                        # the parameter table value
                        r.get('omega') or txt(BASE.omega))

            have = {key(r) for r in done}
            jobs = [j for j in gen(args.quick)
                    if (tag, j[1], j[2], j[3], 'milp', 'capped',
                        txt(j[5].get('q_multiplier', BASE.q_multiplier)),
                        txt(j[5].get('c_re', BASE.c_re)),
                        txt(j[5].get('rho_bar_gr', BASE.rho_bar_gr)),
                        txt(j[5].get('rho_bar_re', BASE.rho_bar_re)),
                        txt(j[5].get('H', BASE.H)),
                        txt(j[5].get('r_hist_bar', BASE.r_hist_bar)),
                        txt(j[5].get('omega', BASE.omega))) not in have]
            print(f'[{tag}] {len(jobs)} cells to run', flush=True)
            rows = list(done)
            for i, res in enumerate(pool.map(run_cell, jobs), start=1):
                rows.extend(res)
                write_csv(path, rows)
                first = res[0]
                print(f'[{tag}] {i}/{len(jobs)} I={first["I"]} T={first["T"]} '
                      f'seed={first["seed"]} cost={first["cost"]} '
                      f'leak={first["leakage_kg"]} st={first["status"]} '
                      f'({first["seconds"]}s)', flush=True)
            write_csv(path, rows)
    print(f'total {time.perf_counter() - t0:.0f}s', flush=True)

    summary = {}
    for tag in wanted:
        path = OUT / f'{tag}.csv'
        rows = read_csv(path)
        by: dict[tuple, dict] = {}
        for r in rows:
            if r['experiment'] != tag:
                continue
            key = (int(r['I']), int(r['T']), r['policy'], r['variant'])
            acc = by.setdefault(key, {'cost': [], 'leakage_kg': [],
                                      'n_gr': [], 'n_re': [], 'alarms': [],
                                      'seconds': [], 'status': set(),
                                      'gap': [], 'n': 0})
            for f in ('cost', 'leakage_kg', 'n_gr', 'n_re', 'alarms',
                      'seconds', 'gap'):
                v = r[f]
                if v not in ('', None):
                    acc[f].append(float(v))
            acc['status'].add(r['status'])
            acc['n'] += 1

        def med(xs):
            return round(float(np.median(xs)), 3) if xs else None

        def mad(xs):
            if len(xs) < 2:
                return None
            return f'{int(np.ceil(np.max(xs)))}-{int(np.floor(np.min(xs)))}'

        summary[tag] = {
            f'{I}|{T}|{pol}|{var}': {
                'n': acc['n'],
                'cost_median': med(acc['cost']),
                'leakage_kg_median': med(acc['leakage_kg']),
                'n_gr_median': med(acc['n_gr']),
                'n_re_median': med(acc['n_re']),
                'alarms_median': med(acc['alarms']),
                'seconds_median': med(acc['seconds']),
                'gap_max': (round(max(acc['gap']), 4) if acc['gap'] else None),
                'status': sorted(acc['status']),
            } for (I, T, pol, var), acc in sorted(by.items())
        }
    (OUT / 'summary.json').write_text(json.dumps(summary, indent=1))
    print('summary written', flush=True)


if __name__ == '__main__':
    main()
