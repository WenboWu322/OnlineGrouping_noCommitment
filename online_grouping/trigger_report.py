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
# Historical: this driver swept the risk margin m^risk, which is no longer part
# of the method. Condition 4 now asks whether a planned day lies past its last
# admissible day and has no threshold, so there is nothing left to sweep; the
# outputs it produced are kept under results_triggers/ as the record of that
# comparison. Run the method study instead: python -m online_grouping.method_study.
raise SystemExit("trigger_report.py describes a study of the removed risk-margin threshold; "
               "see the note above and use online_grouping.method_study.")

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


# ----------------------------------------------------------------------
# LaTeX output for the thesis
# ----------------------------------------------------------------------
# Arms of the trigger-set comparison, in the order they are printed, with the
# wording used in the chapter.  The conditions are the ones of Section 6.4.3.
TRIGGER_ARMS = (
    ('S5_full', 'five conditions'),
    ('S5_proposed', 'margin and interval (proposed)'),
    ('S5_periodic_only', 'interval only'),
    ('S5_margin_only', 'margin only'),
)
CHANNEL_LABEL = {
    'clean': 'clean records',
    'noisy': '$\\sigma_y=0.020$ bar',
    'missing20': '$\\rho^{\\mathrm{miss}}=0.20$',
    'shock': 'rate shocks, 0.005 day$^{-1}$',
    'eps25': '$\\varepsilon=0.25$',
}
VARIANT_LABEL = {
    'A_low_uniform': 'A: low density, uniform',
    'B_low_cluster': 'B: low density, clustered',
    'C_high_uniform': 'C: high density, uniform',
    'D_high_cluster': 'D: high density, clustered',
}


def _medians(rows: list[dict]) -> dict[tuple[str, str], dict[str, float]]:
    """Median of each measure per (group, policy), matching the main table.

    The group is the channel when the block swept the data channels and the
    instance otherwise; robustness rows carry both, and the channel is the
    axis the table is printed on.
    """
    by: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        group = r.get('channel') or r.get('variant')
        by.setdefault((group, r['policy']), []).append(r)
    out = {}
    for key, grp in by.items():
        med = {}
        for m in METRICS:
            vals = [_f(r.get(m)) for r in grp]
            vals = [v for v in vals if v is not None]
            med[m] = float(np.median(vals)) if vals else None
        out[key] = med
    return out


def _fmt_p(pv: float | None) -> str:
    if pv is None or not np.isfinite(pv):
        return '--'
    return f'{pv:.3f}' if pv >= 1e-3 else r'$<10^{-3}$'


# ----------------------------------------------------------------------
# LaTeX output for the thesis
# ----------------------------------------------------------------------
#: a LaTeX row end inside a Python string literal
BS = chr(92) + chr(92)

TAB_OPEN = r'\begin{table}[htbp]' + chr(10) + r'\centering'

CAPTION_TRIGGER = (
    r'\caption{Effect of the trigger set. Median over {seeds} paired seeds'
    r' per entry. The arms differ only in what makes them solve, and run at the'
    r' operating point of the study ($m^{\mathrm{risk}}=2$ days,'
    r' $L^{\mathrm{per}}=5$ days). The set of Section~\ref{subsec:unc-triggers}'
    r' is compared with the wider set it was reduced from, which solves in'
    r' addition whenever a task appears,'
    r' whenever a date already announced ceases to be admissible, and whenever'
    r' the estimated leak rate of a compartment moves. $N^{\mathrm{slv}}$ is the'
    r' number of solver calls, $N^{\mathrm{chg}}$ the number of changed plan'
    r' dates, $A^{\mathrm{ref}}$ the \ac{PMEC}-days below the refilling alarm'
    r' and $C^{\mathrm{tot}}$ the total cost; $p$ is the Wilcoxon signed-rank'
    r' test of the paired cost difference against the first row.}')

