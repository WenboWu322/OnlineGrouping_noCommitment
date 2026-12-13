r"""Trigger-set study for Chapter 6, Section 6.4.3 (replanning conditions).

Why this exists
---------------
Section 6.4.3 of the thesis lists six conditions that start a re-solve. The
study keeps only the two that answer an economic question:

* condition 4 ``margin``   - the risk margin of a task has fallen to m^risk,
  i.e. the predicted pressure is about to fall through the safety margin;
* condition 6 ``periodic`` - the plan is at least L^per days old, which also
  performs the first solve.

The conditions that were dropped (1 initial plan, 2 open task, 3 retained date
not admissible, 5 drift of the reference date) are still implemented, because
the configuration that used them has to stay reproducible and because the
comparison below needs them as an arm.

Blocks
------
verify      every event-based policy, run with the pre-reduction trigger set,
            must reproduce ``prechange_reference/`` value for value.  This is
            what proves that the reduction did not touch anything else.
ablation    the four variants, the two surviving conditions alone and together,
            the pre-reduction set, the Chapter 5 baseline, daily re-solve and
            the static plan.
grid        m^risk x L^per, the only two knobs the reduced method has left.
robustness  the reduced set under worse data (noise, missing records, shocks,
            chance-constraint tolerance), against the pre-reduction set.

Usage
-----
    python3 -m online_grouping.trigger_study --block all --jobs 16
    python3 -m online_grouping.trigger_study --block verify
    python3 -m online_grouping.trigger_study --block grid --seeds 20

Every block writes ``rows.csv`` / ``summary.csv`` under
``results_triggers/<block>/`` and the block summaries are merged into
``results_triggers/summary.json``.
"""
# Historical: this driver swept the risk margin m^risk, which is no longer part
# of the method. Condition 4 now asks whether a planned day lies past its last
# admissible day and has no threshold, so there is nothing left to sweep; the
# outputs it produced are kept under results_triggers/ as the record of that
# comparison. Run the method study instead: python -m online_grouping.method_study.
raise SystemExit("trigger_study.py describes a study of the removed risk-margin threshold; "
               "see the note above and use online_grouping.method_study.")

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import asdict, replace as dc_replace
from pathlib import Path

import numpy as np

from .config import Config, PolicyConfig, ScenarioConfig
from .experiment import VARIANTS, run_matrix, summarise, write_outputs
from .metrics import wilcoxon_paired
from .policies import TRIGGERS_FULL
from .scenarios import World

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'results_triggers'

# policies compared in every block that can afford it
ABLATION_POLICIES = ['S7_static', 'S3_event_ch5win', 'S5_full', 'S5_periodic_only',
                     'S5_margin_only', 'S5_proposed', 'S6_daily']
REDUCED = 'S5_proposed'          # the reduced method (margin + periodic)
LEGACY = 'S5_full'               # the method before the reduction
VERIFY_POLICIES = ['S1_reactive', 'S2_periodic', 'S3_event_ch5win',
                   'S4_event_riskwin', 'S5_proposed', 'S6_daily',
                   'S7_static', 'O1_oracle']
# timing is a property of the machine, not of the model: wall_seconds always
# differs and solver_seconds differs whenever the solver was slowed by other
# load.  Every model quantity is compared.
VERIFY_IGNORE = {'wall_seconds', 'solver_seconds'}

# sensitivity axes that the reduced trigger set has to survive
CHANNELS = ('clean', 'noisy', 'missing20', 'shock', 'eps25')
GRID_MARGIN = [0.0, 1.0, 2.0, 3.0, 5.0]
GRID_INTERVAL = [3, 5, 7, 10, 14]

# Operating point of the study, set from the command line.  It is applied to
# every block, so that a comparison of trigger sets, a sensitivity sweep and a
# robustness check all describe the same configuration of the method.
_OP: dict = {}
_TAG = ''


def _policy(**kw) -> PolicyConfig:
    """Policy with the operating point of the study applied, then overridden."""
    return dc_replace(dc_replace(PolicyConfig(), **_OP), **kw)


def _dir(name: str) -> Path:
    """Output directory of a block.  ``_TAG`` keeps a run at a non-default
    operating point from overwriting the run at the configuration default."""
    return OUT / f'{name}{_TAG}'


def _write(out: Path, rows: list[dict], summary: list[dict],
           cfg_sample: ScenarioConfig) -> None:
    write_outputs(out, rows, summary, Config(scenario=cfg_sample))


