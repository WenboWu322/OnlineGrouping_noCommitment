"""How the two replanning conditions of Section 6.6.3 divide the work between them.

The chapter says that a solution is computed when either condition holds, and
that the pair leaves nothing unhandled because the interval bounds how long any
news waits.  That is a statement about the running of the method, so it is worth
measuring: which condition brings a solution on, how far apart the solutions
fall, and how long a task that has just arrived waits for the plan to notice it.

The module runs the proposed method -- ``margin`` and ``periodic``, the
parameters of the Chapter 6 operating point -- and writes

* ``results_triggers/interplay/runs.csv``    one line per run,
* ``results_triggers/interplay/events.csv``  one line per solution,
* ``results_triggers/interplay/tasks.csv``   one line per task arrival,
* ``results_triggers/interplay/report.md``   the aggregates the text quotes.

Run with the same seed set as the study, from the repository root::

    PYTHONHASHSEED=0 python3 -m online_grouping.trigger_interplay --seeds 10
"""
from __future__ import annotations

import argparse
import csv
import statistics
from pathlib import Path

from .config import Config, PolicyConfig
from .controller import OnlineRunner
from .experiment import VARIANTS, strategies
from .scenarios import World


ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'results_triggers' / 'interplay'

METHOD = 'S5_proposed'          # the method as reduced: margin + periodic

# The designs worth setting against the current one.  The unsafe-planned-day
# condition is the reason that acts on the information; what varies here is what
# stands behind it.
ARMS = {
    'unsafe+interval7':   dict(triggers='unsafe,periodic', replan_max_interval=7),
    'unsafe+interval3':   dict(triggers='unsafe,periodic', replan_max_interval=3),
    'unsafe+interval10':  dict(triggers='unsafe,periodic', replan_max_interval=10),
    'unsafe only':        dict(triggers='unsafe'),
    'interval7 only':     dict(triggers='periodic', replan_max_interval=7),
    'unsafe+drift2':      dict(triggers='unsafe,drift', replan_drift_days=2),
    'unsafe+drift3':      dict(triggers='unsafe,drift', replan_drift_days=3),
    'unsafe+interval7+insert':  dict(triggers='unsafe,periodic',
                                     replan_max_interval=7,
                                     insert_on_arrival=True),
    'unsafe+interval14+insert': dict(triggers='unsafe,periodic',
                                     replan_max_interval=14,
                                     insert_on_arrival=True),
}


def _q(xs, p):
    """A percentile, the plain way: this is a report, not a benchmark."""
    if not xs:
        return None
    ys = sorted(xs)
    k = min(len(ys) - 1, int(round(p * (len(ys) - 1))))
    return ys[k]