CAPTION_CHANNEL = (
    r'\caption{Sensitivity to the quality of the monitoring records. Median'
    r' over {seeds} paired seeds on instance~D. Each channel changes one'
    r' property of the records and leaves the two trigger sets otherwise'
    r' identical; the clean channel removes the noise, the quantisation and the'
    r' gaps at once, and the last row widens the tolerance of the chance'
    r' constraint. The columns repeat the measures of'
    r' Table~\ref{tab:unc-triggers} for the wider trigger set (five) and for'
    r' that of the proposed method (two).}')

CAPTION_TIMING = (
    r'\caption{The daily cycle that acts on the day it decides, against the'
    r' same method one day late. Mean over {seeds} paired seeds per instance,'
    r' with the two trigger conditions of the proposed method at the operating'
    r' point ($m^{\mathrm{risk}}=2$ days, $L^{\mathrm{per}}=5$ days); the only'
    r' difference is whether the plan may place work on the decision day. The'
    r' measures are those of Table~\ref{tab:ch6-results}.}')


def latex_trigger_table(tag: str, seeds: int) -> str:
    """Trigger-set comparison, printed as Table~tab:unc-triggers."""
    rows = _rows(OUT / f'ablation{tag}' / 'rows.csv')
    summ = {(r['variant'], r['policy']): r
            for r in _rows(OUT / f'ablation{tag}' / 'summary.csv')}
    med = _medians(rows)
    tex = [TAB_OPEN, CAPTION_TRIGGER.replace('{seeds}', str(seeds)),
           r'\label{tab:unc-triggers}',
           r'\footnotesize',
           r'\begin{tabular}{@{}l rrrr r@{}}',
           r'\toprule',
           r'Trigger set & $N^{\mathrm{slv}}$ & $N^{\mathrm{chg}}$'
           r' & $A^{\mathrm{ref}}$ & $C^{\mathrm{tot}}$ & $p$ ' + BS,
           r'\midrule']
    last = list(VARIANT_LABEL)[-1]
    for v, vlab in VARIANT_LABEL.items():
        tex.append(r'\multicolumn{6}{@{}l@{}}{\textbf{' + vlab + r'}} ' + BS)
        for arm, lab in TRIGGER_ARMS:
            m = med.get((v, arm))
            if not m:
                continue
            pv = _f(summ.get((v, arm), {}).get('total_cost_p_vs_S5_full'))
            p = '--' if arm == 'S5_full' else _fmt_p(pv)
            cells = (f'{lab} & {m["solver_calls"]:.0f} & '
                     f'{m["plan_changes"]:.0f} & {m["below_ref_days"]:.1f} & '
                     f'{m["total_cost"]:.0f} & {p} ')
            tex.append(cells + BS)
        if v != last:
            tex.append(r'\midrule')
    tex += [r'\bottomrule', r'\end{tabular}', r'\end{table}']
    return '\n'.join(tex) + '\n'


def latex_channel_table(tag: str, seeds: int) -> str:
    """Data-quality comparison, printed as Table~tab:unc-channels."""
    rows = _rows(OUT / f'robustness{tag}' / 'rows.csv')
    med = _medians(rows)
    tex = [TAB_OPEN, CAPTION_CHANNEL.replace('{seeds}', str(seeds)),
           r'\label{tab:unc-channels}',
           r'\footnotesize',
           r'\setlength{\tabcolsep}{3pt}',
           r'\begin{tabular}{@{}l rr rr rr rrr@{}}',
           r'\toprule',
           r'Channel & \multicolumn{2}{c}{$N^{\mathrm{slv}}$} &'
           r' \multicolumn{2}{c}{$N^{\mathrm{chg}}$} &'
           r' \multicolumn{2}{c}{$A^{\mathrm{ref}}$} &'
           r' \multicolumn{3}{c}{$C^{\mathrm{tot}}$} ' + BS,
           r' & five & two & five & two & five & two & five & two & $\Delta$ '
           + BS,
           r'\cmidrule(r){2-3} \cmidrule(r){4-5} \cmidrule(r){6-7}'
           r' \cmidrule{8-10}',
           r'\midrule']
    for ch, lab in CHANNEL_LABEL.items():
        f, p = med.get((ch, 'S5_full')), med.get((ch, 'S5_proposed'))
        if not f or not p:
            continue
        d = 100 * (p['total_cost'] - f['total_cost']) / f['total_cost']
        cells = (f'{lab} & {f["solver_calls"]:.0f} & {p["solver_calls"]:.0f} & '
                 f'{f["plan_changes"]:.0f} & {p["plan_changes"]:.0f} & '
                 f'{f["below_ref_days"]:.1f} & {p["below_ref_days"]:.1f} & '
                 f'{f["total_cost"]:.0f} & {p["total_cost"]:.0f} & '
                 f'{d:+.1f}' + chr(92) + '% ')
        tex.append(cells + BS)
    tex += [r'\bottomrule', r'\end{tabular}', r'\end{table}']
    return '\n'.join(tex) + '\n'


