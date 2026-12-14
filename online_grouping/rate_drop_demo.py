"""A campaign in which two compartments seal up abruptly, and what the procedure
does about it.

The environment of the thesis perturbs leak rates upwards only (a shock
multiplies the rate by 1 + u).  A rate that falls -- a gasket seating, a flange
that stops moving -- is the other half of that story, and it is the half a plan
drawn in advance cannot answer: the work the plan scheduled is no longer needed
on the day it named.  This module runs one ten-compartment campaign with two such
drops, under the procedure of Chapter 6 and under a plan drawn once and never
re-opened, writes the artifacts of the online run for the plotting scripts, and
prints what each arm did.

    python3 -m online_grouping.rate_drop_demo --seed 4
    python3 plot_trajectories.py --results results_rate_drop --assets ...
    python3 plot_grouping.py --results results_rate_drop --mode executed --assets ...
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
#: compartment -> (day it seals, factor applied to its rate).  The two days are
#: chosen so that each compartment is mid-cycle when it seals: the work the plan
#: already dated is what becomes unnecessary.
DROPS = {'PMEC_002': (45, 0.15), 'PMEC_007': (80, 0.20)}
DROP_DAY = 45


class Sealing(World):
    """The campaign's environment, with two compartments that seal up on a day.

    A leak-rate event is already part of the environment: ``shocks_on`` reports
    the compartments whose rate changes on a day, and both the degradation of the
    simulation and the no-action path a forecast follows read it.  Shocks there
    only ever raise the rate, so a compartment that seals up is reported through
    the same channel with a factor below one.
    """

    def __init__(self, cfg: Config, drops: dict[str, tuple[int, float]],
                 day: int = 0):
        super().__init__(cfg)
        self.drops, self.day, self.done = drops, day, set()
        self.drop_log: list[dict] = []

    def shocks_on(self, day: int) -> list[tuple[str, float]]:
        out = super().shocks_on(day)
        for pmec, (when, factor) in self.drops.items():
            if day == when and pmec not in self.done \
                    and not any(p == pmec for p, _ in out):
                self.drop_log.append(dict(day=day, pmec=pmec, factor=factor))
                out.append((pmec, factor))
                self.done.add(pmec)
        return out


def scenario() -> ScenarioConfig:
    """Ten compartments with dense rates: work arrives often enough to group."""
    return ScenarioConfig(T=180, n_pmec=10, alpha_low=0.004, alpha_high=0.008)


def run(cfg: Config, name: str, seed: int, drops: dict[str, tuple[int, float]],
        day: int, policy=None):
    strategy = next(s for s in strategies() if s.name == name)
    if policy is not None:
        cfg = replace(cfg, policy=policy)
    world = Sealing(cfg, drops) if drops else World(cfg)
    runner = Recording(cfg, world, strategy)
    res = runner.run()
    res.drop_log = getattr(world, 'drop_log', [])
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
    ap.add_argument('--drop-day', type=int, default=DROP_DAY)
    ap.add_argument('--out', type=Path, default=Path('results_rate_drop'))
    ap.add_argument('--eta-stab', type=float, default=40.0,
                    help='cost charged for moving a committed date, for the '
                         '"dates held" arm')
    ap.add_argument('--no-drops', action='store_true',
                    help='same campaign, no compartment sealing up (the control)')
    args = ap.parse_args(argv)

    drops = {} if args.no_drops else dict(DROPS)
    cfg = Config(scenario=scenario(), policy=policy_config(), seed=args.seed)

    s = cfg.scenario
    print(f'seed {args.seed}: {s.n_pmec} compartments, rates '
          f'{s.alpha_low}-{s.alpha_high} bar/day, horizon {s.T} days')
    print(f'compartments sealing up: '
          + ', '.join(f'{p} on day {d} by x{f}' for p, (d, f) in drops.items()) + '\n')

    online, runner = run(cfg, 'S5_proposed', args.seed, drops, args.drop_day)
    for d in online.drop_log:
        a = [r['alpha'] for r in online.truth_log
             if r['pmec'] == d['pmec'] and r['day'] < d['day']]
        b = [r['alpha'] for r in online.truth_log
             if r['pmec'] == d['pmec'] and r['day'] >= d['day']]
        print(f'  {d["pmec"]} seals on day {d["day"]}: rate '
              f'{a[-1]:.5f} -> {b[0]:.5f} bar/day')
    print()
    describe('online (Ch.6)', online)
    held, _ = run(cfg, 'S5_full', args.seed, drops, args.drop_day,
                  policy=policy_config(eta_stab=args.eta_stab))
    describe('dates held', held)
    static, _ = run(cfg, 'S7_static', args.seed, drops, args.drop_day)
    describe('plan drawn once', static)

    print('\nwhat each arm did with the two compartments that sealed:')
    for pmec in sorted(drops):
        for tag, res in (('online  ', online), ('held    ', held),
                         ('once    ', static)):
            rows = [e for e in res.execution_log if e['pmec'] == pmec]
            when = ', '.join(f'v{e["cycle"]} on day {e["executed_day"]}'
                             f' (reference {e["reference_hat"]})' for e in rows)
            print(f'  {pmec} {tag}: {when or "no intervention"}')

    write_all(args.out, cfg, online, runner, f'rate_drop_seed{args.seed}', args.seed)


if __name__ == '__main__':
    main()