def block_verify_report() -> dict:
    """Compare the two committed ``rows.csv`` files without re-running anything.

    ``block_verify`` regenerates 960 runs; this re-reads whatever is on disk, so
    the verdict can be re-derived (or re-derived after the ignore list changed)
    without spending compute.  Fields are compared with a relative tolerance:
    float values written by ``csv`` round-trip exactly, but a recomparison of
    older files should not fail on the last bits of a double.
    """
    old = {(r['variant'], str(r['seed']), r['policy']): r
           for r in _read(OUT / 'prechange_reference' / 'rows.csv')}
    new = {(r['variant'], str(r['seed']), r['policy']): r
           for r in _read(OUT / 'verify' / 'rows.csv')}
    cnt: dict[str, int] = {}
    maxrel: dict[str, float] = {}
    checked = 0
    for key, n in new.items():
        o = old.get(key)
        if o is None:
            cnt['missing_in_reference'] = cnt.get('missing_in_reference', 0) + 1
            continue
        for f, v in n.items():
            if f in VERIFY_IGNORE or f not in o:
                continue
            checked += 1
            try:
                a, b = float(v), float(o[f])
                same = abs(a - b) <= 1e-9 + 1e-9 * max(abs(a), abs(b))
            except (TypeError, ValueError):
                same = str(v) == str(o[f])
            if not same:
                cnt[f] = cnt.get(f, 0) + 1
                try:
                    rel = abs(float(v) - float(o[f])) / max(abs(float(o[f])), 1e-12)
                except (TypeError, ValueError):
                    rel = 1.0
                maxrel[f] = max(maxrel.get(f, 0.0), rel)
    verdict = dict(policy_set=TRIGGERS_FULL, runs=len(new),
                   reference_runs=len(old), fields_compared=checked,
                   mismatched_fields=cnt,
                   max_relative_difference={k: round(v, 6) for k, v in maxrel.items()},
                   ignored_fields=sorted(VERIFY_IGNORE),
                   identical=all(k == 'missing_in_reference' for k in cnt))
    (OUT / 'verify').mkdir(exist_ok=True)
    (OUT / 'verify' / 'equivalence.json').write_text(json.dumps(verdict, indent=1))
    print(f"[verify-report] {len(new)} runs, {checked} fields, "
          f"mismatches={cnt or 'none'}", flush=True)
    return verdict


# ----------------------------------------------------------------------
def block_verify(jobs: int) -> dict:
    """Run everything with the pre-reduction triggers and compare row by row.

    The reference was frozen before three things changed: the trigger set, the
    daily cycle (``lead_days``) and the removal of locks.  It is therefore no
    longer an equivalence check but a measurement of what those changes did;
    ``ablation`` and ``timing`` are the checks to read against the current code.
    The operating point is pinned to the one the reference was produced at,
    whatever the defaults of the code now are, so that what is compared stays the
    changes rather than the point.
    """
    if _OP or _TAG:
        raise SystemExit('verify compares against results_triggers/'
                         'prechange_reference, which was produced at the '
                         'configuration default; run it without --m-risk, '
                         '--L-per or --tag.')
    rows = run_matrix(VARIANTS, range(1, 31), VERIFY_POLICIES, jobs,
                      policy_cfg=_policy(triggers=TRIGGERS_FULL,
                                        risk_margin_days=0.0))
    out = OUT / 'verify'
    _write(out, rows, summarise(rows), VARIANTS['A_low_uniform'])
    return block_verify_report()


# ----------------------------------------------------------------------
def block_ablation(seeds: int, jobs: int) -> dict:
    rows = run_matrix(VARIANTS, range(1, seeds + 1), ABLATION_POLICIES, jobs,
                      policy_cfg=_policy())
    summary = summarise(rows)
    _add_pairwise(rows, summary, versus=LEGACY)
    out = _dir('ablation')
    _write(out, rows, summary, VARIANTS['A_low_uniform'])
    print(f'[ablation] {len(rows)} runs -> {out}', flush=True)
    return dict(runs=len(rows), out=str(out))


def _add_pairwise(rows: list[dict], summary: list[dict], versus: str) -> None:
    """Paired tests of every policy against `versus` on the paired seeds."""
    keys = ('total_cost', 'below_min_days', 'solver_calls', 'plan_changes',
            'emergency_cost', 'solved_days')
    by: dict[tuple, dict] = {}
    for r in rows:
        by.setdefault((r['variant'], r['policy']), {})[r['seed']] = r
    for entry in summary:
        base = by.get((entry['variant'], versus), {})
        grp = by.get((entry['variant'], entry['policy']), {})
        for k in keys:
            a = [grp[s].get(k) for s in sorted(grp) if grp[s].get(k) is not None]
            b = [base[s].get(k) for s in sorted(grp) if s in base
                 and base[s].get(k) is not None]
            if len(a) == len(b) and len(a) > 1:
                st = wilcoxon_paired(a, b)
                entry[f'{k}_p_vs_{versus}'] = st['pvalue']
                entry[f'{k}_mean_delta_vs_{versus}'] = st['mean_diff']


