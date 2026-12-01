r"""Figures and tables for the Chapter 5 comparative study.

Every number plotted here is read from ``results/ch5_study/*.csv``, the output
of ``run_ch5_study.py``; nothing is typed in. The figures mirror the panels of
the original notebook study so that the two can be compared side by side:

* ``fig_ch5_scenarios.pdf``    - clusters and total cost, eight configurations
* ``fig_ch5_sens_i.pdf``       - |I| sweep: cost, clusters, computation time
* ``fig_ch5_sens_t.pdf``       - horizon sweep, same panels
* ``fig_ch5_sens_penalty.pdf`` - penalty level at eta+ = 2 eta-
* ``fig_ch5_sens_ratio.pdf``   - penalty asymmetry eta+/eta- at eta- = 10
* ``fig_ch5_sens_cap.pdf``     - cluster capacity

Run: python3 -m online_grouping.ch5_study_artifacts
"""
from __future__ import annotations

import csv
import statistics as st
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

RESULTS = Path('results/ch5_study')
FIGS = Path('results/figures')
STRATS = ('M1', 'M2', 'M3')
STYLE = {'M1': ('tab:blue', 'o', '-'),
         'M2': ('tab:orange', 's', '-'),
         'M3': ('tab:green', '^', '--')}


def read(name: str) -> list[dict]:
    path = RESULTS / f'{name}.csv'
    if not path.exists():
        return []
    with path.open() as fh:
        return list(csv.DictReader(fh))


def num(row: dict, key: str) -> float:
    return float(row[key])


def med(vals: list[float]) -> float:
    vals = [v for v in vals if v is not None]
    return st.median(vals) if vals else float('nan')


def groups(rows: list[dict]) -> dict[tuple, list[dict]]:
    out: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        out[(r['label'], int(r['config']), r['strategy'])].append(r)
    return out


def order(rows: list[dict]) -> list[tuple[str, int]]:
    seen: dict[tuple[str, int], int] = {}
    for r in rows:
        seen.setdefault((r['label'], int(r['config'])), int(r['config']))
    return sorted(seen, key=lambda k: k[1])


# ------------------------------------------------------------------ figures
def fig_scenarios(rows: list[dict], out: Path) -> None:
    if not rows:
        return
    g = groups(rows)
    cfgs = sorted({(int(r['config']), r['label']) for r in rows})
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), sharex=True)
    x = list(range(len(cfgs)))
    for ax, metric, ylab in ((axes[0], 'n_clusters', 'clusters $n_b$'),
                             (axes[1], 'total_cost', 'total cost (units)')):
        for j, s in enumerate(STRATS):
            c, m, _ = STYLE[s]
            xs, ms = [], []
            for i, (cid, label) in enumerate(cfgs):
                sel = g.get((label, cid, s), [])
                if not sel:
                    continue
                vals = [num(r, metric) for r in sel]
                xs.append(i + 0.22 * (j - 1))
                ms.append(med(vals))
                ax.scatter([i + 0.22 * (j - 1)] * len(vals), vals, s=4,
                           color=c, alpha=0.30, zorder=2)
            ax.plot(xs, ms, marker=m, ms=5.5, lw=1.2, color=c, label=s,
                    zorder=3)
        ax.set_xticks(x, [str(c) for c, _ in cfgs])
        ax.set_xlabel('scenario configuration')
        ax.set_ylabel(ylab)
        ax.grid(alpha=0.3, lw=0.5)
    axes[0].legend(fontsize=7, frameon=False)
    fig.tight_layout()
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / 'fig_ch5_scenarios.pdf')
    fig.savefig(out / 'fig_ch5_scenarios.png', dpi=200)
    plt.close(fig)


def _sweep_figure(rows: list[dict], xlabel: str, panels: list[tuple[str, str]],
                 out: Path, fname: str, xlog: bool = False) -> None:
    if not rows:
        return
    g = groups(rows)
    settings = order(rows)
    # capacity settings that violate the counting bound K * T >= number of
    # tasks have no feasible plan at all; they are reported in the CSV and
    # left out of the figure
    rows = [r for r in rows if int(r.get('capacity_feasible', 1)) == 1]
    g = groups(rows)
    settings = order(rows)
    xs = [float(lbl.split('=')[1]) for lbl, _ in settings]
    fig, axes = plt.subplots(1, len(panels), figsize=(2.45 * len(panels), 2.4),
                             sharex=True)
    if len(panels) == 1:
        axes = [axes]
    for ax, (metric, ylab) in zip(axes, panels):
        for s in STRATS:
            c, m, ls = STYLE[s]
            ys = [med([num(r, metric) for r in g.get((lbl, cid, s), [])])
                  for lbl, cid in settings]
            ax.plot(xs, ys, ls, marker=m, ms=4, lw=1.1, color=c, label=s)
        if metric in ('total_cost', 'n_clusters'):
            ref = [med([num(r, 'setup_cost_before')
                        for r in g.get((lbl, cid, 'M1'), [])])
                   for lbl, cid in settings]
            ax.plot(xs, ref, ls=':', lw=1.0, color='0.35',
                    label='ungrouped reference')
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylab)
        ax.grid(alpha=0.3, lw=0.5)
        if xlog:
            ax.set_xscale('log')
    axes[0].legend(fontsize=6.5, frameon=False)
    fig.tight_layout()
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / fname)
    fig.savefig(out / fname.replace('.pdf', '.png'), dpi=200)
    plt.close(fig)


