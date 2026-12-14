"""A campaign in which two compartments begin to leak faster without warning.

Two compartments, mid-cycle, take a step in their leak rate -- a gasket that moves,
a seal that is disturbed. From that day the pressure falls faster, the day the plan
had chosen is no longer the day the compartment can wait until, and the procedure has
to notice it and move the work.

The environment of the thesis perturbs leak rates upwards only (a shock
multiplies the rate by 1 + u).  The point of the campaign is the half a plan drawn in
advance cannot answer: the date the plan committed to is no longer admissible,
and only a procedure that reads the records again will find that out.

    python3 -m online_grouping.rate_event_demo --seed 4
    python3 plot_trajectories.py --results results_rate_jump --assets ...
    python3 plot_grouping.py --results results_rate_jump --mode executed --assets ...
    python3 plot_grouping.py --results results_rate_jump --mode planned --decision-day ...
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from .config import Config, ScenarioConfig
from .controller import OnlineRunner, World
from .method_study import policy_config
from .plot_artifacts import Recording, write_all
from .policies import strategies

#: compartments whose rate falls, the day it falls, and the factor applied
#: compartment -> (day the rate steps up, factor applied to it).  The days put each
#: compartment mid-cycle, so that a date the plan has already committed to is what
#: the step makes impossible.
EVENTS = {'PMEC_002': (45, 6.0), 'PMEC_007': (80, 5.0)}


class Stepping(World):
    """The campaign's environment, with two compartments that leak faster on a day.

    A leak-rate event is already part of the environment: ``shocks_on`` reports
    the compartments whose rate changes on a day, and both the degradation of the
    simulation and the no-action path a forecast follows read it.  The events here
    are the deterministic, legible version of those shocks -- named compartments,
    named days, a chosen factor -- so that the figure shows one thing rather than
    whatever the seed happened to draw.
    """

    def __init__(self, cfg: Config, events: dict[str, tuple[int, float]]):
        super().__init__(cfg)
        self.events, self.done = events, set()
        self.event_log: list[dict] = []

    def shocks_on(self, day: int) -> list[tuple[str, float]]:
        out = super().shocks_on(day)
        for pmec, (when, factor) in self.events.items():
            if day == when and pmec not in self.done \
                    and not any(p == pmec for p, _ in out):
                self.event_log.append(dict(day=day, pmec=pmec, factor=factor))
                out.append((pmec, factor))
                self.done.add(pmec)
        return out


def scenario() -> ScenarioConfig:
    """Ten compartments with dense rates: work arrives often enough to group."""
    return ScenarioConfig(T=180, n_pmec=10, alpha_low=0.004, alpha_high=0.008)


def run(cfg: Config, name: str, seed: int, events: dict[str, tuple[int, float]],
        policy=None):
    strategy = next(s for s in strategies() if s.name == name)
    if policy is not None:
        cfg = replace(cfg, policy=policy)
    world = Stepping(cfg, events) if events else World(cfg)
    runner = Recording(cfg, world, strategy)
    res = runner.run()
    res.event_log = getattr(world, 'event_log', [])
    return res, runner


def describe(tag: str, res) -> None:
    c = res.cost
    days = sorted({e['executed_day'] for e in res.execution_log})
    print(f'{tag:<18} tasks {c["interventions"]:>3}  mobilizations {c["dispatches"]:>3}  '
          f'tasks/mob {c["tasks_per_dispatch"]:>4.2f}  cost {c["total_cost"]:>6.0f}  '
          f'solves {c["solver_calls"]:>3}  days below alarm {c["below_ref_days"]:>3}  '
          f'below floor {c["below_min_days"]:>2}')
    print(f'{"":<18} mobilization days: {days}')


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--seed', type=int, default=4)
    ap.add_argument('--out', type=Path, default=Path('results_rate_jump'))
    ap.add_argument('--eta-stab', type=float, default=40.0,
                    help='cost charged for moving a committed date, for the '
                         '"dates held" arm')
    ap.add_argument('--no-events', action='store_true',
                    help='same campaign, no compartment stepping up (the control)')
    args = ap.parse_args(argv)

    events = {} if args.no_events else dict(EVENTS)
    cfg = Config(scenario=scenario(), policy=policy_config(), seed=args.seed)

    s = cfg.scenario
    print(f'seed {args.seed}: {s.n_pmec} compartments, rates '
          f'{s.alpha_low}-{s.alpha_high} bar/day, horizon {s.T} days')
    print('compartments stepping up: '
          + ', '.join(f'{p} on day {d} by x{f}' for p, (d, f) in events.items()) + '\n')

    online, runner = run(cfg, 'S5_proposed', args.seed, events)
    for d in online.event_log:
        a = [r['alpha'] for r in online.truth_log
             if r['pmec'] == d['pmec'] and r['day'] < d['day']]
        b = [r['alpha'] for r in online.truth_log
             if r['pmec'] == d['pmec'] and r['day'] >= d['day']]
        print(f'  {d["pmec"]} steps up on day {d["day"]}: rate '
              f'{a[-1]:.5f} -> {b[0]:.5f} bar/day')
    print()
    describe('online (Ch.6)', online)
    held, _ = run(cfg, 'S5_full', args.seed, events,
                  policy=policy_config(eta_stab=args.eta_stab))
    describe('dates held', held)
    static, _ = run(cfg, 'S7_static', args.seed, events)
    describe('plan drawn once', static)

    fired = [e['day'] for e in online.solver_log
             if 'unsafe' in str(e.get('reasons', ''))]
    print(f'\nthe condition on the planned day fired on: {fired or "no day"}')

    print('\nwhat each arm did with the two compartments that stepped up:')
    for pmec in sorted(events):
        for tag, res in (('online  ', online), ('held    ', held),
                         ('once    ', static)):
            rows = [e for e in res.execution_log if e['pmec'] == pmec]
            when = ', '.join(f'v{e["cycle"]} on day {e["executed_day"]}'
                             f' (reference {e["reference_hat"]})' for e in rows)
            print(f'  {pmec} {tag}: {when or "no intervention"}')

    write_all(args.out, cfg, online, runner, f'rate_jump_seed{args.seed}', args.seed)


if __name__ == '__main__':
    main()