def one(variant: str, seed: int, m_risk: float, L_per: int,
        arm: str = 'unsafe+interval7') -> dict:
    """One campaign of the method, reduced to the two questions asked here.

    ``m_risk`` is accepted and ignored: the condition that used it now fires when
    a planned day lies past its last admissible day, and has no threshold.
    """
    knobs = dict(replan_max_interval=L_per)
    knobs.update(ARMS[arm])
    cfg = Config(scenario=VARIANTS[variant], policy=PolicyConfig(**knobs),
                 seed=seed)
    strategy = next(s for s in strategies() if s.name == METHOD)
    world = World(cfg)
    # every compartment is followed in the trace: the wait of a task is measured
    # from the day the window reaches it, and that is a per-compartment fact
    run = OnlineRunner(cfg, world, strategy, trace=world.ids).run()
    s = cfg.scenario

    solves = {e['day']: e for e in run.solver_log}
    days = sorted(solves)
    caused = []
    for d in days:
        r = solves[d].get('reasons', '')
        margin, periodic = 'margin' in r, 'periodic' in r
        caused.append('both' if (margin and periodic) else
                      'margin' if margin else
                      'periodic' if periodic else 'other')
    gaps = [b - a for a, b in zip(days, days[1:])]
    first = days[0] if days else None

    # The days a task could actually be placed on, per compartment and day, read
    # off the trace: the interval speaks only when there is something in the
    # window to decide, so the wait worth measuring runs from that day, not from
    # the day the task was first opened -- a task may be opened long before the
    # window reaches it.
    # The days a task was there to be decided on, in the controller's own sense
    # (_partition): a task whose reference date has fallen inside the window and
    # whose late limit has not yet fallen behind it.  Anything else -- a task the
    # window has not reached, or one it has passed -- is not something the day
    # was asked to decide, so the interval does not answer for it.
    by_day = {}
    for t in run.trace:
        by_day.setdefault(t['day'], []).append(t)
    solved = set(days)
    on, overdue_age = {}, []
    prev = None
    for d in range(s.T + 1):
        if d in solved:
            prev = d
        for t in by_day.get(d, ()):
            open_day = max(d + s.lead_days, 1 if d == 0 else 0)
            window_hi = min(open_day + s.L_win - 1, s.T)
            tau0, hi = t['tau0'], t['deadline']
            if tau0 is None:
                act = False
            elif hi is not None and hi < open_day:
                act = True                              # overdue: needs the day
            else:
                act = tau0 <= window_hi                 # inside the window
            on.setdefault(t['pmec'], {})[d] = act
            if act and prev is not None and d - prev >= L_per and d not in solved:
                overdue_age.append(dict(variant=variant, seed=seed, pmec=t['pmec'],
                                        day=d, since_solve=d - prev,
                                        tau0=tau0, deadline=hi))

    # a task arrival: the first day a task of this cycle is put on the list
    arrivals, seen = [], set()
    for e in run.task_log:
        if e['action'] != 'task_added' or e['task_id'] in seen:
            continue
        seen.add(e['task_id'])
        open_day = e['day']
        in_win = [d for d in range(open_day, s.T + 1)
                  if on.get(e['pmec'], {}).get(d)]
        act_day = in_win[0] if in_win else None
        later = [d for d in days if act_day is not None and d >= act_day]
        wait = None if act_day is None or not later else later[0] - act_day
        arrivals.append(dict(variant=variant, seed=seed, pmec=e['pmec'],
                             task_id=e['task_id'], opened=open_day,
                             in_window_day=act_day, wait=wait,
                             first_solve=later[0] if later else None,
                             cause=caused[days.index(later[0])] if later else None))

    # The interval is only read when there is something to decide, so a gap may
    # exceed L^per -- but only because the tasks that were in the window left it
    # before the age limit came due.  Check that, rather than assume it: for a
    # gap from a to b, no day d at or after a + L^per may have had a task in the
    # window and still have gone unsolved.
    pend = {e['day']: e for e in run.decision_log}
    over_L_active = sum(1 for a, b in zip(days, days[1:])
                        if b - a > L_per and any(
                            d - a >= L_per and (pend.get(d) or {}).get('n_active', 0) > 0
                            for d in range(a + 1, b)))

    # What a solution actually did.  Two things it can do to a plan in force:
    # give a date to a task that had none -- an insertion, which no cheaper
    # device would object to -- or move a date the plan already held, which is
    # the thing a maintenance service feels.  A solution that did neither was
    # asked a question whose answer was already on the table.
    moved = {}
    for c in run.change_log:
        moved[c['day']] = moved.get(c['day'], 0) + 1
    dated = {}
    for pmec in {t['pmec'] for t in run.trace}:
        previous = None
        for t in sorted((t for t in run.trace if t['pmec'] == pmec),
                        key=lambda r: r['day']):
            if previous is None and t['assigned'] is not None:
                # the row of day d states the plan as the day opened, so a date
                # first seen there was given on the day before
                dated[max(0, t['day'] - 1)] = dated.get(max(0, t['day'] - 1), 0) + 1
            previous = t['assigned']
    kinds = dict(insertion=0, overhead=0, reoptimise=0)
    for d, c in zip(days, caused):
        kind = ('reoptimise' if moved.get(d) else
                'insertion' if dated.get(d) else 'overhead')
        kinds[kind] += 1
    noop = dict(margin=0, periodic=0, both=0, other=0)
    for d, c in zip(days, caused):
        if d not in moved:
            noop[c] += 1

    # how close the two conditions come: on a periodic day, when did margin fire
    m_days = [d for d, c in zip(days, caused) if 'margin' in c]
    p_days = [d for d, c in zip(days, caused) if 'periodic' in c]
    near = [min(abs(p - m) for m in m_days) for p in p_days if m_days]

    return dict(
        variant=variant, seed=seed, T=s.T, m_risk=m_risk, L_per=L_per,
        n_solves=len(days),
        n_margin=sum(1 for c in caused if c in ('margin', 'both')),
        n_periodic=sum(1 for c in caused if c in ('periodic', 'both')),
        n_both=sum(1 for c in caused if c == 'both'),
        n_margin_only=sum(1 for c in caused if c == 'margin'),
        n_periodic_only=sum(1 for c in caused if c == 'periodic'),
        first_solve=first,
        gap_min=min(gaps) if gaps else None,
        gap_median=_q(gaps, 0.5),
        gap_p90=_q(gaps, 0.9),
        gap_max=max(gaps) if gaps else None,
        n_gap_below_L=sum(1 for g in gaps if g < L_per),
        n_gap_over_L=sum(1 for g in gaps if g > L_per),
        n_gap_over_L_with_active=over_L_active,
        n_missed_deadline=len(overdue_age),
        missed=overdue_age, moved_days=sorted(moved),
        n_insertion=kinds['insertion'], n_overhead=kinds['overhead'],
        n_reoptimise=kinds['reoptimise'], n_dated=sum(dated.values()),
        n_noop=sum(noop.values()), noop_margin=noop['margin'],
        noop_periodic=noop['periodic'], noop_both=noop['both'],
        triggers=run.triggers_effective,
        **{k: run.cost.get(k) for k in
           ('total_cost', 'setup_cost', 'shift_penalty', 'interventions',
            'dispatches', 'plan_changes', 'below_ref_days', 'below_min_days',
            'unserviced_alarms', 'emergency', 'max_shift')},
        gaps=list(gaps),
        earliest_margin_after_periodic=min(near) if near else None,
        n_arrivals=len(arrivals),
        wait_median=_q([a['wait'] for a in arrivals if a['wait'] is not None], 0.5),
        wait_max=max((a['wait'] for a in arrivals if a['wait'] is not None),
                     default=None),
        arrivals=arrivals, solves=solves, caused=caused, days=days)


