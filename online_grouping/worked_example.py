"""One compartment followed through a campaign: the worked example of the method.

The chapter draws a schematic decision day in Section 6.4.4.  This module
produces the same picture for a campaign that was actually run: the pressure the
simulator produced, the filtered estimate that follows it, the day the prediction
says the alarm will be crossed, the corridor of days in which the task may be
executed at one decision day, the dates the grouping moved the task to, and the
day the work was carried out.

Nothing is drawn that the run did not record: every value in the figure and in
the summary comes from one call of ``OnlineRunner`` with the proposed strategy
at the operating point of the study.

    python -m online_grouping.worked_example --variant D_high_cluster --seed 3 \
        --out results_triggers/example

Outputs, in ``--out``:

``fig_ch6_example.pdf``   the two-panel figure included in the chapter
``example_trace.csv``     the day-by-day observations of the compartment shown
``example_events.csv``    the solves, plan changes and execution of its task
``example_facts.json``    the numbers quoted in the text of the chapter
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import numpy as np
from scipy.stats import norm

from .config import Config, PolicyConfig, ScenarioConfig
from .controller import OnlineRunner
from .policies import by_name
from .experiment import VARIANTS
from .scenarios import World

POLICY = 'S5_proposed'



# ---------------------------------------------------------------------------
# the run: once to choose the compartment, once to record what the figure needs
# ---------------------------------------------------------------------------
class _Recorder(OnlineRunner):
    """``OnlineRunner`` that keeps the predictive arrays of one PMEC on one day.

    The capture happens after the filter has been propagated to the decision day
    and before the window problem is built, which is the state the day's
    admissible sets and the day's trigger check are read from.
    """

    def __init__(self, cfg, world, strategy, trace, capture_day, capture_pmec):
        super().__init__(cfg, world, strategy, trace=trace)
        self.capture_day = capture_day
        self.capture_pmec = capture_pmec
        self.pred = None
        # The filter as it stands once the observation of the day has been taken in:
        # that is the state the observation of the day and the work of the day are
        # about, and it is what the figure draws next to the observation.
        self.posterior = {}

    def _update_filters(self, day: int, obs) -> None:
        super()._update_filters(day, obs)
        if self.capture_pmec in self.filters:
            f = self.filters[self.capture_pmec]
            if f.mean is not None:
                self.posterior[day] = (float(f.mean[0]),
                                       float(np.sqrt(f.cov[0, 0])),
                                       int(f.cycle))

    def _refresh_tasks(self, day: int) -> None:
        super()._refresh_tasks(day)
        if day != self.capture_day or self.capture_pmec not in self.filters:
            return
        from . import process
        f = self.filters[self.capture_pmec]
        if f.mean is None:
            return
        end = min(max(self.cfg.scenario.L_win, 1),
                  max(self.cfg.scenario.T - day, 1))
        mean, sd = process.predictive_arrays(f.mean, f.cov, end,
                                             self.cfg.policy.q_p,
                                             self.cfg.policy.q_alpha)
        self.pred = dict(day=day, mean=np.asarray(mean), sd=np.asarray(sd))


# The operating point the chapter runs the method at (Table of Section 6.6.1):
# a solution when a planned day is no longer admissible, in any case after
# L^per = 7 days.  The code defaults are not relied on, so that
# the figure cannot drift away from the numbers the chapter quotes.  The solver
# is single-threaded here: the window problem has several equally good
# assignments, and the figure and the text name the one that was chosen.
L_PER = 7


def _build(variant: str, seed: int, L_per: int = L_PER,
           eta_stab: float | None = None):
    kw = {} if eta_stab is None else {'eta_stab': eta_stab}
    pol = PolicyConfig(replan_max_interval=L_per,
                       solver_threads=1, **kw)
    cfg = Config(scenario=VARIANTS[variant], policy=pol, seed=seed)
    strategy = next(s for s in by_name([POLICY]))
    return cfg, strategy


def run_once(variant: str, seed: int, capture_pmec=None, capture_day=None,
             L_per: int = L_PER):
    cfg, strategy = _build(variant, seed, L_per)
    world = World(cfg)
    if capture_pmec is None:
        return cfg, OnlineRunner(cfg, world, strategy).run(), None, None
    runner = _Recorder(cfg, world, strategy, {capture_pmec}, capture_day,
                       capture_pmec)
    run = runner.run()
    return cfg, run, runner.pred, runner.posterior


# ---------------------------------------------------------------------------
# which compartment to show, and what happened to it
# ---------------------------------------------------------------------------
def pick_pmec(run) -> str:
    """The compartment whose story the figure tells: a task grouping moved.

    Chosen from the run itself in a fixed order, so the picture is reproducible.
    The figure is meant to show what the procedure does, so three things are
    looked for, in this order: a task whose date was moved by a solution that
    the unsafe-planned-day condition had brought on, since that is the path the
    conditions of Section 6.6.3 open; the largest mobilisation the move ended
    in, since a move that joins other tasks is the effect the chapter points
    at; and the fewest moves, so that the panel stays readable.
    """
    unsafe_days = {e['day'] for e in run.solver_log
                   if 'unsafe' in e.get('reasons', '')}
    by_day: dict[int, list[str]] = {}
    for e in run.execution_log:
        by_day.setdefault(e['executed_day'], []).append(e['pmec'])
    first: dict[str, dict] = {}
    for e in run.execution_log:
        first.setdefault(e['pmec'], e)
    cand = []
    for pmec, e in first.items():
        ed = e['executed_day']
        mv = [c for c in run.change_log
              if c['pmec'] == pmec and c['day'] <= ed]
        if not mv:
            continue
        on_unsafe = any(c['day'] in unsafe_days for c in mv)
        cand.append((0 if on_unsafe else 1, -len(by_day[ed]),
                     min(len(mv), 3), ed, pmec))
    if not cand:
        cand = [(1, 0, 0, e['executed_day'], p) for p, e in first.items()]
    cand.sort()
    return cand[0][4]


def task_history(cfg, run, pmec) -> dict:
    """Everything the figure and the text need, collected from the logs."""
    s = cfg.scenario
    rows = [t for t in run.trace if t['pmec'] == pmec]
    solves = {e['day']: e.get('reasons', '') for e in run.solver_log}
    changes = [c for c in run.change_log if c['pmec'] == pmec]
    exec_rec = next((e for e in run.execution_log if e['pmec'] == pmec), None)
    exec_day = None if exec_rec is None else exec_rec['executed_day']
    cluster = sorted(e['pmec'] for e in run.execution_log
                     if exec_day is not None and e['executed_day'] == exec_day)
    mates = [e for e in run.execution_log
             if exec_day is not None and e['executed_day'] == exec_day]
    realised = exec_rec.get('reference_real') if exec_rec else None
    for t in rows:
        open_day = max(t['day'] + s.lead_days, 1 if t['day'] == 0 else 0)
        window_hi = min(open_day + s.L_win - 1, s.T)
        if t['tau0'] is None or t['deadline'] is None:
            t['earliest'] = None
            t['latest_in_window'] = None
        else:
            t['earliest'] = max(open_day, t['tau0'] - s.delta_adv)
            t['latest_in_window'] = min(t['deadline'], window_hi)
        t['slack_planned'] = (None if t['assigned'] is None or t['deadline'] is None
                              else t['deadline'] - t['assigned'])
        t['slack_earliest'] = (None if t['earliest'] is None or t['deadline'] is None
                               else t['deadline'] - t['earliest'])
        t['solved'] = t['day'] in solves
        t['reasons'] = solves.get(t['day'], '')
    # the trace row of day d holds the plan as it stood when day d opened: the
    # decision taken that morning is seen in the row of day d+1.  The figure
    # plots the plan in force once the day's decision has been taken.
    by_day = {t['day']: t for t in rows}
    for d, t in by_day.items():
        nxt = by_day.get(d + 1)
        t['plan_after'] = None if nxt is None else nxt['assigned']
    return dict(pmec=pmec, rows=rows, solves=solves, changes=changes,
                exec_day=exec_day, cluster=cluster, realised=realised,
                exec_rec=exec_rec, unsafe_log=run.unsafe_log, mates=mates,
                lifecycle=[e for e in run.task_log if e['pmec'] == pmec])


def digest(cfg, hist, pmec, lo=None, hi=None) -> str:
    """Human-readable day-by-day account, printed so that the text can be checked."""
    lines = [f'  {"day":>4} {"p_true":>6} {"p_hat":>6} {"+/-2sd":>7} {"tau0":>5} '
             f'{"late":>5} {"earl":>5} {"plan":>5} {"slack":>6}  what happened']
    del pmec
    if lo is not None:
        lines[0] += f'   (days {lo}-{hi})'
    for t in hist['rows']:
        if lo is not None and not lo <= t['day'] <= hi:
            continue
        band = ('     -  ' if t['sd'] is None
                else f'{2 * t["sd"]:7.3f}')
        def col(key, width=5):
            v = t.get(key)
            return ' ' * (width - 1) + '-' if v is None else f'{v:>{width}}'
        marks = []
        for e in hist['lifecycle']:
            if e['day'] == t['day']:
                marks.append(e['action'] + (f"({e['reason']})"
                                            if 'reason' in e else ''))
        if t['solved']:
            marks.append(f"solve[{t['reasons']}]")
        for c in hist['changes']:
            if c['day'] == t['day']:
                marks.append(f"moved {c['old']}->{c['new']}")
        if t.get('shock'):
            marks.append('shock')
        if t.get('executed'):
            marks.append('EXECUTED')
        p_hat = '-' if t['p_hat'] is None else f"{t['p_hat']:.3f}"
        lines.append(f"  {t['day']:4d} {t['p_true']:6.3f} {p_hat:>6} {band} "
                     f"{col('tau0')} {col('deadline')} {col('earliest')} "
                     f"{col('plan_after')} {col('slack_planned', 6)}  "
                     + ', '.join(marks))
    return '\n'.join(lines)


def series_of(run, pmec: str, posterior: dict | None) -> dict:
    """The three things the figure of Section 6.6.5 compares, day by day.

    ``truth`` is the pressure the simulator produced at the end of the day,
    after the day's work; ``observation`` is the number the monitoring channel
    reported for that day -- noisy, quantised to the resolution of the field
    device, and ``None`` when the day was not reported at all; ``estimate`` is
    the filtered pressure after that observation has been taken in.
    """
    rows = [t for t in run.truth_log if t['pmec'] == pmec]
    out = dict(day=[], truth=[], observation=[], estimate=[], sd=[], cycle=[],
               shock=[])
    for t in sorted(rows, key=lambda r: r['day']):
        d = t['day']
        post = (posterior or {}).get(d)
        out['day'].append(d)
        out['truth'].append(float(t['pressure']))
        out['observation'].append(None if t['observation'] is None
                             else float(t['observation']))
        out['estimate'].append(None if post is None else post[0])
        out['sd'].append(None if post is None else post[1])
        out['cycle'].append(None if post is None else post[2])
        out['shock'].append(bool(t['shocks']))
    return out


# ---------------------------------------------------------------------------
# the figure
# ---------------------------------------------------------------------------
def continuous(day, series, key):
    """The series as a continuous line, with a vertical where a cycle breaks.

    Days are points, and between two days the filtered pressure is a quantity
    that drifts: the line joining them is right.  A gas refilling is the one
    change that takes no time at all -- it is carried out within its day, and
    the estimate that day belongs to the new cycle.  So at the day a cycle
    begins, the day is repeated, and the line runs up it: everywhere else the
    curve is continuous, and the jump is where it has to be, vertical.
    """
    y = np.asarray([np.nan if v is None else v
                    for v in series[key]], dtype=float)
    cyc = series.get('cycle') or [None] * len(day)
    x, yy = [], []
    for i, d in enumerate(day):
        if i and cyc[i] is not None and cyc[i - 1] is not None \
                and cyc[i] != cyc[i - 1] and np.isfinite(y[i]) \
                and np.isfinite(y[i - 1]):
            x.append(d)                      # the same day, the old level
            yy.append(y[i - 1])
        x.append(d)
        yy.append(y[i])
    return np.asarray(x, dtype=float), np.asarray(yy, dtype=float)


def figure(cfg, hist, pred, series, out_pdf: Path, capture_day: int,
           window: tuple | None = None) -> None:
    """The compartment as it was seen: the records, the estimate, the decisions.

    Three panels share the day axis.  The first draws what the monitoring
    channel reported (dots, with the gaps of the days that were not reported),
    the pressure the simulator produced (line) and the filtered estimate with
    its interval, together with the prediction the decision day rested on.  The
    second draws the difference between each reported number and the pressure
    it reports: the noise, the resolution it is quantised to, and the way the
    estimate stays within its own interval of the truth.  The third draws what
    the procedure decided about the task.
    """
    s = cfg.scenario
    z = float(norm.ppf(1.0 - s.epsilon))
    rows = hist['rows']
    exec_day, pmec = hist['exec_day'], hist['pmec']
    first = min(t['day'] for t in rows if t['tau0'] is not None)
    last = exec_day if exec_day is not None else max(t['day'] for t in rows)
    lo = max(0, first - 8)
    hi = min(s.T, last + 8)
    sel = [i for i, d in enumerate(series['day']) if lo <= d <= hi]
    day = np.asarray([series['day'][i] for i in sel], dtype=float)
    truth = np.asarray([series['truth'][i] for i in sel], dtype=float)
    sel_series = {k: [series[k][i] for i in sel] for k in
                  ('day', 'truth', 'observation', 'estimate', 'sd', 'cycle')}
    est = np.asarray([np.nan if series['estimate'][i] is None
                      else series['estimate'][i] for i in sel], dtype=float)
    sdv = np.asarray([np.nan if series['sd'][i] is None else series['sd'][i]
                      for i in sel], dtype=float)
    # the estimate, its interval, and the pressure it estimates: one sampling
    # each, carrying the vertical of the day the new cycle began
    x, estc = continuous(day, sel_series, 'estimate')
    _, truthc = continuous(day, sel_series, 'truth')
    _, sdc = continuous(day, sel_series, 'sd')

    rec = [(series['day'][i], series['observation'][i],
            series['observation'][i] - series['truth'][i]) for i in sel
           if series['observation'][i] is not None]
    rec_d = np.asarray([r[0] for r in rec], dtype=float)
    rec_y = np.asarray([r[1] for r in rec], dtype=float)
    rec_r = np.asarray([r[2] for r in rec], dtype=float)

    fig, (ax1, ax2, ax3) = plt.subplots(
        3, 1, figsize=(7.0, 5.9), sharex=True,
        gridspec_kw=dict(height_ratios=[1.85, 0.55, 0.92], hspace=0.07))
    fig.subplots_adjust(left=0.115, right=0.985, top=0.99, bottom=0.10)

    # ---- panel (a): the observations, the pressure behind them, the estimate of it
    ax1.fill_between(x, estc - 2 * sdc, estc + 2 * sdc, color='C0', alpha=0.18,
                     lw=0, label=r'estimate and its $2\sigma_i$ interval')
    ax1.plot(rec_d, rec_y, ls='none', marker='.', ms=4.2, color='0.42',
             label='observation reported to the operator')
    ax1.plot(x, estc, color='C0', lw=1.2, label='filtered estimate')
    ax1.axhline(s.p_ref, color='0.4', lw=0.9, ls='--')
    ax1.axhline(s.p_plan, color='crimson', lw=0.9, ls='-.')
    ax1.axhline(s.p_min, color='crimson', lw=0.7, ls=(0, (1, 2)), alpha=0.75)
    ax1.text(hi - 0.3, s.p_ref + 0.007, r'$p^{\mathrm{ref}}$', ha='right',
             fontsize=8, color='0.35')
    ax1.text(hi - 0.3, s.p_plan + 0.007, r'$p^{\mathrm{plan}}$', ha='right',
             fontsize=8, color='crimson')
    if s.p_margin > 0:
        ax1.text(hi - 0.3, s.p_min - 0.014, r'$\underline{p}$', ha='right',
                 fontsize=8, color='crimson')

    # the prediction of the decision day shown
    leads = np.arange(len(pred['mean']))
    d0 = pred['day']
    if window is None:
        # the days that day's solution could choose among, as the planner
        # counts them: the decision day itself, then L^win - 1 more
        window = (d0, min(s.T, d0 + s.L_win - 1))
    mean, sd = pred['mean'], pred['sd']
    lam = mean - z * sd
    ax1.fill_between(d0 + leads, mean, lam, color='C3', alpha=0.12, lw=0)
    ax1.plot(d0 + leads, mean, color='C3', lw=1.1, ls='--',
             label=r'prediction at $d^*$: $\mu_i(h)$')
    ax1.plot(d0 + leads, lam, color='C3', lw=1.1, ls=':',
             label=r'lower bound $\lambda_i(h)$')
    cap = next(t for t in rows if t['day'] == d0)
    if cap['tau0'] is not None:
        ax1.plot([cap['tau0']], [s.p_ref], marker='D', ms=6, color='C3',
                 mec='C3', mew=0.8, ls='none',
                 label=r'predicted reference date $\widehat{\tau}_n^0$')
    if hist['realised'] is not None:
        ax1.plot([hist['realised']], [s.p_ref], marker='D', ms=6.5, mfc='none',
                 mec='0.15', mew=1.1, ls='none',
                 label=r'realized reference date $\tau_n^{0,\mathrm{real}}$')
    sh = [i for i in sel if series['shock'][i]]
    if sh:
        ax1.plot([series['day'][i] for i in sh],
                 [series['truth'][i] for i in sh], marker='x', ms=5.5,
                 color='darkorange', lw=0, label='shock in the leak rate')
    ymin = min(s.p_min, np.nanmin(rec_y)) - 0.012
    ymax = max(np.nanmax(rec_y), np.nanmax(est) + 2 * np.nanmax(sdv))
    ax1.set_ylim(ymin, ymax + 0.012)
    ax1.set_ylabel('pressure (bar)', fontsize=8.5, labelpad=2)
    ax1.tick_params(labelsize=8)
    # the legend is written once, at the end, from what the panel drew before
    # the shading of the window and the decision day were laid down
    handles, labels = ax1.get_legend_handles_labels()

    # ---- panel (b): what an observation and the estimate are from the pressure
    ax2.vlines(rec_d, 0, rec_r, color='0.45', lw=0.8)
    ax2.plot(rec_d, rec_r, ls='none', marker='o', ms=2.8, color='0.35',
             label='observation $-$ pressure')
    ax2.fill_between(x, estc - truthc - 2 * sdc, estc - truthc + 2 * sdc,
                     color='C0', alpha=0.18, lw=0)
    ax2.plot(x, estc - truthc, color='C0', lw=1.1,
             label='filtered estimate $-$ pressure')
    ax2.axhline(0, color='0.3', lw=0.7)
    span = max(float(np.nanmax(np.abs(rec_r))) if rec_r.size else 0.0,
               float(np.nanmax(est - truth + 2 * sdv)),
               -float(np.nanmin(est - truth - 2 * sdv)), 1e-3)
    ax2.set_ylim(-1.15 * span, 1.15 * span)
    ax2.set_ylabel('deviation\n(bar)', fontsize=8, labelpad=2)
    ax2.tick_params(labelsize=8)
    ax2.legend(loc='upper left', fontsize=6.9, framealpha=0.94, ncol=2,
               borderpad=0.35, handlelength=1.6, columnspacing=1.0)

    # ---- panel (c): the task: its corridor, the date it was given, its execution
    y_ceil, y_plan, y_solve = 2.0, 1.0, 0.0
    if cap['earliest'] is not None:
        in_win = min(cap['deadline'], d0 + s.L_win - 1)
        ax3.barh(y_ceil, in_win - cap['earliest'] + 1, left=cap['earliest'],
                 height=0.34, color='C2', alpha=0.55, edgecolor='C2', lw=0.7)
        if cap['deadline'] > in_win:
            ax3.barh(y_ceil, cap['deadline'] - in_win, left=in_win + 1,
                     height=0.34, color='white', alpha=0.9, edgecolor='C2',
                     lw=0.7, hatch='//')
        ax3.text(cap['earliest'] - 0.6, y_ceil, str(cap['earliest']), ha='right',
                 va='center', fontsize=7, color='0.35')
        ax3.text(cap['deadline'] + 1.1, y_ceil + 0.13, str(cap['deadline']),
                 ha='left', va='center', fontsize=7, color='0.35')
        ax3.text(cap['deadline'] + 1.1, y_ceil - 0.13,
                 r'$\overline{d}_n$', ha='left', va='center', fontsize=7,
                 color='0.35')
        if cap['tau0'] is not None:
            ax3.annotate(r'$\mathcal{F}_n^{d^*}(\varepsilon)$',
                         ((cap['earliest'] + in_win) / 2, y_ceil), ha='center',
                         va='center', fontsize=7.5, color='0.2')
    plans = sorted({t['plan_after'] for t in rows_x(hist, lo, hi)
                    if t['plan_after'] is not None})
    for P in plans:
        ndays = sum(1 for t in rows_x(hist, lo, hi) if t['plan_after'] == P)
        ax3.plot([P], [y_plan], marker='o', ms=4.0 + 1.6 * ndays, color='C0',
                 alpha=0.85, ls='none')
        ax3.text(P, y_plan - 0.30, str(P), ha='center', va='top', fontsize=7,
                 color='0.25')
    for c in hist['changes']:
        if not (lo <= c['day'] <= hi) or c['old'] not in plans:
            continue
        ax3.annotate('', xy=(c['new'] - 0.35, y_plan + 0.20),
                     xytext=(c['old'] + 0.35, y_plan + 0.20),
                     arrowprops=dict(arrowstyle='-|>', color='C0', lw=1.1))
        ax3.text((c['old'] + c['new']) / 2, y_plan + 0.36,
                 f"on day {c['day']}", ha='center', va='bottom', fontsize=7,
                 color='C0')
    if exec_day is not None:
        ax3.plot([exec_day], [y_plan], marker='o', ms=8.5, color='black',
                 ls='none')
        n_other = len(hist['cluster']) - 1
        ax3.annotate(f'executed on day {exec_day}\nwith {n_other} other task'
                     + ('s' if n_other != 1 else ''),
                     (exec_day, y_plan), textcoords='offset points',
                     xytext=(16, 0), ha='left', va='center', fontsize=7.4)
    for d, r in sorted(hist['solves'].items()):
        if not (lo <= d <= hi):
            continue
        ax3.plot([d], [y_solve], marker='^', ms=5.0,
                 color='C0' if 'unsafe' in r else '0.55', ls='none')
    ax3.plot([], [], marker='^', ms=5.0, color='C0', ls='none',
             label='solved, planned day unsafe')
    ax3.plot([], [], marker='^', ms=5.0, color='0.55', ls='none',
             label=r'solved, $L^{\mathrm{per}}$')
    ax3.set_yticks([y_ceil, y_plan, y_solve])
    ax3.set_yticklabels([r'admissible days at $d^*$',
                         r'planned day $t_n^{\mathrm{plan}}$',
                         r'solved?'], fontsize=7.5)
    ax3.set_ylim(-0.62, 2.62)
    ax3.set_xlim(lo - 1.5, hi + 1.5)
    ax3.set_xlabel('day', fontsize=8.5)
    ax3.tick_params(labelsize=8)
    ax3.set_xticks(range(int(lo) // 5 * 5, int(hi) + 1, 5))
    ax3.set_xticks(range(int(lo), int(hi) + 1, 1), minor=True)
    for ax in (ax1, ax2, ax3):
        ax.tick_params(axis='x', which='minor', length=2.0, color='0.5')
    ax3.grid(axis='x', lw=0.4, alpha=0.3)
    ax3.legend(loc='upper left', fontsize=7.2, framealpha=0.94, borderpad=0.35,
               handlelength=1.1, ncol=2, columnspacing=1.0)

    # ---- the window of the decision day, the days that solution could use:
    # a band across the three panels, named where there is room for a sentence
    wlo, whi = window[0], window[1]
    for ax in (ax1, ax2, ax3):
        ax.axvspan(wlo - 0.5, whi + 0.5, color='seagreen', alpha=0.08, lw=0,
                   zorder=0)
    ax3.text((wlo + whi) / 2, -0.47,
             'window of the decision day: day %d to %d' % (wlo, whi),
             fontsize=7.2, ha='center', va='center', color='seagreen')
    ax1.legend(handles + [Patch(facecolor='seagreen', alpha=0.25, lw=0)],
               labels + [r'window $\mathcal{W}_{d^*}$ of the decision day'],
               loc='lower left', fontsize=6.9, ncol=2, framealpha=0.94,
               borderpad=0.4, handlelength=1.8, columnspacing=1.1)

    # ---- marks shared by the panels
    for ax in (ax1, ax2, ax3):
        ax.axvspan(d0 - 0.5, d0 + 0.5, color='0.6', alpha=0.15, lw=0, zorder=1)
        if exec_day is not None:
            ax.axvline(exec_day, color='0.15', lw=0.9, ls=(0, (4, 3)))
    ax3.text(d0, 2.40, f'$d^* = {d0}$', fontsize=7.8, ha='center', va='center',
             color='0.25')
    # The two ylabels are placed against their own tick labels rather than
    # aligned with each other: the deviation panel has wider tick labels than the
    # pressure panel, and aligning the two pulls the pressure label away from the
    # figures it belongs to.
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_pdf, bbox_inches='tight')
    plt.close(fig)


def rows_x(hist, lo, hi) -> list[dict]:
    return [t for t in hist['rows'] if lo <= t['day'] <= hi]


# ---------------------------------------------------------------------------
# the numbers the text quotes
# ---------------------------------------------------------------------------
def run_unsafe(hist, day) -> list[dict]:
    return [r for r in hist['unsafe_log'] if r['day'] == day]


def run_cluster(hist, cfg) -> list[dict]:
    """The work carried out on the same day: what the grouping put together."""
    return [dict(pmec=e['pmec'], reference_hat=e['reference_hat'],
                 created_day=e['created_day'], notice=e['notice'])
            for e in hist['mates']]


def noise_of(hist, cfg, lo=None, hi=None) -> dict:
    """How far the reported number is from the pressure, over the life of the task.

    The observations are what the method sees; the text quotes these figures for the
    compartment shown, so they are computed from the same log as the figure.
    """
    ser = hist.get('series') or {}
    days = ser.get('day') or []
    keep = [i for i, d in enumerate(days)
            if lo is None or lo <= d <= hi]
    rows = [ser['observation'][i] for i in keep]
    truth = [ser['truth'][i] for i in keep]
    dev = [abs(r - t) for r, t in zip(rows, truth) if r is not None]
    return dict(n_days=len(rows), n_missing=sum(1 for r in rows if r is None),
                mean_abs_dev=None if not dev else round(float(np.mean(dev)), 5),
                max_abs_dev=None if not dev else round(float(np.max(dev)), 5),
                quantisation=cfg.policy.quantisation,
                sigma_measurement=cfg.policy.sigma_meas)


def facts(cfg, hist, pred, pmec, window) -> dict:
    s = cfg.scenario
    rows = hist['rows']
    cap = next(t for t in rows if t['day'] == pred['day'])
    life = [t for t in rows if t['tau0'] is not None]
    solves_life = {d: r for d, r in hist['solves'].items()
                   if life and life[0]['day'] <= d <= (hist['exec_day'] or d)}
    return dict(
        policy=POLICY, T=s.T, L_win=s.L_win, L_per=cfg.policy.replan_max_interval,
        lead_days=s.lead_days,
        p_ref=s.p_ref, p_plan=s.p_plan, epsilon=s.epsilon,
        p_margin=s.p_margin, delta_adv=s.delta_adv, delta_delay=s.delta_delay,
        K_clus=s.K_clus,
        pmec=pmec,
        # A compartment becomes a candidate, that is, acquires a predicted
        # reference date, before its task is opened: while that date still lies
        # beyond the window the candidate is added and withdrawn again each day.
        # The chapter speaks of the day the task is opened, so the two are named
        # apart here rather than sharing one ambiguous name.
        candidate_day=life[0]['day'] if life else None,
        opened_day=next((m['created_day'] for m in hist['mates']
                         if m['pmec'] == pmec), None),
        created_day=life[0]['day'] if life else None,
        first_plan_day=next((t['day'] for t in rows if t['plan_after'] is not None),
                            None),
        plan_at_first=next((t['plan_after'] for t in rows
                            if t['plan_after'] is not None), None),
        lifecycle=[dict(day=e['day'], action=e['action'],
                        **({'reason': e['reason']} if 'reason' in e else {}))
                   for e in hist['lifecycle']],
        capture_day=pred['day'],
        tau0_at_capture=cap['tau0'], deadline_at_capture=cap['deadline'],
        earliest_at_capture=cap['earliest'],
        latest_in_window_at_capture=(None if cap['deadline'] is None
                                     else min(cap['deadline'],
                                              pred['day'] + s.L_win - 1)),
        plan_at_capture=cap['assigned'],
        plan_before_capture=next((t['assigned'] for t in reversed(
            [r for r in rows if r['day'] < pred['day'] and r['assigned'] is not None])
        ), None),
        changes=[dict(day=c['day'], old=c['old'], new=c['new'])
                 for c in hist['changes']],
        exec_day=hist['exec_day'],
        cluster=[p for p in hist['cluster']],
        realised_reference=hist['realised'],
        p_true_at_exec=next((t['p_true'] for t in rows
                             if t['day'] == hist['exec_day']), None),
        p_hat_at_exec=next((t['p_hat'] for t in rows
                            if t['day'] == hist['exec_day']), None),
        sd_at_exec=next((t['sd'] for t in rows if t['day'] == hist['exec_day']),
                        None),
        noise=noise_of(hist, cfg, window[0], window[1]),
        solves_while_task=len(solves_life),
        solve_days_while_task=sorted(solves_life),
        reasons_while_task={d: r for d, r in sorted(solves_life.items())},
        n_solves_run=len(hist['solves']),
        unsafe_tasks_at_capture=[dict(pmec=r['pmec'], planned=r['planned'],
                                      deadline=r['deadline'],
                                      overrun=r['overrun'], tau0=r['tau0'])
                                 for r in run_unsafe(hist, pred['day'])],
        this_task_unsafe=any(r['pmec'] == pmec for r in run_unsafe(hist, pred['day'])),
        cluster_detail=run_cluster(hist, cfg),
        plan_series={str(t['day']): t['plan_after'] for t in hist['rows']
                     if t['plan_after'] is not None},
        n_changes_pmec=len(hist['changes']),
        notice_days=(hist['exec_rec'] or {}).get('notice_days'),
        deadline_real=(hist['exec_rec'] or {}).get('deadline_real'),
    )


def write_csv(path: Path, rows: list[dict]) -> None:
    keys = ['day', 'p_true', 'observation', 'estimate', 'sd_post', 'sd', 'p_hat',
            'alpha_hat',
            'tau0', 'deadline', 'earliest', 'latest_in_window', 'assigned',
            'slack_planned', 'slack_earliest', 'solved', 'reasons', 'shock',
            'executed']
    with path.open('w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=keys, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main() -> None:
    # The campaign is not exactly repeatable while the interpreter randomises
    # string hashing: several plans of the window problem cost the same, and the
    # one that comes back depends on the order in which the tasks happen to be
    # held.  A figure and a text that name the day a task was put on cannot rest
    # on that, so the module restarts itself once with the hash seed fixed.
    if os.environ.get('PYTHONHASHSEED') != '0':
        os.environ['PYTHONHASHSEED'] = '0'
        os.execv(sys.executable,
                 [sys.executable, '-m', __spec__.name, *sys.argv[1:]])

    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    # The instance and seed the chapter shows.  Seed 13 of C is the dense
    # uniform instance's run in which the first condition acts on the very day a
    # task is moved, so the figure carries a solution of each of the two kinds.
    ap.add_argument('--variant', default='C_high_uniform')
    ap.add_argument('--seed', type=int, default=13)
    ap.add_argument('--pmec', default=None,
                    help='compartment to show; chosen from the run if omitted')
    ap.add_argument('--capture-day', type=int, default=None,
                    help='decision day whose prediction is drawn; the day before '
                         'the task is moved to the day it was executed on if '
                         'omitted')
    ap.add_argument('--out', default='results_triggers/example')
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    cfg, first, _, _ = run_once(args.variant, args.seed)
    pmec = args.pmec or pick_pmec(first)
    hist0 = task_history(cfg, first, pmec)
    cap_day = args.capture_day
    if cap_day is None:
        # the decision day whose prediction is shown: the last solve before the
        # task was placed on the day it was executed
        moved = [c['day'] for c in hist0['changes']
                 if hist0['exec_day'] is not None and c['new'] == hist0['exec_day']]
        cap_day = (moved[-1] if moved else
                   max((e for e in hist0['solves']
                        if hist0['exec_day'] is None or e <= hist0['exec_day']),
                       default=hist0['solves'] and max(hist0['solves'])))
    cfg, run, pred, post = run_once(args.variant, args.seed, pmec, cap_day)
    hist = task_history(cfg, run, pmec)
    series = series_of(run, pmec, post)
    hist['series'] = series
    if pred is None:
        raise SystemExit('the capture day carries no filter state for this PMEC')

    # the days the figure draws, so that the summary the text quotes is the
    # summary of what the reader sees
    first = min(t['day'] for t in hist['rows'] if t['tau0'] is not None)
    lo = max(0, first - 8)
    hi = min(cfg.scenario.T, (hist['exec_day'] or first) + 8)

    idx = {d: i for i, d in enumerate(series['day'])}
    for r in hist['rows']:
        i = idx.get(r['day'])
        r['observation'] = None if i is None else series['observation'][i]
        r['estimate'] = None if i is None else series['estimate'][i]
        r['sd_post'] = None if i is None else series['sd'][i]
    write_csv(out / 'example_trace.csv', hist['rows'])
    events = ([dict(kind='solve', day=d, detail=r)
               for d, r in sorted(hist['solves'].items())]
              + [dict(kind='plan_change', day=c['day'], detail=f"{c['old']}->{c['new']}")
                 for c in hist['changes']]
              + [dict(kind='execution', day=hist['exec_day'],
                      detail=';'.join(hist['cluster']))
                 if hist['exec_day'] is not None else dict(kind='none')])
    write_events(out / 'example_events.csv', events)
    f = facts(cfg, hist, pred, pmec, (lo, hi))
    f['variant'] = args.variant
    f['seed'] = args.seed
    (out / 'example_facts.json').write_text(json.dumps(f, indent=1, sort_keys=True))
    figure(cfg, hist, pred, series, out / 'fig_ch6_example.pdf', cap_day)

    print(f'{args.variant} seed {args.seed} policy {POLICY}: '
          f'{cfg.scenario.n_pmec} PMECs, T={cfg.scenario.T} days')
    print(f'compartment shown: {pmec}')
    print(digest(cfg, hist, pmec, lo, hi))
    print('records in view: %d days, %d missing; mean |record - pressure| = %s bar, '
          'max %s bar' % (f['noise']['n_days'], f['noise']['n_missing'],
                          f['noise']['mean_abs_dev'], f['noise']['max_abs_dev']))
    print('\nkey days: candidate from day %s, task opened day %s, capture day '
          'd* = %s, executed day %s (with %d others)'
          % (f['candidate_day'], f['opened_day'], cap_day, f['exec_day'],
             len(f['cluster']) - 1))
    print('changes:', [(c['day'], c['old'], c['new']) for c in f['changes']])
    print('solves while the task was open:', f['solve_days_while_task'])
    print('reasons:', f['reasons_while_task'])
    print('task lifecycle:', [(e['day'], e['action']) for e in f['lifecycle']])
    print('tasks that made the unsafe-planned-day condition fire on d*:',
          f['unsafe_tasks_at_capture'])
    print('carried out together:', f['cluster_detail'])
    print('wrote', out / 'fig_ch6_example.pdf')


def write_events(path: Path, events: list[dict]) -> None:
    with path.open('w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=['kind', 'day', 'detail'],
                           extrasaction='ignore')
        w.writeheader()
        for e in events:
            w.writerow(e)


if __name__ == '__main__':
    main()