# ----------------------------------------------------------------------
# ----------------------------------------------------------------------
def block_timing(seeds: int, jobs: int) -> dict:
    """Isolate the daily cycle of Section 6.4.1 from every other change.

    The only thing that moves is the actuation lag.  The same code, the same
    seeds and the same operating point are run once with ``lead_days = 1``,
    which is the cycle that decided on one day for the next, and once with
    ``lead_days = 0``, the cycle of the thesis, which decides and executes on
    the same day.  The paired difference per variant says what that timing
    costs and what it buys, independently of the trigger set and of the
    anchoring.
    """
    from dataclasses import replace
    rows = []
    for lag in (0, 1):
        for vname, sc in VARIANTS.items():
            tag = f'{vname}__lag{lag}'
            rows += run_matrix({tag: replace(sc, lead_days=lag)},
                               range(1, seeds + 1), [REDUCED], jobs,
                               policy_cfg=_policy())
    out = _dir('timing')
    out.mkdir(parents=True, exist_ok=True)
    _dump(out / 'rows.csv', rows)
    _write_timing_summary(out)
    print(f'[timing] {len(rows)} runs -> {out}', flush=True)
    return dict(runs=len(rows), out=str(out))


def block_timing_report() -> dict:
    """Re-aggregate the actuation-lag comparison from the rows already stored."""
    out = _dir('timing')
    rows = _read(out / 'rows.csv')
    agg = _write_timing_summary(out)
    for e in agg:
        print(f"{e['variant']:<16} "
              + ' '.join(f"{k.split('_delta')[0]}: same day {e[k + '_same_day']:.1f} "
                         f"vs one-day lag {e[k + '_lag_one_day']:.1f} "
                         f"(delta {e[k + '_delta']:+.1f})"
                         for k in ('total_cost', 'below_ref_days', 'plan_changes')
                         if e.get(k + '_delta') is not None), flush=True)
    return dict(runs=len(rows), out=str(out), summary=agg)


def _write_timing_summary(out: Path) -> list[dict]:
    agg = _aggregate_timing(_read(out / 'rows.csv'))
    _dump(out / 'timing_summary.csv', agg)
    (out / 'timing_summary.json').write_text(json.dumps(agg, indent=1))
    return agg


TIMING_METRICS = ('total_cost', 'below_ref_days', 'below_min_days',
                  'plan_changes', 'solver_calls', 'interventions',
                  'emergency', 'max_shift')


def _aggregate_timing(rows: list[dict]) -> list[dict]:
    """Paired comparison of the two actuation lags, per variant."""
    import re
    num = _num
    grp: dict[tuple[str, int], dict[int, dict]] = {}
    for r in rows:
        m = re.match(r'(.*)__lag(\d)$', r['variant'])
        if not m:
            continue
        v, lag = m.groups()
        grp.setdefault((v, int(lag)), {})[r['seed']] = r
    out = []
    for v in sorted({k[0] for k in grp}):
        same, late = grp.get((v, 0), {}), grp.get((v, 1), {})
        seeds = sorted(set(same) & set(late))
        if not seeds:
            continue
        e = dict(variant=v, n_seeds=len(seeds))
        for k in TIMING_METRICS:
            a = [x for x in (num(same[s], k) for s in seeds) if x is not None]
            b = [x for x in (num(late[s], k) for s in seeds) if x is not None]
            e[f'{k}_same_day'] = float(np.mean(a)) if a else None
            e[f'{k}_lag_one_day'] = float(np.mean(b)) if b else None
            e[f'{k}_delta'] = (float(np.mean(a)) - float(np.mean(b))
                               if a and b else None)
        out.append(e)
    return out


# ----------------------------------------------------------------------
def block_grid(seeds: int, jobs: int, variants=('D_high_cluster',
                                                'A_low_uniform')) -> dict:
    rows = []
    for vname in variants:
        sc = VARIANTS[vname]
        for m in GRID_MARGIN:
            for L in GRID_INTERVAL:
                tag = f'{vname}__margin{m:g}_per{L}'
                r = run_matrix({tag: sc}, range(1, seeds + 1), [REDUCED], jobs,
                               policy_cfg=_policy(risk_margin_days=m,
                                                  replan_max_interval=L))
                for row in r:
                    row['risk_margin_days'] = m
                    row['replan_max_interval'] = L
                rows += r
                print(f'[grid] {tag}: {len(r)} runs', flush=True)
    out = _dir('grid')
    out.mkdir(parents=True, exist_ok=True)
    _dump(out / 'rows.csv', rows)
    agg = _aggregate_grid(rows)
    _dump(out / 'grid_summary.csv', agg)
    (out / 'grid_summary.json').write_text(json.dumps(agg, indent=1))
    print(f'[grid] {len(rows)} runs -> {out}', flush=True)
    return dict(runs=len(rows), out=str(out))