def fig_size(rows: list[dict], out: Path) -> None:
    _sweep_figure(rows, '$|\\mathcal{I}|$',
                  [('total_cost', 'total cost'), ('n_clusters', 'clusters'),
                   ('seconds', 'time (s)')], out, 'fig_ch5_sens_i.pdf')


def fig_horizon(rows: list[dict], out: Path) -> None:
    _sweep_figure(rows, '$T$ (days)',
                  [('total_cost', 'total cost'), ('n_clusters', 'clusters'),
                   ('seconds', 'time (s)')], out, 'fig_ch5_sens_t.pdf')


def fig_penalty(rows: list[dict], out: Path) -> None:
    _sweep_figure(rows, '$\\eta^-$ ($\\eta^+=2\\eta^-$)',
                  [('total_cost', 'total cost'), ('n_clusters', 'clusters'),
                   ('pct_unmoved', r'unchanged (\%)')],
                  out, 'fig_ch5_sens_penalty.pdf')


def fig_ratio(rows: list[dict], out: Path) -> None:
    _sweep_figure(rows, '$\\eta^+/\\eta^-$ ($\\eta^-=10$)',
                  [('pct_delayed', r'delayed (\%)'),
                   ('n_clusters', 'clusters'),
                   ('total_cost', 'total cost')],
                  out, 'fig_ch5_sens_ratio.pdf')


def fig_capacity(rows: list[dict], out: Path) -> None:
    _sweep_figure(rows, '$K^{\\mathrm{clus}}$',
                  [('n_clusters', 'clusters'), ('total_cost', 'total cost'),
                   ('avg_abs_shift', 'mean |shift| (days)')],
                  out, 'fig_ch5_sens_cap.pdf')


# ------------------------------------------------------------------ tables
def tab_scenarios(rows: list[dict], out: Path) -> None:
    if not rows:
        return
    g = groups(rows)
    cfgs = sorted({(int(r['config']), r['label']) for r in rows})
    lines = [r'\begin{table}[ht]', r'\centering',
             r'\caption{Comparative grouping study reproduced by the thesis '
             r'code: median over the seeds of clusters $n_b$, total cost '
             r'$C^{\mathrm{tot}}$, and the share of tasks left at their '
             r'reference date. Not yet included in the thesis text.}',
             r'\label{tab:ch5-study}', r'\small',
             r'\begin{tabular}{@{}l' + r'rrr' * 3 + r'@{}}',
             r'\toprule',
             r'& \multicolumn{3}{c}{clusters $n_b$} & '
             r'\multicolumn{3}{c}{total cost} & '
             r'\multicolumn{3}{c}{unchanged (\%)} \\',
             r'config & M1 & M2 & M3 & M1 & M2 & M3 & M1 & M2 & M3 \\',
             r'\midrule']
    for cid, label in cfgs:
        cells = [str(cid)]
        for metric in ('n_clusters', 'total_cost', 'pct_unmoved'):
            for s in STRATS:
                sel = g.get((label, cid, s), [])
                v = med([num(r, metric) for r in sel])
                cells.append(f'{v:.0f}' if metric != 'pct_unmoved'
                             else f'{v:.1f}')
        lines.append(' & '.join(cells) + r' \\')
    lines += [r'\end{tabular}', r'\end{table}']
    out.mkdir(parents=True, exist_ok=True)
    (out / 'tab_ch5_study.tex').write_text('\n'.join(lines) + '\n')


# ------------------------------------------------------------------ summary
SUMMARY_METRICS = ('n_input', 'n_tasks', 'n_outstanding', 'n_clusters', 'setup_cost',
                   'penalty_cost', 'total_cost', 'pct_unmoved', 'pct_advanced',
                   'pct_delayed', 'avg_abs_shift', 'max_abs_shift',
                   'avg_advance', 'avg_delay', 'n_windows', 'n_deferred',
                   'n_windows_fallback', 'n_windows_time_limit', 'seconds',
                   'leakage_before', 'leakage_after', 'leakage_before_prop',
                   'leakage_after_prop', 'setup_cost_before')


