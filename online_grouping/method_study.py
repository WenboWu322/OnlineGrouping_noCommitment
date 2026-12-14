"""The proposed procedure, measured on its own.

Chapter 6 asks what the online procedure does: how well it knows the pressure
behind imperfect observations, what plans it produces, how often it solves and
how much it moves.  Nothing here is compared with another policy; the arms of the
comparison live on in :mod:`online_grouping.matrix_report` and
:mod:`online_grouping.policies` for later use.

The study runs ``S5_proposed`` over the four instances and the thirty seeds of
the main suite, at the operating point of the chapter, and keeps from each run
what the chapter reports:

    results_method/runs.csv    one row per run, every measure in it

From that file, with nothing entered by hand:

    Thesis/tables/tab_ch6_method.tex      the measures, one column per instance
    Thesis/figures/fig_ch6_method.pdf     solves, consolidation, spread over seeds
    Thesis/figures/fig_ch6_predictive.pdf coverage of the bound, error of the date

Run ``python -m online_grouping.method_study`` (add ``--jobs 8``).  ``PYTHONHASHSEED=0``
makes the tie-breaking of the window problem repeatable; see ``run_experiments.sh``.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import time

import numpy as np

from .config import Config, PolicyConfig, trigger_names
from .controller import OnlineRunner, World
from .metrics import calibration_metrics
from .experiment import VARIANTS
from .policies import strategies

# The operating point the chapter states, and the chapter's figure is drawn at:
# a solution is brought on when a planned day falls past its last admissible day,
# and in any case once the plan is seven days old.  The interval is not the module
# default, so the study asks for it.
MAX_INTERVAL_DAYS = 7

POLICY = 'S5_proposed'
VARIANT_ORDER = ('A_low_uniform', 'B_low_cluster', 'C_high_uniform',
                 'D_high_cluster')
INSTANCE = {'A_low_uniform': 'A', 'B_low_cluster': 'B',
            'C_high_uniform': 'C', 'D_high_cluster': 'D'}
LEADS = (1, 5, 10, 20, 40, 60)


def policy_config(eta_stab: float | None = None) -> PolicyConfig:
    pol = dict(replan_max_interval=MAX_INTERVAL_DAYS,
               # A multi-threaded search breaks ties differently from run to run,
               # and a different optimal assignment shifts the triggers of the days
               # that follow.  One thread is what makes the committed artifacts and
               # the worked example of Section 6.6.5 the same run.
               solver_threads=1)
    if eta_stab is not None:
        pol['eta_stab'] = eta_stab
    return PolicyConfig(**pol)


def run_one(args):
    from dataclasses import replace
    variant, seed, anchored = args
    cfg = Config(scenario=VARIANTS[variant], policy=policy_config(), seed=seed)
    strategy = next(s for s in strategies() if s.name == POLICY)
    if anchored:
        strategy = replace(strategy, name=POLICY + '+anchored', stability=True)
    started = time.perf_counter()
    res = OnlineRunner(cfg, World(cfg), strategy).run()
    c = dict(res.cost, wall_seconds=time.perf_counter() - started,
             **calibration_metrics(res.truth_log, res.forecast_log))

    reasons = Counter()
    for s in res.solver_log:
        r = set(filter(None, str(s.get('reasons', '')).split(';')))
        if {'unsafe', 'periodic'} <= r:
            reasons['both'] += 1
        elif 'unsafe' in r:
            reasons['unsafe'] += 1
        elif 'periodic' in r:
            reasons['interval'] += 1
        else:
            reasons['other'] += 1

    per_day = Counter(e['executed_day'] for e in res.execution_log)
    alone = sum(1 for k, v in per_day.items() if v == 1)
    tasks_alone = sum(v for v in per_day.values() if v == 1)
    released = sum(1 for f in res.fallback_log
                   if f.get('reason') == 'commitment_released')
    cluster_released = sum(1 for f in res.fallback_log
                           if f.get('reason') in ('urgent', 'relaxed'))

    row = dict(variant=variant, seed=seed, policy=POLICY,
               # money
               total_cost=c['total_cost'], setup_cost=c['setup_cost'],
               shift_penalty=c['shift_penalty'],
               # work
               tasks=c['interventions'], dispatches=c['dispatches'],
               tasks_per_dispatch=c['tasks_per_dispatch'],
               tasks_alone=tasks_alone, days_alone=alone,
               max_load=max(per_day.values()) if per_day else 0,
               # exposure
               below_ref_days=c['below_ref_days'],
               below_min_days=c['below_min_days'],
               min_pressure=c['min_pressure'],
               # how the plan is run
               solves=c['solver_calls'],
               solves_interval=reasons['interval'], solves_unsafe=reasons['unsafe'],
               solves_both=reasons['both'], solves_other=reasons['other'],
               # how close the plan came to the safety condition
               min_plan_slack=res.min_plan_slack, days_slack_le1=res.days_slack_le1,
               days_without_solve=c['days_without_solve'],
               plan_changes=c['plan_changes'], released=released,
               unplanned=cluster_released, unannounced=c['emergency'],
               solver_seconds=c['solver_seconds'], wall_seconds=c['wall_seconds'],
               # how the dates treat the alarms
               share_advanced=c['share_advanced'], share_delayed=c['share_delayed'],
               share_unchanged=c['share_unchanged'],
               mean_shift=c['mean_shift'], max_shift=c['max_shift'],
               mae_reference=c['mae_reference'],
               # how honest the predictive layer is
               **{k: c[k] for k in c if k.startswith('picp_')})
    return row


def read(path: Path) -> list[dict]:
    with path.open() as fh:
        return [{k: _num(v) for k, v in r.items()} for r in csv.DictReader(fh)]


def _num(v):
    if v in (None, '', 'None', 'nan'):
        return None
    try:
        return float(v)
    except ValueError:
        return v


def summarise(runs: list[dict]) -> dict:
    """instance -> {measure: summary dict}."""
    out: dict = {}
    for v in VARIANT_ORDER:
        sel = [r for r in runs if r['variant'] == v]
        acc: dict = defaultdict(list)
        for r in sel:
            for k, val in r.items():
                if isinstance(val, (int, float)):
                    acc[k].append(float(val))
        out[INSTANCE[v]] = {k: dict(mean=float(np.mean(x)),
                                    lo=float(np.min(x)),
                                    hi=float(np.max(x)),
                                    sd=float(np.std(x)))
                            for k, x in acc.items()}
    return out


COLUMNS = (
    (r'$C^{\mathrm{tot}}$', 'total cost of the run', 'total_cost', 0),
    (r'$n_b\,c^{\mathrm{set}}$', 'setups', 'setup_cost', 0),
    (r'$\Phi^{\mathrm{pen}}$', 'shift penalty', 'shift_penalty', 0),
    (r'$n^{\mathrm{srv}}$', 'refilling tasks served', 'tasks', 1),
    (r'$n_b$', 'mobilizations', 'dispatches', 1),
    (r'$n^{\mathrm{srv}}/n_b$', 'tasks per mobilization', 'tasks_per_dispatch', 2),
    (r'$A^{\mathrm{ref}}$', 'PMEC-days below the alarm', 'below_ref_days', 1),
    (r'$A^{\mathrm{floor}}$', 'PMEC-days below the floor', 'below_min_days', 2),
    (r'$N^{\mathrm{slv}}$', 'window problems solved', 'solves', 1),
    (r'$N^{\mathrm{chg}}$', 'plan dates changed', 'plan_changes', 1),
)


def table(agg: dict, n_seeds: int) -> str:
    head = [r'\begin{table}[tp]', r'\centering',
            r'\caption{The proposed procedure on its own, mean over the %d seeds'
            r' of every instance. $C^{\mathrm{tot}}$ is the total cost, made up'
            r' of the setups $n_b\,c^{\mathrm{set}}$ and the shift penalty'
            r' $\Phi^{\mathrm{pen}}$; $n^{\mathrm{srv}}$ is the number of'
            r' refilling tasks served, $n_b$ the mobilizations that carried them'
            r' and $n^{\mathrm{srv}}/n_b$ the number of tasks traveling'
            r' together; $A^{\mathrm{ref}}$ and'
            r' $A^{\mathrm{floor}}$ are the \ac{PMEC}-days below the refilling'
            r' alarm and below the pressure floor; $N^{\mathrm{slv}}$ is the'
            r' number of window problems solved and $N^{\mathrm{chg}}$ the'
            r' number of plan dates changed after they had been announced.}'
            % n_seeds,
            r'\label{tab:ch6-method}', r'\small',
            r'\begin{tabular}{@{}l rrrr@{}}', r'\toprule',
            r' & \multicolumn{4}{c}{Instance} \\',
            r'\cmidrule(lr){2-5}',
            r'Measure & A & B & C & D \\', r'\midrule']
    body = []
    for sym, name, key, digits in COLUMNS:
        cells = [f'{agg[i][key]["mean"]:.{digits}f}' for i in 'ABCD']
        body.append(r'%s %s & %s \\' % (sym, name, r' & '.join(cells)))
    tail = [r'\bottomrule', r'\end{tabular}', r'\end{table}']
    return '\n'.join(head + body + tail) + '\n'


# The chapter prints these figures at the text width.  A wide canvas with small
# letters is unreadable at that size, so the canvas is close to the printed width
# and the letters are sized to survive almost no downscaling.
FIG_W, FIG_H = 6.2, 3.0
FS_LABEL, FS_TICK, FS_KEY = 9.5, 9.0, 8.0


def _style(ax, ygrid: bool = True) -> None:
    ax.tick_params(labelsize=FS_TICK)
    if ygrid:
        ax.grid(axis='y', color='0.88', lw=0.6, zorder=0)
    for spine in ('top', 'right'):
        ax.spines[spine].set_visible(False)


def figure_method(agg: dict, costs: dict, out: Path) -> None:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    ins = list('ABCD')
    x = np.arange(len(ins))
    fig, axes = plt.subplots(1, 3, figsize=(FIG_W, FIG_H))

    # (a) how the solutions are brought on.  The first condition adds a fraction of
    # one solution a run, which a stacked bar cannot show: it would be a line two
    # points high, indistinguishable from the edge of the bar.  It is therefore
    # hatched and its mean is written above the bar, and the category that never
    # occurred in the study (both conditions on the same day) is not drawn and not
    # announced in the legend.
    lo = [agg[i]['solves_interval']['mean'] for i in ins]
    ma = [agg[i]['solves_unsafe']['mean'] for i in ins]
    axes[0].bar(x, lo, 0.62, color='0.72', label='maximum interval', zorder=3)
    axes[0].bar(x, ma, 0.62, bottom=lo, color='0.15', hatch='////',
                edgecolor='0.0', linewidth=0.5,
                label='unsafe planned day', zorder=4)
    top0 = np.array(lo) + np.array(ma)
    for xi, t, val in zip(x, top0, ma):
        axes[0].text(xi, t + 0.25, r'$+%.1f$' % val, ha='center', va='bottom',
                     fontsize=FS_KEY, color='0.15')
    axes[0].set_ylabel('window problems solved $N^{\\mathrm{slv}}$',
                       fontsize=FS_LABEL)
    axes[0].set_ylim(0, max(top0) * 1.14)
    keys0 = axes[0].get_legend_handles_labels()

    # (b) consolidation: how often the crews go out. The number of tasks they
    # take with them is written above the bar rather than on a second axis,
    # which crowded out the third panel
    axb = axes[1]
    disp = [agg[i]['dispatches']['mean'] for i in ins]
    axb.bar(x, disp, 0.62, color='0.72', label='mobilizations $n_b$', zorder=3)
    for k, (xi, val) in enumerate(zip(x, disp)):
        axb.text(xi, val * 1.03, r'%.1f' % agg[ins[k]]['tasks_per_dispatch']['mean'],
                 ha='center', va='bottom', fontsize=FS_KEY, color='C0')
    axb.set_ylabel('mobilizations $n_b$', fontsize=FS_LABEL)
    axb.set_ylim(0, max(disp) * 1.18)
    keys1 = axb.get_legend_handles_labels()

    # (c) the spread over the seeds, not only their mean
    axc = axes[2]
    for k, i in enumerate(ins):
        vals = sorted(costs[i])
        axc.plot(np.full(len(vals), k), vals, 'o', ms=3.2, color='0.55', zorder=3)
        axc.plot([k - 0.3, k + 0.3], [agg[i]['total_cost']['mean']] * 2, '-',
                 color='C0', lw=1.8, zorder=4)
    axc.set_yscale('log')
    axc.set_ylabel(r'total cost $C^{\mathrm{tot}}$', fontsize=FS_LABEL)

    for ax in (axes[0], axes[1], axes[2]):
        ax.set_xticks(x)
        ax.set_xticklabels(ins)
        _style(ax)
    axes[1].spines['right'].set_visible(True)
    fig.legend(keys0[0] + keys1[0], keys0[1] + keys1[1], fontsize=FS_KEY,
               frameon=False, loc='lower center', ncol=3,
               bbox_to_anchor=(0.5, -0.01))
    # the panels are close to one another: three columns that only touch the
    # page edge by their labels read as three unrelated figures
    # one call decides the geometry: subplots_adjust after tight_layout pushes
    # the axis labels inside their panels. The canvas is narrow so that the
    # columns are not spread across the whole page.
    fig.tight_layout(w_pad=1.8, rect=(0, 0.07, 1, 1))
    fig.savefig(out, bbox_inches='tight')
    plt.close(fig)


def figure_panels(agg: dict, costs: dict, out_dir: Path) -> None:
    """The three panels of the study figure, as three separate files.

    Square canvases and large letters, so that each one can be typeset on its
    own; the keys are inside the axes because there is room for them again.
    """
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    ins = list('ABCD')
    x = np.arange(len(ins))
    size = (3.4, 2.8)
    lbl, tick, key = 10.0, 9.0, 8.5

    def style(ax):
        ax.tick_params(labelsize=tick)
        ax.grid(axis='y', color='0.88', lw=0.6, zorder=0)
        for spine in ('top', 'right'):
            ax.spines[spine].set_visible(False)
        ax.set_xticks(x)
        ax.set_xticklabels(ins)
        ax.set_xlabel('instance', fontsize=lbl)

    # (a) the solutions and who asked for them.  As in the combined figure, the
    # first condition is hatched and its mean printed above the bar, because at
    # one quarter of a solution a run it has no readable height; the category that
    # the study never produced is not drawn.
    fig, ax = plt.subplots(figsize=size)
    lo = [agg[i]['solves_interval']['mean'] for i in ins]
    ma = [agg[i]['solves_unsafe']['mean'] for i in ins]
    ax.bar(x, lo, 0.6, color='0.72', label='maximum interval', zorder=3)
    ax.bar(x, ma, 0.6, bottom=lo, color='0.15', hatch='////', edgecolor='0.0',
           linewidth=0.5, label='unsafe planned day', zorder=4)
    top = np.array(lo) + np.array(ma)
    for xi, t, val in zip(x, top, ma):
        ax.text(xi, t + 0.25, r'$+%.1f$' % val, ha='center', va='bottom',
                fontsize=key, color='0.15')
    ax.set_ylabel(r'window problems solved $N^{\mathrm{slv}}$', fontsize=lbl)
    ax.set_ylim(0, max(top) * 1.22)
    ax.legend(fontsize=key, frameon=False, loc='lower left', ncol=1,
              bbox_to_anchor=(0.0, 1.0, 1.0, 0.16))
    style(ax)
    fig.tight_layout()
    fig.savefig(out_dir / 'fig_ch6_panel_solves.pdf', bbox_inches='tight')
    plt.close(fig)

    # (b) how often the crews go out, and with how many tasks
    fig, ax = plt.subplots(figsize=size)
    disp = [agg[i]['dispatches']['mean'] for i in ins]
    ax.bar(x, disp, 0.6, color='0.72', zorder=3)
    for xi, val, i in zip(x, disp, ins):
        ax.text(xi, val * 1.03, r'$%.1f$' % agg[i]['tasks_per_dispatch']['mean'],
                ha='center', va='bottom', fontsize=key, color='C0')
    ax.set_ylabel(r'mobilizations $n_b$', fontsize=lbl)
    ax.set_ylim(0, max(disp) * 1.20)
    style(ax)
    fig.tight_layout()
    fig.savefig(out_dir / 'fig_ch6_panel_consolidation.pdf', bbox_inches='tight')
    plt.close(fig)

    # (c) every run of the instance, not only their mean
    fig, ax = plt.subplots(figsize=size)
    for k, i in enumerate(ins):
        vals = costs[i]
        ax.plot(np.full(len(vals), k), vals, 'o', ms=4, color='0.55', zorder=3)
        ax.plot([k - 0.28, k + 0.28], [agg[i]['total_cost']['mean']] * 2, '-',
                color='C0', lw=2.0, zorder=4)
    ax.set_yscale('log')
    ax.set_ylabel(r'total cost $C^{\mathrm{tot}}$', fontsize=lbl)
    style(ax)
    fig.tight_layout()
    fig.savefig(out_dir / 'fig_ch6_panel_cost.pdf', bbox_inches='tight')
    plt.close(fig)


def figure_predictive(agg: dict, out: Path, epsilon: float) -> None:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.8))
    shades = {'A': '0.25', 'B': '0.45', 'C': '0.65', 'D': '0.85'}
    for i in 'ABCD':
        axes[0].plot(LEADS, [agg[i][f'picp_{epsilon}_lead{h}']['mean'] for h in LEADS],
                     'o-', ms=4.5, lw=1.3, color=shades[i], label=f'instance {i}')
    axes[0].axhline(epsilon, color='C0', lw=1.3,
                    label=r'stated tolerance $\varepsilon$')
    axes[0].set_xscale('log')
    axes[0].set_xticks(LEADS)
    axes[0].set_xticklabels(LEADS, fontsize=FS_TICK)
    axes[0].set_xlabel('lead time $h$, days', fontsize=FS_LABEL)
    axes[0].set_ylabel(r'share of forecasts below $\lambda_i(h)$', fontsize=FS_LABEL)
    axes[0].legend(fontsize=FS_KEY, frameon=False)

    axes[1].bar(list('ABCD'), [agg[i]['mae_reference']['mean'] for i in 'ABCD'],
                0.55, color=[shades[i] for i in 'ABCD'], zorder=3)
    axes[1].set_ylabel(r'mean $\left| \widehat{\tau}_n^0-\tau_n^{0,\mathrm{real}} \right|$'
                       r' (days)', fontsize=FS_LABEL)
    axes[1].set_xlabel('instance', fontsize=FS_LABEL)
    for ax in axes:
        _style(ax)
    fig.tight_layout(w_pad=1.2)
    fig.savefig(out, bbox_inches='tight')
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', type=int, default=30)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--out', default='results_method')
    ap.add_argument('--anchored', action='store_true',
                    help='run the alternative method that softens date changes by '
                         'penalising dates the plan has already given out. The '
                         'method the chapter describes does not do this')
    ap.add_argument('--panels', action='store_true',
                    help='also write the three panels as separate figures, each '
                         'sized to be typeset on its own')
    ap.add_argument('--force', action='store_true',
                    help='recompute even when an existing runs.csv has the right '
                         'number of rows')
    ap.add_argument('--tables', default='../thesis-overleaf/Thesis/tables')
    ap.add_argument('--figures', default='../thesis-overleaf/Thesis/figures')
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / 'runs.csv'
    jobs = [(v, s, args.anchored) for v in VARIANT_ORDER for s in range(args.seeds)]
    runs = []
    if path.exists() and not args.force:
        cached = read(path)
        if len(cached) == len(jobs):
            print(f'reusing {path} ({len(cached)} runs; --force to recompute)')
            runs = cached
    if not runs:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            for k, row in enumerate(pool.map(run_one, jobs), 1):
                runs.append(row)
                if k % 20 == 0:
                    print(f'  {k}/{len(jobs)}')
        keys = list(runs[0])
        with path.open('w') as fh:
            w = csv.DictWriter(fh, fieldnames=keys)
            w.writeheader()
            w.writerows(runs)
        print(f'wrote {path} ({len(runs)} runs)')

    eps = VARIANTS['A_low_uniform'].epsilon
    agg = summarise(runs)
    costs = {i: sorted(r['total_cost'] for r in runs if INSTANCE[r['variant']] == i)
             for i in 'ABCD'}

    write_artifacts = args.tables != 'none'
    if write_artifacts:
        tables, figures = Path(args.tables), Path(args.figures)
        tables.mkdir(parents=True, exist_ok=True)
        figures.mkdir(parents=True, exist_ok=True)
    tables.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    n_seeds = len({int(r['seed']) for r in runs})
    if args.panels:
        figure_panels(agg, costs, figures if write_artifacts else Path('.'))
    if write_artifacts:
        (tables / 'tab_ch6_method.tex').write_text(table(agg, n_seeds))
        figure_method(agg, costs, figures / 'fig_ch6_method.pdf')
        figure_predictive(agg, figures / 'fig_ch6_predictive.pdf', eps)

    print()
    print('values the text refers to:')
    for i in 'ABCD':
        a = agg[i]
        print(f'  {i}: cost {a["total_cost"]["mean"]:.0f} '
              f'[{a["total_cost"]["lo"]:.0f}, {a["total_cost"]["hi"]:.0f}] '
              f'(setups {a["setup_cost"]["mean"]:.0f}, shift '
              f'{a["shift_penalty"]["mean"]:.0f}); tasks '
              f'{a["tasks"]["mean"]:.1f} on {a["dispatches"]["mean"]:.1f} '
              f'mobilizations ({a["tasks_per_dispatch"]["mean"]:.1f} together), '
              f'{a["tasks_alone"]["mean"]:.1f} travelled alone; days below alarm '
              f'{a["below_ref_days"]["mean"]:.1f} (max seed '
              f'{a["below_ref_days"]["hi"]:.0f}), below floor '
              f'{a["below_min_days"]["mean"]:.2f}; solves '
              f'{a["solves"]["mean"]:.1f} (interval '
              f'{a["solves_interval"]["mean"]:.1f}, unsafe '
              f'{a["solves_unsafe"]["mean"]:.1f}, both '
              f'{a["solves_both"]["mean"]:.1f}), no-solve days '
              f'{a["days_without_solve"]["mean"]:.1f}; dates changed '
              f'{a["plan_changes"]["mean"]:.1f}, announcements released '
              f'{a["released"]["mean"]:.1f}, unannounced work '
              f'{a["unannounced"]["mean"]:.2f}; advanced '
              f'{100 * a["share_advanced"]["mean"]:.0f}%, kept '
              f'{100 * a["share_unchanged"]["mean"]:.0f}%, delayed '
              f'{100 * a["share_delayed"]["mean"]:.0f}%; '
              f'mean |hat tau - real| {a["mae_reference"]["mean"]:.2f} d; '
              f'coverage at h=10 {a[f"picp_{eps}_lead10"]["mean"]:.3f}, '
              f'h=1 {a[f"picp_{eps}_lead1"]["mean"]:.3f}; solver seconds '
              f'{a["solver_seconds"]["mean"]:.1f}')


if __name__ == '__main__':
    main()
