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


def _q(xs, p):
    """A percentile, the plain way: this is a report, not a benchmark."""
    if not xs:
        return None
    ys = sorted(xs)
    k = min(len(ys) - 1, int(round(p * (len(ys) - 1))))
    return ys[k]


def one(variant: str, seed: int, m_risk: float, L_per: int) -> dict:
    """One campaign of the method, reduced to the two questions asked here."""
    cfg = Config(scenario=VARIANTS[variant],
                 policy=PolicyConfig(risk_margin_days=m_risk,
                                     replan_max_interval=L_per),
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
        missed=overdue_age,
        gaps=list(gaps),
        earliest_margin_after_periodic=min(near) if near else None,
        n_arrivals=len(arrivals),
        wait_median=_q([a['wait'] for a in arrivals if a['wait'] is not None], 0.5),
        wait_max=max((a['wait'] for a in arrivals if a['wait'] is not None),
                     default=None),
        arrivals=arrivals, solves=solves, caused=caused, days=days)


def report(runs: list[dict], waits: list[tuple], out_md: Path,
           m_risk: float, L_per: int) -> None:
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
        f'{len(runs)} campaigns, {sum(r["n_solves"] for r in runs)} days of '
        f'campaign in all.',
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
                 f'list: {sum(r["n_arrivals"] for r in runs) - len(waits)}')
    out_md.write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', type=int, default=10)
    ap.add_argument('--variants', nargs='*', default=sorted(VARIANTS))
    ap.add_argument('--m-risk', type=float, default=2.0)
    ap.add_argument('--L-per', type=int, default=5)
    a = ap.parse_args()
    if not a.seeds:
        raise SystemExit('no seeds')

    rows, waits = [], []
    OUT.mkdir(parents=True, exist_ok=True)
    events, tasks = [], []
    for v in a.variants:
        for s in range(a.seeds):
            r = one(v, s, a.m_risk, a.L_per)
            arrivals = r.pop('arrivals')
            solves, caused, days = r.pop('solves'), r.pop('caused'), r.pop('days')
            rows.append(dict(r, caused=caused))
            waits += [(x['wait'], x['cause']) for x in arrivals
                      if x['wait'] is not None]
            tasks += arrivals
            events += [dict(variant=v, seed=s, day=d, cause=c,
                            reasons=solves[d].get('reasons', ''),
                            n_tasks=solves[d]['n_tasks'],
                            n_at_risk=solves[d]['n_at_risk'])
                       for d, c in zip(days, caused)]
            print(f"{v} seed {s}: {r['n_solves']} solutions, "
                  f"{r['n_margin_only']} by margin, {r['n_periodic_only']} by "
                  f"interval, {r['n_both']} by both; longest gap "
                  f"{r['gap_max']} days")

    flat = [{k: v for k, v in r.items() if k not in ('gaps', 'missed')}
            for r in rows]
    late = [m for r in rows for m in r['missed']]
    for path, data in ((OUT / 'runs.csv', flat), (OUT / 'events.csv', events),
                       (OUT / 'tasks.csv', tasks),
                       (OUT / 'too-long-a-wait.csv', late)):
        keys = sorted({k for d in data for k in d})
        with path.open('w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=keys)
            w.writeheader()
            w.writerows(data)
    report(rows, waits, OUT / 'report.md', a.m_risk, a.L_per)
    print(f'\nwrote {OUT}/runs.csv, events.csv, tasks.csv, '
          f'too-long-a-wait.csv, report.md')


if __name__ == '__main__':
    main()