def report(runs: list[dict], waits: list[tuple], n_arrivals: int,
           out_md: Path, m_risk: float, L_per: int) -> None:
    """The aggregates the chapter would quote, over every campaign run here."""
    causes = [c for r in runs for c in r['caused']]
    gaps = [g for r in runs for g in r['gaps']]
    solves = len(causes)
    both = causes.count('both')
    mo = causes.count('margin')
    po = causes.count('periodic')
    over = sum(r['n_gap_over_L'] for r in runs)
    over_bad = sum(r['n_gap_over_L_with_active'] for r in runs)
    missed = sum(r['n_missed_deadline'] for r in runs)
    lines = [
        '# How the two replanning conditions divide the work',
        '',
        f'Method `{METHOD}` (conditions `margin` and `periodic`), '
        f'm^risk = {m_risk:g} days, L^per = {L_per} days, '
        f'{len(runs)} campaigns, {sum(r["T"] + 1 for r in runs)} decision days '
        f'in all.',
        '',
        '## Which condition brings a solution on',
        '',
        f'* solutions computed: **{solves}**',
        f'* margin alone: **{mo}** ({100 * mo / solves:.0f}%)',
        f'* the interval alone: **{po}** ({100 * po / solves:.0f}%)',
        f'* both on the same day: **{both}** ({100 * both / solves:.0f}%)',
        '',
        '## How far apart the solutions fall',
        '',
        f'* shortest gap: {min(gaps)} day(s); gaps of one day: '
        f'{sum(1 for g in gaps if g == 1)}',
        f'* median gap: {_q(gaps, 0.5)} days; 90th percentile: '
        f'{_q(gaps, 0.9)}; longest seen: {max(gaps)}',
        f'* gaps shorter than L^per = {L_per}: **{sum(1 for g in gaps if g < L_per)}**; '
        f'exactly {L_per}: **{sum(1 for g in gaps if g == L_per)}**; longer: '
        f'**{over}**; of those, **{over_bad}** went past the age limit while a '
        f'task stood in the window (there should be none)',
        f'* read day by day instead: a task there to be decided on, the plan '
        f'{L_per} days or more old, and no solution that day: **{missed}**',
        '',
        '## How long a task waits once it is inside the window',
        '',
        'A task is opened as soon as it is predicted to reach the alarm inside the '
        'horizon, which may be well before the window reaches it; the wait counted '
        'here runs from the first day the task could have been placed on, which is '
        'the day the interval begins to answer for it.',
        '',
        f'* tasks measured: {len(waits)}; median wait '
        f'**{_q([w for w, _ in waits], 0.5)}** days, 90th percentile '
        f'{_q([w for w, _ in waits], 0.9)}, maximum **{max(w for w, _ in waits)}** '
        f'(the interval is {L_per} days)',
    ]
    for cause in ('margin', 'periodic', 'both'):
        n = sum(1 for _, c in waits if c == cause)
        lines.append(f'* first solution after the arrival was brought on by '
                     f'`{cause}`: {n} ({100 * n / len(waits):.0f}%)')
    lines.append(f'* opened but never reached by the window while it was on the '
                 f'list: {n_arrivals - len(waits)}')
    out_md.write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


