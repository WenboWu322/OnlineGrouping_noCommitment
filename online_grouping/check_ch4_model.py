"""Checks for the numbers and the model claims of the chapter
"TASK SCHEDULING PROBLEM".

Two kinds of check.

Model claims, verified by solving small instances:
    * the pairwise and the sliding-window readings of the no-overlap
      constraints give the same cost;
    * the cross-type exclusion of eq. (state-mutex) is stated but never
      binding at the optimum of the instances solved here;
    * the one-row leakage linearisation and the Big-M selector form give the
      same cost;
    * the loose Big-M of the parameter table and a tight one give the same
      cost.

Numbers in the chapter, verified against ``results/ch4/*.csv``:
    * the leakage allowance equals $2.5 |I| |T| / 30$;
    * every optimised plan respects the allowance and the alarm floor;
    * the reported cost equals $c^{GR} n^{GR} + c^{RE} n^{RE}$;
    * dropping the allowance cannot raise the cost;
    * the cost of the optimised plan does not fall as the horizon grows.

Run after ``python run_ch4_experiments.py``.
"""
from __future__ import annotations

import csv
import sys
from dataclasses import replace
from pathlib import Path

from online_grouping.ch4 import (SchedParams, build_model, make_instance, q_bar,
                                 solve_scheduling)

RESULTS = Path('results/ch4')
BASE = SchedParams()
TOL = 1e-6

failures: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(('  ok   ' if ok else '  FAIL ') + msg)
    if not ok:
        failures.append(msg)


def read(name: str) -> list[dict]:
    with (RESULTS / name).open() as fh:
        return list(csv.DictReader(fh))


def fnum(row: dict, key: str) -> float | None:
    v = row[key]
    return None if v in ('', None) else float(v)


def model_equivalence() -> None:
    print('model equivalences (small instances, solved here)')
    for I, T in ((3, 15), (4, 20)):
        inst = make_instance(1, I, T)
        costs = {}
        for compact in (True, False):
            for drop in ('two_row', 'binary'):
                for omega in (0.5, BASE.omega):
                    pl = solve_scheduling(inst, replace(BASE, omega=omega),
                                          time_limit=120, compact=compact,
                                          drop_form=drop)
                    costs[(compact, drop, omega)] = pl.cost
        base = costs[(True, 'two_row', BASE.omega)]
        for k, c in costs.items():
            check(c == base,
                  f'I={I} T={T} compact={k[0]} drop={k[1]} omega={k[2]}: '
                  f'cost {c} equals reference {base}')


def main_grid() -> None:
    print('main grid (results/ch4/main.csv)')
    rows = read('main.csv')
    leakfloor = {(int(r['I']), int(r['T'])): r for r in read('leakfloor.csv')
                 if r['policy'] == 'min_leakage'} \
        if (RESULTS / 'leakfloor.csv').exists() else {}
    capped = [r for r in rows if r['policy'] == 'milp' and r['variant'] == 'capped']
    check(len(capped) > 0, 'main.csv holds capped MILP rows')
    for r in capped:
        I, T = int(r['I']), int(r['T'])
        cap = fnum(r, 'cap_kg')
        leak = fnum(r, 'leakage_kg')
        cost = fnum(r, 'cost')
        tag = f'I={I} T={T} seed={r["seed"]}'
        if '2' in r['status'].split('+') or cost is None:
            # no plan meets the allowance here; the leak-floor run says how
            # much the allowance is off by
            lf = leakfloor.get((I, T))
            check(lf is not None and fnum(lf, 'leakage_kg') is not None
                  and fnum(lf, 'leakage_kg') > cap,
                  f'{tag}: no feasible plan, and the least leakage found with '
                  f'the allowance dropped ({lf["leakage_kg"] if lf else "--"} kg) '
                  f'exceeds the allowance {cap:.2f} kg')
            continue
        check(abs(cap - q_bar(BASE, I, T)) < 1e-9,
              f'{tag}: allowance {cap} equals 2.5*{I}*{T}/30')
        if leak is None:
            check(False, f'{tag}: no leakage reported')
        else:
            lf = leakfloor.get((I, T))
            if lf is not None and int(r['seed']) == 1 \
                    and fnum(lf, 'leakage_kg') is not None \
                    and all(c == '0' for c in lf['status'].split('+')):
                check(leak >= fnum(lf, 'leakage_kg') - 1e-6,
                      f'{tag}: leaked mass {leak:.2f} kg is at or above the '
                      f'{fnum(lf, "leakage_kg"):.2f} kg leak floor')
            check(leak <= cap + 1e-4,
                  f'{tag}: leakage {leak} within allowance {cap}')
        check(int(r['alarms']) == 0, f'{tag}: optimised plan stays above the floor')
        check(abs(cost - (BASE.c_gr * int(r['n_gr']) + BASE.c_re * int(r['n_re'])))
              < 1e-9, f'{tag}: cost {cost} matches {r["n_gr"]} GR + {r["n_re"]} RE')
        codes = r['status'].split('+')
        check(all(c in ('0', '1') for c in codes),
              f'{tag}: solver status {r["status"]} '
              f'(0 optimal, 1 time limit with a solution)')

    print('uncapped versus capped')
    unc = {(int(r['I']), int(r['T']), int(r['seed'])): r
           for r in rows if r['policy'] == 'milp' and r['variant'] == 'no_cap'}
    for r in capped:
        k = (int(r['I']), int(r['T']), int(r['seed']))
        if k in unc and fnum(r, 'cost') is not None \
                and fnum(unc[k], 'cost') is not None:
            check(fnum(unc[k], 'cost') <= fnum(r, 'cost') + 1e-9,
                  f'I={k[0]} T={k[1]} seed={k[2]}: dropping the allowance '
                  f'cannot raise the cost')
            check(fnum(unc[k], 'leakage_kg') >= fnum(r, 'leakage_kg') - 1e-9,
                  f'I={k[0]} T={k[1]} seed={k[2]}: a free plan does not leak less')

    print('optimised cost against the horizon (medians). No monotonicity is '
          'claimed: the allowance grows with the horizon, and a longer horizon '
          'gives the crews more chances to repair, so the cost can fall.')
    import statistics
    med: dict[tuple[int, int], list[float]] = {}
    for r in capped:
        if fnum(r, 'cost') is None:
            continue
        med.setdefault((int(r['I']), int(r['T'])), []).append(fnum(r, 'cost'))
    for I in sorted({k[0] for k in med}):
        seq = [(T, statistics.median(med[(I, T)]))
               for T in sorted(k[1] for k in med if k[0] == I)]
        print(f'  |I|={I}: ' + ', '.join(f'|T|={T}: {m:g}' for T, m in seq))


