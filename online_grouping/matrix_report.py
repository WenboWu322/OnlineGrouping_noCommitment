"""The two-policy evaluation matrix: kept, and no longer quoted by the chapter.

Chapter 6 reports the proposed procedure on its own (:mod:`online_grouping.method_study`).  The comparison against the reactive
reference is still a result worth having, so the arms and this reduction of
them stay in the repository; rerun ``--results results/main_op2`` to reproduce
the table and figure that the chapter used to carry.

The chapter compares the proposed procedure with the reference an operator runs
today: a task is opened when the reported pressure reaches the alarm, and each
task then travels on its own.  Those are the arms ``S5_proposed`` and
``S1_reactive`` of :mod:`online_grouping.experiment`.  This module reads the
committed runs of the operating point, reduces them to the means the chapter
quotes, and writes the two artefacts the chapter includes:

    Thesis/tables/tab_ch6_matrix.tex    one row per measure, two columns per instance
    Thesis/figures/fig_ch6_matrix.pdf   interventions, cost and exposure side by side

It also prints, at the end, the figures the running text refers to, so that a
sentence about a percentage cannot drift away from the data it came from.

    python -m online_grouping.matrix_report --results results/main_op2 \
        --tables ../thesis-overleaf/Thesis/tables \
        --figures ../thesis-overleaf/Thesis/figures
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

# The two arms the chapter reports.  R is what a reactive policy does with no
# forecast at all; P is the procedure of Sections 6.3 to 6.6.
POLICIES = ('S1_reactive', 'S5_proposed')
POLICY_NAME = {'S1_reactive': 'R', 'S5_proposed': 'P'}
POLICY_WHICH = {
    'S1_reactive': 'the reactive reference R',
    'S5_proposed': 'the proposed procedure P',
}

VARIANTS = ('A_low_uniform', 'B_low_cluster', 'C_high_uniform', 'D_high_cluster')
INSTANCE = {
    'A_low_uniform': ('A', 'low leak-rate density, spread need'),
    'B_low_cluster': ('B', 'low leak-rate density, concentrated need'),
    'C_high_uniform': ('C', 'high leak-rate density, spread need'),
    'D_high_cluster': ('D', 'high leak-rate density, concentrated need'),
}

# symbol, key, digits, what the chapter calls it
# ``interventions`` counts the refilling tasks served, one per PMEC that came
# round again; ``dispatches`` counts the mobilisations that carried them, which
# is the $n_b$ of Chapter 5.  The two coincide for R, where every task travels
# on its own, and separate for P, where they do not.
MEASURES = (
    (r'$C^{\mathrm{tot}}$', 'total_cost', 0, 'total cost'),
    (r'$n^{\mathrm{srv}}$', 'interventions', 1, 'refilling tasks served'),
    (r'$n_b$', 'dispatches', 1, 'mobilisations'),
    (r'$n^{\mathrm{srv}}/n_b$', 'tasks_per_dispatch', 2, 'consolidation ratio'),
    (r'$\Phi^{\mathrm{pen}}$', 'shift_penalty', 0, 'shift penalty'),
    (r'$A^{\mathrm{ref}}$', 'below_ref_days', 1, r'days below the alarm'),
    (r'$A^{\mathrm{floor}}$', 'below_min_days', 2, r'days below the floor'),
    (r'$N^{\mathrm{chg}}$', 'plan_changes', 1, 'changed plan dates'),
)


# Not reported in the table, but quoted once in the text.
EXTRA = ((r'$N^{\mathrm{slv}}$', 'solver_calls', 1, 'window problems solved'),)


def read_rows(path: Path) -> list[dict]:
    with path.open() as fh:
        return [{k: _num(v) for k, v in r.items()} for r in csv.DictReader(fh)]


def _num(v):
    if v in (None, '', 'None', 'nan'):
        return None
    try:
        return float(v)
    except ValueError:
        return v


def means(rows: list[dict]) -> dict:
    """(variant, policy, key) -> mean over the seeds of the committed runs."""
    acc: dict = defaultdict(list)
    for r in rows:
        if r['policy'] not in POLICIES:
            continue
        for _, key, _, _ in MEASURES + EXTRA:
            v = r.get(key)
            if isinstance(v, (int, float)):
                acc[(r['variant'], r['policy'], key)].append(v)
    return {k: float(np.mean(v)) for k, v in acc.items()}


def seeds(rows: list[dict]) -> int:
    return max(len({r['seed'] for r in rows if r['variant'] == v and r['policy'] == p})
               for v in VARIANTS for p in POLICIES)


def fmt(value: float, digits: int) -> str:
    return f'{value:.{digits}f}'


def table(m: dict, n_seeds: int) -> str:
    cols = 'l ' + ' '.join('rr' for _ in VARIANTS)
    head = [r'\begin{table}[tp]', r'\centering',
            r'\caption{Cost, consolidation and exposure, mean over the %d seeds'
            r' of every instance and policy. $C^{\mathrm{tot}}$ is the total'
            r' cost of the run, $n^{\mathrm{srv}}$ the refilling tasks served,'
            r' $n_b$ the mobilisations that carried them, and their ratio,'
            r' $\Phi^{\mathrm{pen}}$ the shift penalty evaluated against the'
            r' realized alarm dates, $A^{\mathrm{ref}}$ and $A^{\mathrm{floor}}$'
            r' the \ac{PMEC}-days below the refilling alarm and below the'
            r' pressure floor, and $N^{\mathrm{chg}}$ the plan dates changed'
            r' after they had been announced. R reacts to the alarm without a'
            r' forecast and sends a crew to one task at a time; P is the'
            r' procedure of this chapter. The instances A to~D are described in'
            r' \S\ref{subsec:unc-instances}.}' % n_seeds,
            r'\label{tab:ch6-matrix}',
            r'\footnotesize',
            r'\begin{tabular}{@{}%s@{}}' % cols,
            r'\toprule',
            r' & ' + r' & '.join(r'\multicolumn{2}{c}{%s}' % INSTANCE[v][0]
                                 for v in VARIANTS) + r' \\',
            r'\cmidrule(lr){' + r'} \cmidrule(lr){'.join(
                '%d-%d' % (2 * i + 2, 2 * i + 3) for i in range(len(VARIANTS))) + r'}',
            r'Measure & ' + ' & '.join(
                ' & '.join(POLICY_NAME[p] for p in POLICIES)
                for _ in VARIANTS) + r' \\',
            r'\midrule']
    body = []
    for sym, key, digits, name in MEASURES:
        cells = []
        for v in VARIANTS:
            cells += [fmt(m[(v, p, key)], digits) for p in POLICIES]
        body.append(r'%s & %s \\' % (sym + ' ' + name, r' & '.join(cells)))
    tail = [r'\bottomrule', r'\end{tabular}', r'\end{table}']
    return '\n'.join(head + body + tail) + '\n'


def figure(m: dict, out: Path) -> None:
    panels = (('dispatches', 'mobilisations $n_b$', 1),
              ('total_cost', 'total cost $C^{\\mathrm{tot}}$', 0),
              ('below_ref_days', 'PMEC-days below the alarm $A^{\\mathrm{ref}}$', 1))
    colors = {'S1_reactive': '0.62', 'S5_proposed': '0.20'}
    x = np.arange(len(VARIANTS))
    width, gap = 0.34, 0.04
    fig, axes = plt.subplots(1, len(panels), figsize=(11.0, 2.9))
    for ax, (key, label, _) in zip(axes, panels):
        for k, p in enumerate(POLICIES):
            vals = [m[(v, p, key)] for v in VARIANTS]
            off = (k - 0.5) * (width + gap)
            ax.bar(x + off, vals, width, color=colors[p],
                   label={'S1_reactive': 'R, reactive reference', 'S5_proposed': 'P, proposed procedure'}[p], zorder=3)
        ax.set_xticks(x)
        ax.set_xticklabels([INSTANCE[v][0] for v in VARIANTS])
        ax.set_ylabel(label, fontsize=8)
        ax.tick_params(labelsize=8)
        ax.grid(axis='y', color='0.85', linewidth=0.6, zorder=0)
        for spine in ('top', 'right'):
            ax.spines[spine].set_visible(False)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='lower center', ncol=2, frameon=False,
               fontsize=8, bbox_to_anchor=(0.5, -0.05))
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(out, bbox_inches='tight')
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--results', default='results/main_op2')
    ap.add_argument('--tables', default='../thesis-overleaf/Thesis/tables')
    ap.add_argument('--figures', default='../thesis-overleaf/Thesis/figures')
    args = ap.parse_args()

    rows = read_rows(Path(args.results) / 'rows.csv')
    m = means(rows)
    n_seeds = seeds(rows)

    tables, figures = Path(args.tables), Path(args.figures)
    tables.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    (tables / 'tab_ch6_matrix.tex').write_text(table(m, n_seeds))
    figure(m, figures / 'fig_ch6_matrix.pdf')

    print(f'means over {n_seeds} seeds, from {args.results}/rows.csv')
    print()
    print(f"{'instance':<28}" + ''.join(f'{POLICY_NAME[p] + " " + k:<14}'
                                        for p in POLICIES
                                        for _, k, _, _ in MEASURES))
    for v in VARIANTS:
        line = f'{INSTANCE[v][0] + " " + INSTANCE[v][1]:<28}'
        for _, key, digits, _ in MEASURES:
            for p in POLICIES:
                line += f'{m[(v, p, key)]:<{14}.{digits}f}'
        print(line)
    print()
    print('values quoted in the running text:')
    for v in VARIANTS:
        c = {p: m[(v, p, 'total_cost')] for p in POLICIES}
        b = {p: m[(v, p, 'dispatches')] for p in POLICIES}
        a = {p: m[(v, p, 'below_ref_days')] for p in POLICIES}
        s = {p: m[(v, p, 'shift_penalty')] for p in POLICIES}
        g = {p: m[(v, p, 'plan_changes')] for p in POLICIES}
        print(f'  {INSTANCE[v][0]}: cost {c["S1_reactive"]:.0f} -> '
              f'{c["S5_proposed"]:.0f} '
              f'({100 * (1 - c["S5_proposed"] / c["S1_reactive"]):.0f}% lower), '
              f'mobilisations {b["S1_reactive"]:.1f} -> {b["S5_proposed"]:.1f} '
              f'({b["S1_reactive"] / b["S5_proposed"]:.1f} times fewer), '
              f'ratio {m[(v, "S5_proposed", "tasks_per_dispatch")]:.1f}, '
              f'tasks served {m[(v, "S1_reactive", "interventions")]:.1f} and '
              f'{m[(v, "S5_proposed", "interventions")]:.1f}, '
              f'shift penalty {s["S1_reactive"]:.0f} -> {s["S5_proposed"]:.0f}, '
              f'asset-days below alarm {a["S1_reactive"]:.1f} -> '
              f'{a["S5_proposed"]:.1f}, changed dates 0 -> {g["S5_proposed"]:.1f}, '
              f'floor days {m[(v, "S1_reactive", "below_min_days")]:.2f} and '
              f'{m[(v, "S5_proposed", "below_min_days")]:.2f}, '
              f'solves per run {m[(v, "S5_proposed", "solver_calls")]:.1f}')


if __name__ == '__main__':
    main()