def compare(arms: dict, tasks: list[dict], out_md: Path) -> None:
    """One line per arm: what it costs, how often it solves, and what it risks."""
    keys = sorted(arms)
    head = ('arm                            solves   insert   reopt   '
            'nothing  plan moves   mean cost   below p_ref  below p_min  '
            'missed alarms   max (median) wait')
    lines = ['# Choosing the condition that stands behind the risk margin', '',
             '```', head, '```']
    for k in keys:
        rs = arms[k]
        n = sum(r['n_solves'] for r in rs)
        nn = sum(r['n_noop'] for r in rs)
        pc = sum(r['plan_changes'] or 0 for r in rs)
        cost = statistics.mean(r['total_cost'] for r in rs)
        bref = statistics.mean(r['below_ref_days'] or 0 for r in rs)
        bmin = statistics.mean(r['below_min_days'] or 0 for r in rs)
        miss = sum(r['unserviced_alarms'] or 0 for r in rs)
        w = [t['wait'] for t in tasks
             if t['arm'] == k and t['wait'] is not None]
        ins = sum(r['n_insertion'] for r in rs)
        reo = sum(r['n_reoptimise'] for r in rs)
        nud = sum(r['n_overhead'] for r in rs)
        lines.append('```\n%-29s %7d %8d %7d %8d %11d %12.0f %12.1f %12.1f '
                     '%13d %15s\n```'
                     % (k, n, ins, reo, nud, pc, cost, bref, bmin,
                        miss, f'{max(w)} ({_q(w, 0.5)})' if w else '-'))
    lines += ['',
              f'`solutions` counts the window problems solved over the campaigns '
              f'run here.  Of those, `insert` gave a date to a task that had '
              f'none; `reopt` moved a date the plan already held; `nothing` did '
              f'neither.  `plan moves` counts the moves of a planned date, the '
              f'thing a maintenance service feels; the last column is the '
              f'longest, and in brackets the median, wait of a task once the '
              f'window had reached it.']
    out_md.write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', type=int, default=10)
    ap.add_argument('--variants', nargs='*', default=sorted(VARIANTS))
    ap.add_argument('--m-risk', type=float, default=2.0)
    ap.add_argument('--L-per', type=int, default=5)
    ap.add_argument('--arms', nargs='*', default=list(ARMS),
                    help='designs to compare; see ARMS')
    ap.add_argument('--single', action='store_true',
                    help='skip the comparison and write the single-arm report')
    a = ap.parse_args()
    if not a.seeds:
        raise SystemExit('no seeds')

    OUT.mkdir(parents=True, exist_ok=True)
    arms, events, tasks, late = {k: [] for k in a.arms}, [], [], []
    for arm in a.arms:
        for v in a.variants:
            for sd in range(a.seeds):
                r = one(v, sd, a.m_risk, a.L_per, arm=arm)
                arrivals = r.pop('arrivals')
                solves, caused, days = r.pop('solves'), r.pop('caused'), r.pop('days')
                moved_set = set(r.pop('moved_days'))
                late += r.pop('missed')
                r = dict(r, arm=arm, variant=v, seed=sd, caused=caused)
                arms[arm].append(r)
                tasks += [dict(x, arm=arm) for x in arrivals]
                events += [dict(arm=arm, variant=v, seed=sd, day=d, cause=c,
                                reasons=solves[d].get('reasons', ''),
                                n_tasks=solves[d]['n_tasks'],
                                n_at_risk=solves[d]['n_at_risk'],
                                moved=d in moved_set)
                           for d, c in zip(days, caused)]
                print(f"{arm} / {v} seed {sd}: {r['n_solves']} solutions "
                      f"({r['n_noop']} without a move), cost "
                      f"{r['total_cost']:.0f}, longest gap {r['gap_max']} days")

    base = list(ARMS)[0]
    if arms[base]:
        waits = [(x['wait'], x['cause']) for x in tasks
                 if x['arm'] == base and x['wait'] is not None]
        report(arms[base], waits,
               sum(1 for x in tasks if x['arm'] == base),
               OUT / 'report.md', a.m_risk, a.L_per)
    compare(arms, tasks, OUT / 'compare.md')

    flat = [{k: v for k, v in r.items()
              if k not in ('gaps', 'arrivals', 'moved_days')}
            for arm in arms for r in arms[arm]]
    for path, data in ((OUT / 'runs.csv', flat), (OUT / 'events.csv', events),
                       (OUT / 'tasks.csv', tasks),
                       (OUT / 'too-long-a-wait.csv', late)):
        keys = sorted({k for d in data for k in d})
        with path.open('w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=keys)
            w.writeheader()
            w.writerows(data)
    print(f'\nwrote {OUT}/compare.md, report.md, runs.csv, events.csv, '
          f'tasks.csv, too-long-a-wait.csv')

if __name__ == '__main__':
    main()