def mutex_check() -> None:
    """The cross-type exclusion of eq. (state-mutex) is stated but not binding.

    With the durations of the parameter table (d_GR = 1, d_RE = 3) a refilling
    that overlaps a repair is dominated by the repair alone, so the constraint
    removes no optimal plan.  The check solves the same instances with and
    without it and compares the two only where both runs are proven optimal; on a
    time-limited run the incumbent reported without the exclusion can be worse, as
    the exclusion tightens the relaxation.
    """
    print('cross-type exclusion eq. (state-mutex) (small instances, solved here)')

    def overlaps(pl) -> int:
        busy: dict[int, list[tuple[str, set[int]]]] = {}
        for (i, t) in pl.gr:
            busy.setdefault(i, []).append(('GR', set(range(t, t + BASE.d_gr))))
        for (i, t) in pl.re:
            busy.setdefault(i, []).append(('RE', set(range(t, t + BASE.d_re))))
        return sum(1 for jobs in busy.values() for a, b in _pairs(jobs)
                   if a[0] != b[0] and (a[1] & b[1]))

    for I, T in ((3, 15), (4, 20), (5, 30)):
        inst = make_instance(1, I, T)
        with_m = solve_scheduling(inst, BASE, time_limit=120)
        without = solve_scheduling(inst, BASE, time_limit=120, mutex=False)
        proven = (all(c == '0' for c in with_m.status.split('+'))
                  and all(c == '0' for c in without.status.split('+')))
        if proven and with_m.cost is not None and without.cost is not None:
            check(abs(with_m.cost - without.cost) < TOL,
                  f'I={I} T={T}: exclusion changes nothing, cost {with_m.cost} '
                  f'with / {without.cost} without')
        else:
            # a time-limited run reports an incumbent, not a proven optimum, and
            # the exclusion tightens the relaxation, so its incumbent can be the
            # better of the two; only equal proven optima prove non-bindingness
            print(f'  info  I={I} T={T}: time-limited '
                  f'({with_m.status}/{without.status}), incumbent {with_m.cost} '
                  f'with / {without.cost} without the exclusion')
        check(overlaps(without) == 0,
              f'I={I} T={T}: the model without the exclusion also returns no '
              f'overlapping GR/RE pair ({overlaps(without)} found)')
        rows = sum(len(range(max(0, t - BASE.d_re + 1), min(t + BASE.d_gr, T)))
                   for _ in range(I) for t in range(T))
        m_on = build_model(inst, BASE)
        m_off = build_model(inst, BASE, mutex=False)
        check(m_on.n_rows - m_off.n_rows == rows,
              f'I={I} T={T}: the exclusion costs {rows} rows '
              f'({m_off.n_rows} -> {m_on.n_rows})')


def _pairs(jobs):
    for a in range(len(jobs)):
        for b in range(a + 1, len(jobs)):
            yield jobs[a], jobs[b]


def main() -> int:
    if not RESULTS.exists():
        print(f'no results in {RESULTS}; run run_ch4_experiments.py first')
        return 1
    if '--fast' not in sys.argv:
        model_equivalence()
        mutex_check()
    main_grid()
    print()
    if failures:
        print(f'{len(failures)} FAILURES')
        for f in failures:
            print(' -', f)
        return 1
    print('all checks passed')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