def latex_timing_table(tag: str, seeds: int) -> str:
    """Daily-cycle comparison, printed as Table~tab:unc-timing."""
    path = OUT / f'timing{tag}' / 'timing_summary.csv'
    if not path.exists():
        return ''
    rows = _rows(path)
    num = lambda v: float(v) if v not in ('', None) else float('nan')
    tex = [TAB_OPEN, CAPTION_TIMING.replace('{seeds}', str(seeds)),
           r'\label{tab:unc-timing}',
           r'\footnotesize',
           r'\setlength{\tabcolsep}{3pt}',
           r'\begin{tabular}{@{}l rrr rrr rr rr@{}}',
           r'\toprule',
           r' & \multicolumn{3}{c}{$C^{\mathrm{tot}}$} &'
           r' \multicolumn{3}{c}{$A^{\mathrm{ref}}$} &'
           r' \multicolumn{2}{c}{$N^{\mathrm{chg}}$} &'
           r' \multicolumn{2}{c}{$N^{\mathrm{slv}}$} ' + BS,
           r' & $d{+}1$ & $d$ & $\Delta$ & $d{+}1$ & $d$ & $\Delta$ &'
           r' $d{+}1$ & $d$ & $d{+}1$ & $d$ ' + BS,
           r'\cmidrule(r){2-4} \cmidrule(r){5-7} \cmidrule(r){8-9}'
           r' \cmidrule(l){10-11}',
           r'\midrule']
    for r in rows:
        v = r['variant']
        c1, c0 = num(r['total_cost_lag_one_day']), num(r['total_cost_same_day'])
        a1, a0 = num(r['below_ref_days_lag_one_day']), num(r['below_ref_days_same_day'])
        n1, n0 = num(r['plan_changes_lag_one_day']), num(r['plan_changes_same_day'])
        s1, s0 = num(r['solver_calls_lag_one_day']), num(r['solver_calls_same_day'])
        tex.append(f'{VARIANT_LABEL.get(v, v)} & {c1:.0f} & {c0:.0f} & '
                   f'{100*(c0-c1)/c1:+.1f}' + chr(92) + '% & '
                   f'{a1:.1f} & {a0:.1f} & {a0-a1:+.1f} & '
                   f'{n1:.1f} & {n0:.1f} & '
                   f'{s1:.1f} & {s0:.1f} ' + BS)
    tex += [r'\bottomrule', r'\end{tabular}', r'\end{table}']
    return '\n'.join(tex) + '\n'