GRID_METRICS = ('total_cost', 'setup_cost', 'shift_penalty', 'emergency_cost',
                'below_ref_days', 'below_min_days', 'unserviced_alarms',
                'min_pressure', 'interventions', 'dispatches', 'plan_changes',
                'solver_calls', 'solver_seconds', 'solved_days', 'solved_share',
                'mean_gap_solves', 'max_gap_solves', 'n_at_risk_events')


def _aggregate_grid(rows: list[dict]) -> list[dict]:
    by: dict[tuple, list[dict]] = {}
    for r in rows:
        by.setdefault((r['variant'], float(r['risk_margin_days']),
                       int(r['replan_max_interval'])), []).append(r)
    out = []
    for (v, m, L), group in sorted(by.items()):
        e = dict(variant=v, risk_margin_days=m, replan_max_interval=L,
                 n_seeds=len(group))
        for k in GRID_METRICS:
            vals = [g[k] for g in group if g.get(k) is not None]
            e[f'{k}_mean'] = float(np.mean(vals)) if vals else None
            e[f'{k}_sd'] = float(np.std(vals, ddof=1)) if len(vals) > 1 else None
        out.append(e)
    return out


# ----------------------------------------------------------------------
def block_robustness(seeds: int, jobs: int) -> dict:
    """The reduced trigger set under worse data, against the pre-reduction one.

    Only the data-quality channel changes between the rows; the trigger set is
    the single design difference between the two policies compared.
    """
    rows = []
    policies = [LEGACY, REDUCED]
    base = VARIANTS['D_high_cluster']
    # sigma_meas / p_missing / quantisation / shock_rate are policy fields
    # (they describe the measurement and event channels, not the plant), while
    # the chance-constraint tolerance epsilon is a scenario field.
    for name in CHANNELS:
        sc, pcfg = base, None
        if name == 'clean':
            pcfg = _policy(sigma_meas=0.001, p_missing=0.0, quantisation=0.0)
        elif name == 'noisy':
            pcfg = _policy(sigma_meas=0.020)
        elif name == 'missing20':
            pcfg = _policy(p_missing=0.20)
        elif name == 'shock':
            pcfg = _policy(shock_rate=0.005)
        elif name == 'eps25':
            sc = dc_replace(base, epsilon=0.25)
        else:                                  # pragma: no cover
            raise KeyError(name)
        r = run_matrix({f'D_{name}': sc}, range(1, seeds + 1), policies, jobs,
                       policy_cfg=pcfg)
        for row in r:
            row['channel'] = name
        rows += r
        print(f'[robustness] {name}: {len(r)} runs', flush=True)
    out = _dir('robustness')
    out.mkdir(parents=True, exist_ok=True)
    _dump(out / 'rows.csv', rows)
    agg = []
    by: dict[tuple, list[dict]] = {}
    for r in rows:
        by.setdefault((r['channel'], r['policy']), []).append(r)
    for (ch, pol), group in sorted(by.items()):
        e = dict(channel=ch, policy=pol, n_seeds=len(group))
        for k in GRID_METRICS:
            vals = [g[k] for g in group if g.get(k) is not None]
            e[f'{k}_mean'] = float(np.mean(vals)) if vals else None
        agg.append(e)
    _dump(out / 'channel_summary.csv', agg)
    print(f'[robustness] {len(rows)} runs -> {out}', flush=True)
    return dict(runs=len(rows), out=str(out))


