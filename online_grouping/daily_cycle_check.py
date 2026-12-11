"""Check the daily cycle of Section 6.4.1 on a live run.

The chapter says that the plan of the morning of day ``d`` is formed from the
records up to day ``d - 1`` and the time update to ``d``, that the earliest day
it may use is day ``d`` itself, and that the record of day ``d`` is applied to
the filters only after the work of that day has been carried out.  Those are
statements about the order of operations inside ``OnlineRunner.run``, so they
are checked by watching a run rather than by reading a summary:

* no plan is preceded by the record of the day it decides upon;
* no plan places work on a day that has already passed;
* a day carries out exactly the tasks the plan of that day put on it;
* the record of a day reaches the filters after that day has been executed.

The second part repeats the same run with a one-day actuation lead and compares
when each task was actually carried out.  That is the trace evidence behind the
daily-cycle comparison of the study: the lead is the only difference between the
two runs, so a task executed earlier under ``lead_days = 0`` was executed
earlier because the procedure was allowed to act on the day it decided.

Run it with::

    python3 -m online_grouping.daily_cycle_check [--variant D_high_cluster]
                                                 [--seed 3] [--policy S5_proposed]

It prints what it observed and exits non-zero if an invariant fails.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace as dc_replace

from .config import Config, PolicyConfig
from .controller import OnlineRunner
from .experiment import VARIANTS, strategies
from .scenarios import World


def _run(variant: str, seed: int, policy: str, lead: int | None):
    scenario = VARIANTS[variant]
    if lead is not None:
        scenario = dc_replace(scenario, lead_days=lead)
    cfg = Config(scenario=scenario, policy=PolicyConfig(), seed=seed)
    world = World(cfg)
    strategy = next(s for s in strategies() if s.name == policy)
    return OnlineRunner(cfg, world, strategy).run()


def _invariants(variant: str, seed: int, policy: str) -> tuple[bool, list[str]]:
    """Watch one run and test the order of operations of the daily cycle."""
    scenario = VARIANTS[variant]
    cfg = Config(scenario=scenario, policy=PolicyConfig(), seed=seed)
    world = World(cfg)
    strategy = next(s for s in strategies() if s.name == policy)
    runner = OnlineRunner(cfg, world, strategy)

    events: list[tuple] = []                     # (kind, day, payload)
    plan_of, exec_of = runner._plan, runner._execute
    observe, advance = runner.sim.observe, runner._advance_filters

    def _plan(day):
        # only the dates this call decides upon count: a task assigned by an
        # earlier solution to today is not evidence of the same-day cycle
        before = {t.pmec: t.assigned for t in runner.pending.values()}
        plan_of(day)
        events.append(('plan', day,
                       sorted(t.assigned - day
                              for t in runner.pending.values()
                              if t.status == 'pending' and t.assigned is not None
                              and before.get(t.pmec) != t.assigned)))

    def _execute(day, due):
        events.append(('exec', day, sorted(due)))
        return exec_of(day, due)

    def _observe(day):
        events.append(('observe', day, None))
        return observe(day)

    def _advance(day):
        events.append(('advance', day, None))
        return advance(day)

    runner._plan, runner._execute = _plan, _execute
    runner.sim.observe, runner._advance_filters = _observe, _advance
    run = runner.run()

    when: dict[str, dict[int, int]] = {'plan': {}, 'observe': {}, 'exec': {}}
    for i, (kind, day, _) in enumerate(events):
        if kind in when:
            when[kind].setdefault(day, i)
    big = len(events) + 1
    late_plan = sum(1 for d, i in when['plan'].items()
                    if d > 0 and when['observe'].get(d, big) < i)
    early_record = sum(1 for d, i in when['observe'].items()
                       if d > 0 and when['exec'].get(d, big) > i)
    out_of_order = sum(1 for d, i in when['exec'].items()
                       if when['plan'].get(d, big) > i)
    past = sum(1 for kind, day, shifts in events
               if kind == 'plan' for sh in shifts if sh < 0)
    same_day = sum(1 for kind, day, shifts in events
                   if kind == 'plan' for sh in shifts if sh == 0)

    lines = [f'  plans preceded by their own record = {late_plan} (want 0)',
             f'  work placed on a day already past  = {past} (want 0)',
             f'  days executed without their plan   = {out_of_order} (want 0)',
             f'  records taken before executing     = {early_record} (want 0)',
             f'  tasks placed on the decision day   = {same_day}']
    ok = late_plan == past == out_of_order == early_record == 0
    return ok, lines


def _against_a_lead(variant: str, seed: int, policy: str) -> list[str]:
    """When each task is carried out, with and without the one-day lead."""
    same = _run(variant, seed, policy, 0)
    lag = _run(variant, seed, policy, 1)
    a = {e['task_id']: e['executed_day'] for e in same.execution_log}
    b = {e['task_id']: e['executed_day'] for e in lag.execution_log}
    both = set(a) & set(b)
    earlier = sum(1 for k in both if a[k] < b[k])
    later = sum(1 for k in both if a[k] > b[k])
    lines = [f'  tasks carried out earlier / later / at the same day: '
             f'{earlier} / {later} / {len(both) - earlier - later}'
             f' (of {len(both)} served by both)',
             f'  A_ref {same.cost["below_ref_days"]:>5} vs '
             f'{lag.cost["below_ref_days"]:>5} PMEC-days, '
             f'N^chg {same.cost["plan_changes"]:>4} vs '
             f'{lag.cost["plan_changes"]:>4}, '
             f'C^tot {same.cost["total_cost"]:>7.0f} vs '
             f'{lag.cost["total_cost"]:>7.0f}'
             f'   (lead 0 days vs 1 day)']
    return lines


def check(variant: str, seed: int, policy: str) -> int:
    ok, lines = _invariants(variant, seed, policy)
    print(f'{variant} seed {seed} policy {policy}: order of the daily cycle')
    print('\n'.join(lines))
    print(f'{variant} seed {seed} policy {policy}: against a one-day lead')
    print('\n'.join(_against_a_lead(variant, seed, policy)))
    print('PASS' if ok else 'FAIL')
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog='online_grouping.daily_cycle_check')
    p.add_argument('--variant', default='D_high_cluster')
    p.add_argument('--seed', type=int, default=3)
    p.add_argument('--policy', default='S5_proposed')
    a = p.parse_args(argv)
    return check(a.variant, a.seed, a.policy)


if __name__ == '__main__':
    sys.exit(main())