def trigger_figure(tag: str = '') -> 'Path | None':
    """Cost and alarm exposure against the two remaining parameters."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    rows = _rows(OUT / f'grid{tag}' / 'rows.csv')
    if not rows:
        return None
    grouped: dict[tuple, list[dict]] = {}
    for r in rows:
        # the grid repeats the instance name with the parameter combination
        # appended; the parameters themselves are columns
        base = (r['variant'] or '').split('__')[0]
        grouped.setdefault((base, r['risk_margin_days'],
                            r['replan_max_interval']), []).append(r)
    med = {k: {m: float(np.median([_f(r[m]) for r in grp if _f(r[m]) is not None]))
               for m in ('total_cost', 'below_ref_days')}
           for k, grp in grouped.items()}
    # the CSV writes the parameters as text ('0.0', '3'); key on those exact
    # strings, ordered by their numeric value, so a reformatting of the column
    # cannot silently empty the plot
    by_variant: dict[str, dict[float, dict[int, dict]]] = {}
    for (v, mtxt, Ltxt), e in med.items():
        by_variant.setdefault(v, {}).setdefault(float(mtxt), {})[int(Ltxt)] = e
    variants = [v for v in VARIANT_LABEL if v in by_variant]
    margins = sorted({m for v in by_variant.values() for m in v})
    intervals = sorted({L for v in by_variant.values()
                        for cell in v.values() for L in cell})
    markers = ['o', 's', 'D', 'v', '^']

    fig, axes = plt.subplots(2, len(variants), sharex='col',
                             figsize=(4.7 * len(variants), 6.0))
    if len(variants) == 1:
        axes = axes.reshape(2, 1)
    for j, v in enumerate(variants):
        for i, (metric, ylab) in enumerate((
                ('total_cost', r'$C^{\mathrm{tot}}$'),
                ('below_ref_days', r'$A^{\mathrm{ref}}$'))):
            ax = axes[i][j]
            for k, m in enumerate(margins):
                xs, ys = [], []
                for ln in intervals:
                    e = by_variant.get(v, {}).get(m, {}).get(ln)
                    if e and e[metric] is not None:
                        xs.append(ln)
                        ys.append(e[metric])
                if not xs:
                    raise ValueError(f'no grid point for variant {v}, '
                                     f'm^risk {m}, L^per {ln}')
                ax.plot(xs, ys, marker=markers[k % len(markers)], markersize=4,
                        linewidth=1.2, label=f'$m^{{\\mathrm{{risk}}}}={m:g}$')
            if i == 0:
                ax.set_title(VARIANT_LABEL[v], fontsize=9)
            if j == 0:
                ax.set_ylabel(ylab, fontsize=9)
            ax.tick_params(labelsize=8)
            ax.grid(alpha=0.3, linewidth=0.5)
            if i == 1:
                ax.set_xlabel(r'$L^{\mathrm{per}}$ (days)', fontsize=9)
            if i == 0 and j == 0:
                ax.legend(fontsize=7, framealpha=0.9)
    fig.tight_layout()
    out = OUT / 'figures'
    out.mkdir(exist_ok=True)
    path = out / 'fig_ch6_triggers.pdf'
    fig.savefig(path, bbox_inches='tight')
    plt.close(fig)
    return path


def latex_main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description='LaTeX for the trigger study')
    ap.add_argument('--tag', default='_op', help='block-output suffix to read')
    ap.add_argument('--seeds', type=int, default=30)
    ap.add_argument('--channel-seeds', type=int, default=20)
    args = ap.parse_args(argv)
    tex = OUT / 'latex'
    tex.mkdir(exist_ok=True)
    (tex / 'tab_ch6_triggers.tex').write_text(latex_trigger_table(args.tag, args.seeds))
    (tex / 'tab_ch6_channels.tex').write_text(
        latex_channel_table(args.tag, args.channel_seeds))
    timing = latex_timing_table(args.tag, args.seeds)
    if timing:
        (tex / 'tab_ch6_timing.tex').write_text(timing)
    fig = trigger_figure(args.tag)
    print(f'wrote {tex}/tab_ch6_triggers.tex, tab_ch6_channels.tex,'
          f' tab_ch6_timing.tex' + (f', {fig}' if fig else ''))


if __name__ == '__main__':
    import sys
    if '--latex' in sys.argv:
        sys.argv.remove('--latex')
        latex_main()
    else:
        main()

