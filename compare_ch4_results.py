"""Compare two chapter-4 result sets cell by cell and median by median.

Default comparison: the published study (results/ch4, produced by the model
without the cross-type exclusion) against the re-run with it (results/ch4_mutex)::

    python3 compare_ch4_results.py [OLD_DIR] [NEW_DIR]


Reports per-cell differences for the MILP rows (the benchmarks are simulations
and cannot change), and the medians that the chapter's tables and running text
quote, so a change in a published number cannot slip through.
"""
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

import sys
OLD = Path(sys.argv[1] if len(sys.argv) > 2 else 'results/ch4')
NEW = Path(sys.argv[2] if len(sys.argv) > 2 else 'results/ch4_mutex')
KEY = ('experiment', 'I', 'T', 'seed', 'policy', 'variant',
       'q_multiplier', 'c_re', 'rho_bar_gr', 'rho_bar_re', 'H', 'r_hist_bar', 'omega')
FIELDS = ('status', 'cost', 'leakage_kg', 'n_gr', 'n_re', 'alarms')


def load(path: Path) -> dict:
    out = {}
    for name in ('main.csv', 'scale.csv', 'leakfloor.csv', 'sensitivity.csv'):
        if not (path / name).exists():
            continue
        for r in csv.DictReader((path / name).open()):
            out[tuple(r[k] or 'none' for k in KEY)] = r
    return out


def num(v):
    return None if v in ('', None) else float(v)


old, new = load(OLD), load(NEW)
missing = [k for k in old if k not in new]
print(f'baseline rows: {len(old)}   new rows: {len(new)}   not yet recomputed: {len(missing)}')

diff, only_status = [], []
for k, ro in old.items():
    rn = new.get(k)
    if rn is None:
        continue
    if ro['policy'] != 'milp':
        continue
    changes = {f: (ro[f], rn[f]) for f in FIELDS if (ro[f] or '') != (rn[f] or '')}
    if not changes:
        continue
    (only_status if set(changes) == {'status'} else diff).append((k, changes))

print(f'MILP rows whose cost / mass / task counts changed: {len(diff)}')
for k, ch in diff[:20]:
    print('   ', k[0], f'I={k[1]} T={k[2]} seed={k[3]} {k[4]}/{k[5]}', ch)
print(f'MILP rows where only the solver status string differs: {len(only_status)}')

# medians as the tables and the text quote them
for name in ('main.csv', 'scale.csv', 'sensitivity.csv'):
    if not (OLD / name).exists() or not (NEW / name).exists():
        continue
    agg = defaultdict(lambda: defaultdict(list))
    for src, tag in ((OLD, 'old'), (NEW, 'new')):
        for r in csv.DictReader((src / name).open()):
            key = (r['experiment'], r['I'], r['T'], r['policy'], r['variant'])
            for f in ('cost', 'leakage_kg', 'n_gr', 'n_re'):
                v = num(r[f])
                if v is not None:
                    agg[key][f + tag].append(v)
    moved = []
    for key, acc in sorted(agg.items()):
        for f in ('cost', 'leakage_kg', 'n_gr', 'n_re'):
            a, b = acc.get(f + 'old', []), acc.get(f + 'new', [])
            if a and b and abs(median(a) - median(b)) > 1e-9:
                moved.append((key, f, round(median(a), 4), round(median(b), 4)))
    print(f'{name}: median cells that moved: {len(moved)}')
    for m in moved[:12]:
        print('   ', m)