def write_summary() -> None:
    """One row per (experiment, setting, strategy): the median over seeds of
    every reported metric, plus the cluster reduction. This is the file the
    analysis text quotes from."""
    rows_out = []
    for exp in ('scenario', 'size', 'horizon', 'penalty', 'ratio', 'capacity'):
        rows = read(exp)
        if not rows:
            continue
        g = groups(rows)
        for lbl, cid in order(rows):
            for s in STRATS:
                sel = g.get((lbl, cid, s), [])
                if not sel:
                    continue
                row = dict(experiment=exp, label=lbl, config=cid, strategy=s,
                           n_seeds=len(sel))
                for k in SUMMARY_METRICS:
                    row[f'median_{k}'] = round(med([num(r, k) for r in sel]), 4)
                n_in = med([num(r, 'n_tasks') + num(r, 'n_outstanding')
                            for r in sel])
                row['median_n_input'] = round(n_in, 4)
                row['cluster_reduction_pct'] = round(
                    100.0 * (1.0 - row['median_n_clusters'] / n_in), 2) \
                    if n_in else ''
                row['cost_vs_ungrouped_pct'] = round(
                    100.0 * row['median_total_cost']
                    / row['median_setup_cost_before'], 2) \
                    if row['median_setup_cost_before'] else ''
                row['seeds_with_fallback'] = sum(
                    1 for r in sel if int(r['n_windows_fallback']) > 0)
                row['seeds_with_time_limit'] = sum(
                    1 for r in sel if int(r['n_windows_time_limit']) > 0)
                row['seeds_with_outstanding'] = sum(
                    1 for r in sel if int(r['n_outstanding']) > 0)
                rows_out.append(row)
    path = RESULTS / 'summary_by_setting.csv'
    with path.open('w', newline='') as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows_out[0]))
        wr.writeheader()
        wr.writerows(rows_out)
    print(f'summary table written: {path} ({len(rows_out)} rows)')


# ------------------------------------------------------------------ printing
def print_prose_values() -> None:
    scen = read('scenario')
    g = groups(scen)
    print('--- scenario comparison (median over seeds) ---')
    for cid, label in sorted({(int(r['config']), r['label']) for r in scen}):
        line = [f'config {cid} ({label})']
        for s in STRATS:
            sel = g.get((label, cid, s), [])
            if not sel:
                continue
            line.append(f"{s}: n={med([num(r, 'n_tasks') for r in sel]):.0f} "
                        f"nb={med([num(r, 'n_clusters') for r in sel]):.0f} "
                        f"cost={med([num(r, 'total_cost') for r in sel]):.0f} "
                        f"setup={med([num(r, 'setup_cost') for r in sel]):.0f} "
                        f"pen={med([num(r, 'penalty_cost') for r in sel]):.0f} "
                        f"unmoved={med([num(r, 'pct_unmoved') for r in sel]):.1f}% "
                        f"shift={med([num(r, 'avg_abs_shift') for r in sel]):.2f}")
        print('  ' + ' | '.join(line))
    for exp, key, unit in (('size', '|I|', ''), ('horizon', 'T', ''),
                           ('penalty', 'eta-', ''), ('ratio', 'ratio', ''),
                           ('capacity', 'K', '')):
        rows = read(exp)
        if not rows:
            continue
        g = groups(rows)
        print(f'--- {exp} sweep (medians) ---')
        for lbl, cid in order(rows):
            cells = [lbl]
            for s in STRATS:
                sel = g.get((lbl, cid, s), [])
                if sel:
                    cells.append(f'{s}: cost '
                                 f'{med([num(r, "total_cost") for r in sel]):.0f} '
                                 f'nb {med([num(r, "n_clusters") for r in sel]):.0f} '
                                 f't {med([num(r, "seconds") for r in sel]):.2f}s')
            print('  ' + ' | '.join(cells))
        # leakage consistency: the constant-rate form must not change
        rows2 = [r for r in rows if r['strategy'] == 'M2']
        if rows2:
            same = sum(1 for r in rows2
                       if abs(num(r, 'leakage_before') - num(r, 'leakage_after'))
                       < 1e-6)
            rel = [100.0 * (num(r, 'leakage_after_prop')
                            / num(r, 'leakage_before_prop') - 1.0)
                   for r in rows2]
            print(f'  constant-rate leakage unchanged by grouping in '
                  f'{same}/{len(rows2)} M2 rows; proportional-form change '
                  f'median {med(rel):.2f}%')
    # solver bookkeeping
    for exp in ('scenario', 'size', 'horizon', 'penalty', 'ratio', 'capacity'):
        rows = read(exp)
        if not rows:
            continue
        tl = sum(1 for r in rows if int(r['n_windows_time_limit']) > 0)
        fb = sum(1 for r in rows if int(r['n_windows_fallback']) > 0)
        out = sum(1 for r in rows if int(r['n_outstanding']) > 0)
        print(f'{exp}: {len(rows)} rows, {tl} with a time-limited window, '
              f'{fb} with a fallback window, {out} with an unserved task')


def main() -> None:
    FIGS.mkdir(parents=True, exist_ok=True)
    scen = read('scenario')
    fig_scenarios(scen, FIGS)
    tab_scenarios(scen, RESULTS)
    fig_size(read('size'), FIGS)
    fig_horizon(read('horizon'), FIGS)
    fig_penalty(read('penalty'), FIGS)
    fig_ratio(read('ratio'), FIGS)
    fig_capacity(read('capacity'), FIGS)
    write_summary()
    print(f'figures written to {FIGS}')
    print_prose_values()


if __name__ == '__main__':
    main()
