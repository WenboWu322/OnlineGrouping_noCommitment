r"""Tables and key numbers for the trigger-set study.

Reads whatever ``trigger_study`` has written under ``results_triggers/`` and
turns it into the numbers quoted in ``docs/triggers_reduction_analysis_zh.md``:

* ``verify``      one line: are the pre-reduction and post-reduction runs equal?
* ``ablation``    per variant, per policy, with paired tests against S5_full
* ``grid``        m^risk x L^per matrices for cost, solver calls, exposure
* ``robustness``  channel x policy, with the delta of the reduced arm
* ``trace``       solve counts and which condition caused them

Usage
-----
    python3 -m online_grouping.trigger_report            # prints and writes
    python3 -m online_grouping.trigger_report --json     # machine-readable only

Output: ``results_triggers/key_numbers.json``.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'results_triggers'

POLICY_ORDER = ['S7_static', 'S3_event_ch5win', 'S5_full', 'S5_periodic_only',
                'S5_margin_only', 'S5_proposed', 'S6_daily']
METRICS = ('total_cost', 'setup_cost', 'shift_penalty', 'emergency_cost',
           'below_ref_days', 'below_min_days', 'interventions', 'dispatches',
           'plan_changes', 'solver_calls', 'solved_days', 'mean_gap_solves',
           'max_gap_solves', 'n_at_risk_events')
GRID_METRICS = ('total_cost', 'solver_calls', 'below_ref_days', 'plan_changes',
                'emergency_cost', 'max_gap_solves')


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open() as fh:
        return list(csv.DictReader(fh))


def _f(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


# ----------------------------------------------------------------------
def verify_block() -> dict:
    p = OUT / 'verify' / 'equivalence.json'
    return json.loads(p.read_text()) if p.exists() else {}


def ablation_block() -> dict:
    rows = _rows(OUT / 'ablation' / 'summary.csv')
    out: dict[str, dict] = {}
    for r in rows:
        v, p = r['variant'], r['policy']
        e = out.setdefault(v, {})[p] = {m: _f(r.get(f'{m}_mean')) for m in METRICS}
        for m in ('total_cost', 'solver_calls', 'plan_changes', 'below_min_days',
                  'emergency_cost'):
            e[f'{m}_p_vs_full'] = _f(r.get(f'{m}_p_vs_S5_full'))
            e[f'{m}_delta_vs_full'] = _f(r.get(f'{m}_mean_delta_vs_S5_full'))
    return out


def grid_block() -> dict:
    rows = _rows(OUT / 'grid' / 'grid_summary.csv')
    out: dict[str, dict] = {}
    for r in rows:
        base = r['variant'].split('__')[0]
        key = (float(r['risk_margin_days']), int(r['replan_max_interval']))
        out.setdefault(base, {})[f'{key[0]:g}|{key[1]}'] = {
            m: _f(r.get(f'{m}_mean')) for m in GRID_METRICS}
    return out


def robustness_block() -> dict:
    rows = _rows(OUT / 'robustness' / 'channel_summary.csv')
    out: dict[str, dict] = {}
    for r in rows:
        e = out.setdefault(r['channel'], {})[r['policy']] = {
            m: _f(r.get(f'{m}_mean')) for m in GRID_METRICS}
    for ch, per in out.items():
        if 'S5_full' in per and 'S5_proposed' in per:
            f, p = per['S5_full'], per['S5_proposed']
            out[ch]['delta_reduced_minus_full'] = {
                m: (None if f.get(m) is None or p.get(m) is None
                    else round(p[m] - f[m], 3)) for m in GRID_METRICS}
    return out


def trace_block() -> dict:
    rows = _rows(OUT / 'trace' / 'decision_days.csv')
    events = _rows(OUT / 'trace' / 'risk_margin_events.csv')
    per: dict[str, dict] = {}
    reasons: dict[str, dict] = {}
    for v in sorted({r['variant'] for r in rows}):
        agg = dict(solves_full=[], solves_red=[], overlap=[], only_full=[],
                   only_red=[], gap_full=[], gap_red=[])
        for s in sorted({r['seed'] for r in rows if r['variant'] == v}):
            rs = [r for r in rows if r['variant'] == v and r['seed'] == s]
            fs = sorted(int(r['day']) for r in rs if r['full_solved'] == 'True')
            ds = sorted(int(r['day']) for r in rs if r['reduced_solved'] == 'True')
            agg['solves_full'].append(len(fs))
            agg['solves_red'].append(len(ds))
            agg['overlap'].append(len(set(fs) & set(ds)))
            agg['only_full'].append(len(set(fs) - set(ds)))
            agg['only_red'].append(len(set(ds) - set(fs)))
            agg['gap_full'].append(max([b - a for a, b in zip(fs, fs[1:])], default=0))
            agg['gap_red'].append(max([b - a for a, b in zip(ds, ds[1:])], default=0))
        per[v] = {k: [int(x) for x in vals] for k, vals in agg.items()}
        cnt: dict[str, dict] = {'full': {}, 'red': {}}
        for r in rows:
            if r['variant'] != v:
                continue
            for arm, col in (('full', 'full_reasons'), ('red', 'reduced_reasons')):
                for x in (r[col] or '').split(';'):
                    if x:
                        cnt[arm][x] = cnt[arm].get(x, 0) + 1
        reasons[v] = cnt
    ev: dict[str, dict] = {}
    for p in sorted({e['policy'] for e in events}):
        sub = [e for e in events if e['policy'] == p]
        sl = [_f(e['slack'], 0.0) for e in sub]
        ev[p] = dict(n=len(sub), slack_min=min(sl) if sl else None,
                     slack_max=max(sl) if sl else None,
                     slack_negative=sum(1 for x in sl if x < 0),
                     basis={k: sum(1 for e in sub if e['reference_basis'] == k)
                            for k in ('planned', 'earliest_feasible')})
    return dict(per_variant=per, reasons=reasons, risk_events=ev)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--json', action='store_true', help='only write the JSON file')
    args = ap.parse_args(argv)
    data = dict(verify=verify_block(), ablation=ablation_block(),
                grid=grid_block(), robustness=robustness_block(),
                trace=trace_block())
    (OUT / 'key_numbers.json').write_text(json.dumps(data, indent=1))
    if args.json:
        print(f'wrote {OUT}/key_numbers.json')
        return

    v = data['verify']
    print("=== verify ===")
    print(f"  runs={v.get('runs')} fields={v.get('fields_compared')} "
          f"mismatches={v.get('mismatched_fields')} identical={v.get('identical')}")
    print("\n=== ablation (mean over seeds) ===")
    for var, per in data['ablation'].items():
        print(f"  {var}")
        hdr = ['policy'] + [m[:10] for m in ('total_cost', 'emergency_cost',
                                             'below_ref_days', 'below_min_days',
                                             'plan_changes', 'solver_calls')]
        print('    ' + ''.join(f"{h:>13s}" for h in hdr))
        for p in POLICY_ORDER:
            if p not in per:
                continue
            e = per[p]
            print('    ' + f"{p:>13s}" + ''.join(
                f"{(e[m] if e[m] is not None else float('nan')):>13.1f}"
                for m in ('total_cost', 'emergency_cost', 'below_ref_days',
                          'below_min_days', 'plan_changes', 'solver_calls')))
        red = per.get('S5_proposed', {})
        print('    reduced (S5_proposed) vs full, paired over seeds: ' + json.dumps(
            {k: dict(p=red.get(f'{k}_p_vs_full'), mean_delta=red.get(f'{k}_delta_vs_full'))
             for k in ('total_cost', 'solver_calls', 'plan_changes',
                       'emergency_cost', 'below_min_days')}))
    print(f"\nwrote {OUT}/key_numbers.json")


if __name__ == '__main__':
    main()