def block_trace(seeds: int, jobs: int, variants=('A_low_uniform', 'D_high_cluster')) -> dict:
    """Day-by-day comparison of which condition fires, reduced vs pre-reduction.

    Written as one long CSV: one row per (variant, seed, day) with the solved
    flag and the reasons of both arms side by side, plus a file of the
    risk-margin events (task, slack left, what was planned) behind them.  This
    is the artifact to read when Section 6.4.3 is rewritten: it shows that the
    reduced set solves on a sparse, mostly regular grid and that every
    additional solve of the full set is a churn event.
    """
    from .controller import OnlineRunner
    from .policies import by_name
    rows, events = [], []
    for vname in variants:
        sc = VARIANTS[vname]
        for seed in range(1, seeds + 1):
            arms = {}
            for pol in (LEGACY, REDUCED):
                cfg = Config(scenario=sc, policy=_policy(), seed=seed)
                strategy = next(s for s in by_name([pol]))
                run = OnlineRunner(cfg, World(cfg), strategy).run()
                # decision_log only records the days on which nothing happened;
                # the solved days and their reasons live in solver_log
                arms[pol] = ({e['day']: e for e in run.decision_log},
                             {e['day']: e.get('reasons', '') for e in run.solver_log},
                             run)
                for e in run.risk_log:
                    events.append(dict(variant=vname, seed=seed, policy=pol, **e))
            (dl_full, sl_full, _), (dl_red, sl_red, _) = arms[LEGACY], arms[REDUCED]
            # decision_log only holds the days on which nothing was solved, so
            # the day set has to be completed with the solve days
            days = sorted(set(dl_full) | set(dl_red) | set(sl_full) | set(sl_red))
            for day in days:
                f, r = dl_full.get(day, {}), dl_red.get(day, {})
                rows.append(dict(variant=vname, seed=seed, day=day,
                                 n_pending=r.get('n_pending', f.get('n_pending')),
                                 n_active=r.get('n_active', f.get('n_active')),
                                 full_solved=day in sl_full,
                                 full_reasons=sl_full.get(day, ''),
                                 reduced_solved=day in sl_red,
                                 reduced_reasons=sl_red.get(day, '')))
    out = _dir('trace')
    out.mkdir(parents=True, exist_ok=True)
    _dump(out / 'decision_days.csv', rows)
    _dump(out / 'risk_margin_events.csv', events)
    print(f'[trace] {len(rows)} day-rows, {len(events)} risk events -> {out}',
          flush=True)
    return dict(day_rows=len(rows), risk_events=len(events), out=str(out))


# ----------------------------------------------------------------------
def _read(path: Path) -> list[dict]:
    """Rows stored by :func:`_dump`, as they were written (strings)."""
    with path.open() as fh:
        return list(csv.DictReader(fh))


def _num(row: dict, key: str) -> float | None:
    """Stored value as a number, or ``None`` when absent or not numeric."""
    v = row.get(key)
    if v in (None, '', 'None'):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _dump(path: Path, records: list[dict]) -> None:
    keys: list[str] = []
    for r in records:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open('w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in records:
            w.writerow({k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
                        for k, v in r.items()})


def _read(path: Path) -> list[dict]:
    with path.open() as fh:
        return list(csv.DictReader(fh))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--block', default='all',
                    choices=['all', 'verify', 'verify-report', 'ablation', 'grid',
                             'robustness', 'trace', 'timing', 'timing-report'])
    ap.add_argument('--seeds', type=int, default=30)
    ap.add_argument('--grid-seeds', type=int, default=20)
    ap.add_argument('--jobs', type=int, default=16)
    ap.add_argument('--m-risk', type=float, default=None,
                    help='m^risk in days for every block (default: config value)')
    ap.add_argument('--L-per', type=int, default=None,
                    help='L^per in days for every block (default: config value)')
    ap.add_argument('--tag', default='',
                    help='suffix for the output directories, e.g. _op')
    args = ap.parse_args(argv)
    if args.m_risk is not None or args.L_per is not None:
        global _OP, _TAG
        if args.m_risk is not None:
            _OP['risk_margin_days'] = args.m_risk
        if args.L_per is not None:
            _OP['replan_max_interval'] = args.L_per
        _TAG = args.tag
    if args.block == 'timing-report':
        print(json.dumps(block_timing_report(), indent=1))
        return
    if args.block == 'verify-report':
        print(json.dumps(block_verify_report(), indent=1))
        return
    OUT.mkdir(exist_ok=True)
    report: dict = {}
    if args.block in ('all', 'verify'):
        report['verify'] = block_verify(args.jobs)
    if args.block in ('all', 'ablation'):
        report['ablation'] = block_ablation(args.seeds, args.jobs)
    if args.block in ('all', 'grid'):
        report['grid'] = block_grid(args.grid_seeds, args.jobs)
    if args.block == 'timing':
        report['timing'] = block_timing(args.seeds, args.jobs)
    if args.block in ('all', 'robustness'):
        report['robustness'] = block_robustness(args.grid_seeds, args.jobs)
    if args.block in ('all', 'trace'):
        report['trace'] = block_trace(min(args.grid_seeds, 3), args.jobs)
    (OUT / f'summary{args.tag}.json').write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1), flush=True)


if __name__ == '__main__':
    main()
