"""Figures and tables for the chapter "TASK SCHEDULING PROBLEM".

Everything plotted and tabulated here is read from the CSV files written by
``run_ch4_experiments.py`` (``results/ch4/{main,scale,sensitivity}.csv``); no
number is entered by hand.  Run

    python -m online_grouping.ch4_artifacts --results results/ch4 \
        --out-figures results/figures --out-tables results/tables

after the experiments.  The script also prints the values the running text
quotes, so the prose cannot drift from the data.
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from online_grouping.ch4 import SchedParams, make_instance

PARAMS = SchedParams()

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

SERIES = (('milp', 'capped', 'o', '-', 'optimised'),
          ('milp', 'no_cap', 'd', '-', 'no allowance'),
          ('condition_based', None, 's', '--', 'condition-based'),
          ('preventive', None, '^', ':', 'fixed calendar'))


def load(results: Path) -> dict[str, list[dict]]:
    out = {}
    for name in ('main', 'scale', 'leakfloor', 'sensitivity'):
        path = results / f'{name}.csv'
        if path.exists():
            with path.open() as fh:
                out[name] = list(csv.DictReader(fh))
    return out


def f(row: dict, key: str) -> float | None:
    v = row.get(key, '')
    return None if v in ('', None) else float(v)


def med(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return None if not xs else float(np.median(xs))


def rng(xs: list[float]) -> str:
    xs = [x for x in xs if x is not None]
    if not xs:
        return '--'
    lo, hi = min(xs), max(xs)
    return f'{lo:g}' if hi - lo < 1e-9 else f'{lo:g}--{hi:g}'


def group(rows: list[dict], *keys: str) -> dict[tuple, list[dict]]:
    out: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        out[tuple(r[k] for k in keys)].append(r)
    return out


def cells(rows: list[dict]) -> tuple[list[int], list[int]]:
    Is = sorted({int(r['I']) for r in rows})
    Ts = sorted({int(r['T']) for r in rows})
    return Is, Ts


# ----------------------------------------------------------------- figures

def fig_cost_leak(data: dict, out: Path) -> None:
    rows = data['main']
    Is, Ts = cells(rows)
    for what, key, cap in (('cost', 'cost', False), ('leakage (kg)', 'leakage_kg', True)):
        fig, axes = plt.subplots(1, len(Ts), figsize=(3.1 * len(Ts), 2.5),
                                 sharey=True)
        if len(Ts) == 1:
            axes = [axes]
        for ax, T in zip(axes, Ts):
            for pol, var, m, ls, lab in SERIES:
                ys = []
                for I in Is:
                    sel = [r for r in rows if int(r['I']) == I and int(r['T']) == T
                           and r['policy'] == pol
                           and (var is None or r['variant'] == var)]
                    ys.append(med([f(r, key) for r in sel]))
                ax.plot(Is, ys, ls, marker=m, ms=4, lw=1.1, label=lab)
            if cap:
                ax.plot(Is, [2.5 * I * T / 30 for I in Is], color='0.35',
                        lw=1.0, ls=(0, (4, 2)), label='allowance')
            ax.set_xlabel(r'$|I|$')
            ax.set_title(r'$|T| = %d$' % T)
            ax.grid(alpha=0.3, lw=0.5)
        axes[0].set_ylabel(what)
        axes[0].legend(fontsize=7, framealpha=0.9)
        fig.tight_layout()
        name = 'fig_ch4_cost.pdf' if not cap else 'fig_ch4_leak.pdf'
        fig.savefig(out / name)
        plt.close(fig)


def fig_scale(data: dict, out: Path) -> None:
    rows = data.get('scale', [])
    if not rows:
        return
    rows = sorted(rows, key=lambda r: (int(r['T']), int(r['I'])))
    labels = [f"{r['I']}&{r['T']}" for r in rows]
    x = np.arange(len(rows))
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(7.0, 2.5))
    ax.bar(x, [f(r, 'seconds') or 0 for r in rows], color='0.55')
    ax.set_yscale('log')
    ax.set_ylabel('solve time (s)')
    ax.set_xlabel(r'$|I|,|T|$')
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=7)
    ax.axhline(300, color='C3', lw=1.0, ls='--', label='time limit')
    ax.grid(alpha=0.3, lw=0.5, axis='y')
    ax.legend(fontsize=7)
    gaps = [100 * (f(r, 'gap') or 0.0) for r in rows]
    ok = [r['status'] not in ('2', '3', 'infeasible') for r in rows]
    ax2.plot(x, gaps, marker='o', ms=4, lw=1.1,
             color='C0', label='final gap')
    ax2.axhline(0.1, color='C3', lw=1.0, ls='--', label='1% gap')
    ax2.set_yscale('symlog')
    ax2.set_ylabel('relative gap (%)')
    ax2.set_xlabel(r'$|I|,|T|$')
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=7)
    ax2.grid(alpha=0.3, lw=0.5)
    ax2.legend(fontsize=7)
    for xi, r, g in zip(x, rows, gaps):
        if g > 0.1:
            ax2.annotate('time limit', (xi, g), fontsize=6, xytext=(0, 6),
                         textcoords='offset points', ha='center', color='0.3')
    fig.tight_layout()
    fig.savefig(out / 'fig_ch4_scale.pdf')
    plt.close(fig)


def _variant(rows: list[dict], **kw) -> list[dict]:
    """Capped MILP rows of one sensitivity variant, one per seed.

    Several variants coincide with the base parameters, so the same cell can
    appear under more than one name; the dedupe by seed keeps one row each.
    """
    out = [r for r in rows if r['policy'] == 'milp' and r['variant'] == 'capped']
    for k, v in kw.items():
        out = [r for r in out
               if r.get(k, '') not in ('', 'none', None)
               and float(r[k]) == float(v)]
    uniq: dict[str, dict] = {}
    for r in out:
        uniq.setdefault(r['seed'], r)
    return list(uniq.values())


# the parameter table values, spelled out so that a variant never silently
# inherits a neighbour's setting
BASEVAR = dict(q_multiplier=1.0, c_re=100.0, rho_bar_gr=3.0, rho_bar_re=5.0,
               H=15, r_hist_bar=2, omega=3.6)

# (label, overrides of BASEVAR)
VARIANTS = [
    ('base', {}),
    ('allowance halved', dict(q_multiplier=0.5)),
    ('allowance doubled', dict(q_multiplier=2.0)),
    ('allowance fourfold', dict(q_multiplier=4.0)),
    (r'$c^{RE}=30$', dict(c_re=30.0)),
    (r'$c^{RE}=300$', dict(c_re=300.0)),
    (r'crews $\times 2$', dict(rho_bar_gr=6.0, rho_bar_re=9.0)),
    (r'crews $\times 3$', dict(rho_bar_gr=9.0, rho_bar_re=13.5)),
    (r'$\bar{\rho}^{RE}=4.5$', dict(rho_bar_re=4.5)),
    (r'$H=30$', dict(H=30)),
    (r'$\bar{r}^{\mathrm{hist}}=1$', dict(r_hist_bar=1)),
    (r'$\bar{r}^{\mathrm{hist}}=3$', dict(r_hist_bar=3)),
    (r'$\Omega=0.5$~bar', dict(omega=0.5)),
]


def _variant_rows(rows: list[dict], label: str) -> list[dict]:
    for name, over in VARIANTS:
        if name == label:
            return _variant(rows, **{**BASEVAR, **over})
    raise KeyError(label)


def fig_sensitivity(data: dict, out: Path) -> None:
    rows = data.get('sensitivity', [])
    if not rows:
        return
    q_rows = [r for r in rows if r['q_multiplier'] != 'none']
    qvals = sorted({float(r['q_multiplier']) for r in q_rows})
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(7.0, 2.5))
    for key, style in (('cost', ('C0', 'o', '-')), ('leakage_kg', ('C1', 's', '--'))):
        c, m, ls = style
        ys = [med([f(r, key) for r in rows
                   if r['q_multiplier'] != 'none'
                   and float(r['q_multiplier']) == v
                   and r['policy'] == 'milp' and r['variant'] == 'capped'])
              for v in qvals]
        ax.plot(qvals, ys, ls, marker=m, ms=4, lw=1.1, color=c,
                label={'cost': 'cost', 'leakage_kg': 'leakage (kg)'}[key])
    caps = [med([f(r, 'cap_kg') for r in rows if r['q_multiplier'] != 'none'
                 and float(r['q_multiplier']) == v]) for v in qvals]
    ax.plot(qvals, caps, color='0.35', lw=1.0, ls=(0, (4, 2)), label='allowance')
    ax.set_xlabel(r'$\bar{q}$ multiplier')
    ax.grid(alpha=0.3, lw=0.5)
    ax.legend(fontsize=7)
    ax2.axhline(0, color='0.6', lw=0.6)
    labels, deltas, costs = [], [], []
    base = med([f(r, 'cost') for r in _variant_rows(rows, 'base')])
    for name, over in VARIANTS:
        if name == 'base':
            continue
        sel = _variant_rows(rows, name)
        v = med([f(r, 'cost') for r in sel])
        if v is None or base is None:
            continue
        labels.append(name.replace('$', ''))
        deltas.append(v - base)
        costs.append(v)
    y = np.arange(len(labels))
    order = sorted(range(len(labels)), key=lambda i: deltas[i])
    labels = [labels[i] for i in order]
    deltas = [deltas[i] for i in order]
    costs = [costs[i] for i in order]
    ax2.barh(y, deltas, color='0.55', height=0.6)
    ax2.set_yticks(y)
    ax2.set_yticklabels(labels, fontsize=7)
    ax2.set_xlabel('cost relative to the base plan')
    ax2.grid(alpha=0.3, lw=0.5, axis='x')
    for yi, d, c in zip(y, deltas, costs):
        ax2.annotate(f'{c:g}', (d, yi), fontsize=6, xytext=(3, 0),
                     textcoords='offset points', va='center', color='0.3')
    fig.tight_layout()
    fig.savefig(out / 'fig_ch4_sensitivity.pdf')
    plt.close(fig)


# ------------------------------------------------------------------ tables

def _cell_fmt(vals: list[float], dec: int = 1) -> str:
    vals = [v for v in vals if v is not None]
    if not vals:
        return '--'
    m = float(np.median(vals))
    lo, hi = min(vals), max(vals)
    txt = f'{m:.{dec}f}'
    if len(vals) > 1 and hi - lo > 10 ** (-dec) / 2:
        txt += rf' ({lo:.{dec}f}--{hi:.{dec}f})'
    return txt


def _med_fmt(vals: list[float], dec: int = 1) -> str:
    """Median only; the spread across draws is quoted in the prose."""
    m = med(vals)
    return '--' if m is None else f'{m:.{dec}f}'


def table_main(rows: list[dict], out: Path) -> list[str]:
    Is, Ts = cells(rows)
    lines = [r'\begin{table}[ht]', r'\centering',
             r'\caption{Median cost and leaked mass over the '
             r'initial-pressure draws: the optimised plan with the allowance '
             r'$\bar{q}$ and without it, the \ac{CBM} rule and the '
             r'fixed-calendar policy. A $\dagger$ marks a cell where a '
             r'replicate hit the solve limit, so its optimised cost is the '
             r'best value found and not a proven optimum; a dash marks a cell '
             r'where no plan meets the allowance.}',
             r'\label{tab:ch4-main}',
             r'\small',
             r'\begin{tabular}{@{}ccrrrrrr@{}}',
             r'\toprule',
             r'$|I|$ & $|T|$ & optimised & free & condition & calendar '
             r'& allowance & optimised \\',
             r' & & cost & cost & cost & cost & $\bar{q}$ (kg) & leak (kg) \\',
             r'\midrule']
    quoted = []
    for T in Ts:
        for I in Is:
            def sel(pol, var=None):
                return [r for r in rows if int(r['I']) == I and int(r['T']) == T
                        and r['policy'] == pol
                        and (var is None or r['variant'] == var)]
            mc = sel('milp', 'capped')
            lim = any(c == '1' for r in mc for c in r['status'].split('+'))
            worst = max((f(r, 'gap') or 0.0) for r in mc) if mc else 0.0
            fu = sel('milp', 'no_cap')
            cb = sel('condition_based')
            pr = sel('preventive')
            star = r'\,$\dagger$' if lim else ''
            lines.append(' & '.join([
                str(I), str(T),
                _med_fmt([f(r, 'cost') for r in mc], 0) + star,
                _med_fmt([f(r, 'cost') for r in fu], 0),
                _med_fmt([f(r, 'cost') for r in cb], 0),
                _med_fmt([f(r, 'cost') for r in pr], 0),
                _med_fmt([f(r, 'cap_kg') for r in mc], 1),
                _med_fmt([f(r, 'leakage_kg') for r in mc], 1)]) + r' \\')
            if worst > 0:
                print(f'  |I|={I} |T|={T}: time-limited, worst gap '
                      f'{100 * worst:.2f}%')
            if len(mc) == len(cb) == len(fu):
                quoted.append((I, T,
                               med([f(r, 'cost') for r in mc]),
                               med([f(r, 'cost') for r in fu]),
                               med([f(r, 'cost') for r in cb]),
                               med([f(r, 'leakage_kg') for r in mc]),
                               med([f(r, 'leakage_kg') for r in cb])))
        lines.append(r'\addlinespace')
    lines += [r'\end{tabular}', r'\end{table}']
    (out / 'tab_ch4_main.tex').write_text('\n'.join(lines) + '\n')
    print('quoted values, Table tab:ch4-main (|I|, |T|, opt, free, CBM, '
          'leak opt, leak CBM):')
    for q in quoted:
        print('  ' + ' '.join('--' if v is None else f'{v:g}' for v in q))
    return quoted


def table_scale(rows: list[dict], out: Path) -> None:
    rows = sorted(rows, key=lambda r: (int(r['T']), int(r['I'])))
    lines = [r'\begin{table}[ht]', r'\centering',
             r'\caption{The monolithic scheduling model on larger instances: '
             r'size, solve time under a 300~s limit, final relative gap and '
             r'best cost found.}',
             r'\label{tab:ch4-scale}',
             r'\small',
             r'\begin{tabular}{@{}rrrrrrr@{}}',
             r'\toprule',
             r'$|I|$ & $|T|$ & rows & binary vars & time (s) & gap (\%) & cost \\',
             r'\midrule']
    from online_grouping.ch4 import SchedParams, build_model, make_instance
    for r in rows:
        gap = f(r, 'gap')
        m = build_model(make_instance(int(r['seed']), int(r['I']), int(r['T'])),
                        SchedParams())
        lines.append(' & '.join([
            r['I'], r['T'],
            str(m.n_rows), str(m.n_cols),
            f"{f(r, 'seconds'):.0f}",
            '--' if gap is None else f'{100 * gap:.2f}',
            _cell_fmt([f(r, 'cost')], 0)]) + r' \\')
    lines += [r'\end{tabular}', r'\end{table}']
    (out / 'tab_ch4_scale.tex').write_text('\n'.join(lines) + '\n')


def table_sensitivity(rows: list[dict], out: Path) -> None:
    lines = [r'\begin{table}[ht]', r'\centering',
             r'\caption{What the modelling choices do, on $|I|=6$, $|T|=45$',
             r'(median of two initial-pressure draws). The base row is the',
             r'parameter table of Table~\ref{tab:parameters}.}',
             r'\label{tab:ch4-sensitivity}',
             r'\small',
             r'\begin{tabular}{@{}lrrrrr@{}}',
             r'\toprule',
             r'variant & allowance & cost & leak (kg) & GR & RE \\',
             r' & (kg) & & & & \\',
             r'\midrule']
    for label, over in VARIANTS:
        s = _variant_rows(rows, label)
        if not s:
            continue
        if all('2' in r['status'].split('+') for r in s):
            lines.append(label + r' & ' + _med_fmt([f(r, 'cap_kg') for r in s], 2)
                         + r' & \multicolumn{4}{c}{no plan meets the allowance} \\')
            continue
        lines.append(' & '.join([
            label,
            _med_fmt([f(r, 'cap_kg') for r in s], 2),
            _med_fmt([f(r, 'cost') for r in s], 0),
            _med_fmt([f(r, 'leakage_kg') for r in s], 2),
            _med_fmt([f(r, 'n_gr') for r in s], 0),
            _med_fmt([f(r, 'n_re') for r in s], 0)]) + r' \\')
    lines += [r'\end{tabular}', r'\end{table}']
    (out / 'tab_ch4_sensitivity.tex').write_text('\n'.join(lines) + '\n')
    print('quoted values, Table tab:ch4-sensitivity:')
    for label, over in VARIANTS:
        s = _variant_rows(rows, label)
        if not s:
            continue
        costs = [f(r, 'cost') for r in s]
        if all(c is None for c in costs):
            print(f'  {label}: no plan meets the allowance '
                  f'(cap {med([f(r, "cap_kg") for r in s]):.2f} kg)')
            continue
        print(f'  {label}: cost {med(costs):g}, '
              f'leak {med([f(r, "leakage_kg") for r in s]):.2f}, '
              f'cap {med([f(r, "cap_kg") for r in s]):.2f}, '
              f'GR {med([f(r, "n_gr") for r in s]):.0f}, '
              f'RE {med([f(r, "n_re") for r in s]):.0f}')


def print_prose_values(data: dict) -> None:
    """Print the aggregates the running text quotes."""
    rows = data['main']
    def sel(I, T, pol, var=None):
        return [r for r in rows if int(r['I']) == I and int(r['T']) == T
                and r['policy'] == pol and (var is None or r['variant'] == var)]
    cells_ = sorted({(int(r['I']), int(r['T'])) for r in rows})
    print('\n--- what the prose quotes (main grid) ---')
    print('price of the allowance, capped minus free cost, by (|I|, |T|):')
    for T in sorted({c[1] for c in cells_}):
        line = []
        for I in sorted({c[0] for c in cells_}):
            a = med([f(r, 'cost') for r in sel(I, T, 'milp', 'capped')])
            b = med([f(r, 'cost') for r in sel(I, T, 'milp', 'no_cap')])
            line.append('--' if a is None or b is None else f'{a - b:g}')
        print(f'  |T|={T:>2}: ' + ' '.join(line))
    print('leakage over the allowance (median over cells):')
    for pol, var in (('milp', 'capped'), ('milp', 'no_cap'),
                     ('condition_based', None), ('preventive', None)):
        rs = [f(r, 'leakage_kg') / (2.5 * int(r['I']) * int(r['T']) / 30)
              for r in rows
              if r['policy'] == pol and (var is None or r['variant'] == var)
              and f(r, 'leakage_kg') is not None]
        print(f'  {pol}/{var}: {med(rs):.2f}')
    print('alarm periods per policy (max over the grid):')
    for pol in ('milp', 'condition_based', 'preventive'):
        a = [f(r, 'alarms') for r in rows if r['policy'] == pol]
        print(f'  {pol}: max {max(a) if a else 0:g}')
    print('largest within-cell spread of the optimised cost across draws:')
    per: dict[tuple[int, int], list[float]] = {}
    for r in rows:
        if r['policy'] == 'milp' and r['variant'] == 'capped' \
                and f(r, 'cost') is not None:
            per.setdefault((int(r['I']), int(r['T'])), []).append(f(r, 'cost'))
    spreads = sorted(((max(v) - min(v), k) for k, v in per.items() if len(v) > 1),
                     reverse=True)
    for s, k in spreads[:3]:
        print(f'  |I|={k[0]} |T|={k[1]}: {s:g}')
    print('cells where the optimised plan costs no more than the '
          'condition-based rule:')
    n = 0
    for (I, T) in cells_:
        mc = med([f(r, 'cost') for r in sel(I, T, 'milp', 'capped')])
        cb = med([f(r, 'cost') for r in sel(I, T, 'condition_based')])
        if mc is not None and cb is not None and mc <= cb:
            print(f'  |I|={I} |T|={T}: {mc:g} vs {cb:g}')
            n += 1
    if not n:
        print('  none')
    print('interventions in the optimised plan (median over the grid):')
    print('  GR {:.0f}, RE {:.0f}'.format(
        med([f(r, 'n_gr') for r in rows if r['policy'] == 'milp'
             and r['variant'] == 'capped']),
        med([f(r, 'n_re') for r in rows if r['policy'] == 'milp'
             and r['variant'] == 'capped'])))
    limited = sorted({(int(r['I']), int(r['T'])) for r in rows
                      if r['policy'] == 'milp' and r['variant'] == 'capped'
                      and any(c == '1' for c in r['status'].split('+'))})
    gaps = [f(r, 'gap') for r in rows if r['policy'] == 'milp'
            and r['variant'] == 'capped' and f(r, 'gap') is not None]
    excluded = sorted({(int(r['I']), int(r['T']), r['seed']) for r in rows
                       if r['policy'] == 'milp' and '2' in r['status'].split('+')})
    print(f'time-limited cells: {len(limited)} of {len(cells_)}; '
          + ('no gaps recorded in this file' if not gaps
             else f'worst reported gap {100 * max(gaps):.1f}%'))
    print(f'cells with no feasible plan, allowance unreachable under the crew '
          f'limits: {len(excluded)}; {excluded if excluded else "none"}')
    if data.get('leakfloor'):
        lf = data['leakfloor']
        print('\n--- least achievable leakage, allowance aside (seed 1) ---')
        for r in sorted(lf, key=lambda r: (int(r['T']), int(r['I']))):
            cap = 2.5 * int(r['I']) * int(r['T']) / 30
            lk = f(r, 'leakage_kg')
            tag = 'no plan' if lk is None else '{:.2f} kg'.format(lk)
            cost = ('' if f(r, 'cost') is None
                    else ', that plan costs {:.0f}'.format(f(r, 'cost')))
            print(f"  |I|={r['I']:>2} |T|={r['T']:>3}: minimum {tag}"
                  f" against an allowance of {cap:.2f} kg{cost}, "
                  f"{r['n_gr']} GR + {r['n_re']} RE, status {r['status']}")
    if data.get('scale'):
        sc = data['scale']
        print('\n--- scale study ---')
        for r in sorted(sc, key=lambda r: (int(r['T']), int(r['I']))):
            g = f(r, 'gap')
            cost = ('no solution' if f(r, 'cost') is None
                    else 'cost {:.0f}'.format(f(r, 'cost')))
            gap = '--' if g is None else '{:.2f}%'.format(100 * g)
            print(f"  |I|={r['I']:>2} |T|={r['T']:>3}: {cost}, "
                  f"{f(r, 'seconds'):.0f} s, status {r['status']}, gap {gap}")
    if data.get('sensitivity'):
        print('\n--- sensitivity study ---')
        table_sensitivity(data['sensitivity'], Path('/tmp'))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--results', default='results/ch4')
    ap.add_argument('--out-figures', default='results/figures')
    ap.add_argument('--out-tables', default='results/tables')
    args = ap.parse_args()
    data = load(Path(args.results))
    if 'main' not in data:
        raise SystemExit(f'no main.csv under {args.results}')
    fdir = Path(args.out_figures)
    tdir = Path(args.out_tables)
    fdir.mkdir(parents=True, exist_ok=True)
    tdir.mkdir(parents=True, exist_ok=True)
    fig_cost_leak(data, fdir)
    fig_scale(data, fdir)
    fig_sensitivity(data, fdir)
    table_main(data['main'], tdir)
    if data.get('scale'):
        table_scale(data['scale'], tdir)
    if data.get('sensitivity'):
        table_sensitivity(data['sensitivity'], tdir)
    print_prose_values(data)
    print(f'figures -> {fdir}, tables -> {tdir}')


if __name__ == '__main__':
    main()
