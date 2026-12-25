"""Write the artifact directory that plot_trajectories.py and plot_grouping.py read.

Those two plotting scripts were written against the earlier monolith and take a
directory of CSVs rather than a run object.  This module runs the procedure as the
chapter states it -- ``unsafe,periodic`` triggers, ``L^per = 7``, single-threaded
solver -- and writes exactly the files those scripts expect, so the two figures can
be drawn from the procedure the results tables come from, and not from a stale run.

    python3 -m online_grouping.plot_artifacts --variant C_high_uniform --seed 13
    python3 plot_trajectories.py --results results_example --assets PMEC_006 PMEC_027
    python3 plot_grouping.py --results results_example --mode executed
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .config import Config
from .controller import OnlineRunner, World
from .experiment import VARIANTS
from .method_study import policy_config
from .policies import strategies
from .scenarios import pmec_ids


class Recording(OnlineRunner):
    """The runner, with a snapshot of the filters and of the plan each day."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.filter_rows: list[dict] = []
        self.plan_rows: list[dict] = []

    def _update_filters(self, day, obs):
        super()._update_filters(day, obs)
        for pmec in pmec_ids(self.cfg.scenario.n_pmec):
            f = self.filters.get(pmec)
            if f is None or f.mean is None:
                continue
            self.filter_rows.append(dict(
                day=day, asset=pmec, cycle=self._cycles[pmec],
                p_hat=float(f.mean[0]), alpha_hat=float(f.mean[1]),
                P_pp=float(f.cov[0, 0]), P_aa=float(f.cov[1, 1]),
                P_pa=float(f.cov[0, 1])))

    def _plan(self, day):
        super()._plan(day)
        solved = any(e['day'] == day for e in self.res.solver_log)
        for t in self.pending.values():
            if t.status != 'pending':
                continue
            self.plan_rows.append(dict(
                decision_day=day, task_id=t.task_id, asset=t.pmec,
                cycle=t.cycle, created_day=t.created_day,
                nominal_day=t.tau0, deadline=t.deadline,
                execution_day=t.assigned, status=t.status,
                solved=solved,
                margin_plan=(None if t.deadline is None or t.assigned is None
                             else t.deadline - t.assigned)))


def write(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open('w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow(r)


def leak_events(res):
    """Where the environment multiplied a compartment's leak rate.

    Derived from what the truth log records -- the leak rate and the number of
    shocks it has absorbed -- so the events need no bookkeeping of their own.
    """
    previous, out = {}, []
    for r in res.truth_log:
        pmec = r['pmec']
        before = previous.get(pmec)
        if before is not None and r['shocks'] > before['shocks']:
            out.append(dict(day=r['day'], asset=pmec, cycle=r['cycle'],
                            alpha_before=round(before['alpha'], 8),
                            alpha_after=round(r['alpha'], 8),
                            multiplier=round(r['alpha'] / before['alpha'], 3)
                            if before['alpha'] else ''))
        previous[pmec] = r
    return out


def write_all(out: Path, cfg: Config, res, runner: Recording,
              variant: str, seed: int) -> None:
    """Write the plotting artifacts of a finished run."""
    s = cfg.scenario
    out.mkdir(parents=True, exist_ok=True)
    (out / 'config.json').write_text(json.dumps(dict(
        assets=s.n_pmec, days=s.T + 1, horizon=s.T + 1, seed=seed,
        variant=variant,
        p_trigger=s.p_ref, p_safe=s.p_min, p_plan=s.p_plan, reset_pressure=s.p_nom,
        epsilon=s.epsilon, max_advance_days=s.delta_adv,
        max_delay_days=s.delta_delay, capacity=s.K_clus,
        window_days=s.L_win, lead_days=s.lead_days,
        replanning_policy='event',
        max_replan_interval=cfg.policy.replan_max_interval,
        triggers=cfg.policy.triggers,
        quantisation=cfg.policy.quantisation,
        sigma_measurement=cfg.policy.sigma_meas,
        shock_rate=cfg.policy.shock_rate,
        shock_alpha_mult=cfg.policy.shock_alpha_mult,
    ), indent=2))

    events = leak_events(res)
    write(out / 'shocks.csv',
          ['day', 'asset', 'cycle', 'alpha_before', 'alpha_after', 'multiplier'],
          events)

    # truth, as the environment records it
    truth = [dict(day=r['day'], asset=r['pmec'], cycle=r['cycle'],
                  true_pressure=round(r['pressure'], 6),
                  pre_gr_pressure=round(r['pressure'], 6),
                  true_alpha=round(r['alpha'], 8),
                  below_safe=r['below_min'], below_plan=r['below_ref'])
             for r in res.truth_log]
    write(out / 'simulation_truth.csv',
          ['day', 'asset', 'cycle', 'pre_gr_pressure', 'true_pressure',
           'true_alpha', 'below_safe', 'below_plan'], truth)

    # the record of the day, as the monitoring channel reports it: a missing
    # day is written empty, which is what the plotting script expects
    obs = [dict(day=r['day'], asset=r['pmec'],
                pressure_obs=('' if r['observation'] is None
                              else round(r['observation'], 4)))
          for r in res.truth_log]
    write(out / 'observations.csv', ['day', 'asset', 'pressure_obs'], obs)

    write(out / 'state_estimates.csv',
          ['day', 'asset', 'cycle', 'p_hat', 'alpha_hat', 'P_pp', 'P_aa', 'P_pa'],
          runner.filter_rows)

    write(out / 'executions.csv', ['day', 'asset', 'reset_pressure'],
          [dict(day=e['executed_day'], asset=e['pmec'],
                reset_pressure=s.p_nom) for e in res.execution_log])

    # one row per day: the solver log is the record of the days a window problem
    # was built and solved, and it carries the conditions that asked for it
    solved_by_day = {e['day']: str(e.get('reasons', '')) for e in res.solver_log}
    last = None
    rl = []
    active_by_day = {d['day']: d['n_active'] for d in res.decision_log}
    for day in range(s.T + 1):
        reasons = solved_by_day.get(day)
        if reasons is not None:
            last = day
        rl.append(dict(day=day, replanned=reasons is not None,
                       reasons=reasons or '',
                       active_tasks=active_by_day.get(day, ''),
                       last_solve_day=last))
    write(out / 'replanning_log.csv',
          ['day', 'replanned', 'reasons', 'active_tasks', 'last_solve_day'], rl)

    # the plan as it stood after each morning's decision
    write(out / 'plans.csv',
          ['decision_day', 'task_id', 'asset', 'cycle', 'nominal_day',
           'execution_day', 'deadline', 'status', 'solved', 'margin_plan'],
          runner.plan_rows)
    write(out / 'plan_monitoring.csv',
          ['day', 'task_id', 'asset', 'status', 'target_day', 'lower_bound',
           'margin_plan'],
          [dict(day=r['decision_day'], task_id=r['task_id'], asset=r['asset'],
                status=r['status'], target_day=r['execution_day'],
                lower_bound=r['nominal_day'], margin_plan=r['margin_plan'])
           for r in runner.plan_rows if r['execution_day'] is not None])

    # the tasks of the run, with what was known of them when they were executed.
    # The execution log is the record of what was done, so it drives the status;
    # the reference date it carries is the one that was in force when the task was
    # last solved, which is what the chapter measures a shift against.
    by_task = {e['task_id']: e for e in res.execution_log}
    last_plan = {}
    for r in runner.plan_rows:
        last_plan[r['task_id']] = r
    tasks = []
    for key, e in by_task.items():
        p = last_plan.get(key, {})
        created = e['created_day'] if e['created_day'] is not None else p.get('created_day')
        nominal = p.get('nominal_day')
        tasks.append(dict(
            task_id=key, asset=e['pmec'], cycle=e['cycle'], created_day=created,
            ready_day=nominal, nominal_day=nominal, status='EXECUTED',
            proposed_day=e['executed_day'], executed_day=e['executed_day'],
            nominal_at_last_solve=nominal,
            nominal_at_execution=(e['reference_hat'] if e['reference_hat'] is not None
                                  else nominal)))
    write(out / 'tasks.csv',
          ['task_id', 'asset', 'cycle', 'created_day', 'ready_day', 'nominal_day',
           'status', 'proposed_day', 'executed_day', 'nominal_at_last_solve',
           'nominal_at_execution'], tasks)
    print(f'{out}: {len(truth)} truth rows, {len(runner.filter_rows)} filter rows, '
          f'{len(runner.plan_rows)} plan rows, {len(tasks)} executed tasks')



def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--variant', default='C_high_uniform')
    ap.add_argument('--seed', type=int, default=13)
    ap.add_argument('--out', type=Path, default=Path('results_example'))
    ap.add_argument('--shock-rate', type=float, default=0.0,
                    help='expected leak-rate jumps per compartment-day, as in the '
                         'sensitivity variant shock0.001 of the scenario matrix')
    ap.add_argument('--shock-mult', type=float, default=None,
                    help='largest multiplier a jump can carry (uniform on [1, this])')
    args = ap.parse_args(argv)

    strategy = next(s for s in strategies() if s.name == 'S5_proposed')
    policy = policy_config()
    changes = {}
    if args.shock_rate:
        changes['shock_rate'] = args.shock_rate
    if args.shock_mult is not None:
        changes['shock_alpha_mult'] = args.shock_mult
    from dataclasses import replace
    cfg = Config(scenario=VARIANTS[args.variant],
                 policy=replace(policy, **changes) if changes else policy,
                 seed=args.seed)
    runner = Recording(cfg, World(cfg), strategy)
    res = runner.run()
    s = cfg.scenario

    out = args.out
    out.mkdir(parents=True, exist_ok=True)

    write_all(out, cfg, res, runner, args.variant, args.seed)

    events = leak_events(res)
    if events:
        print('  leaks jump: ' + ', '.join(
            f"{e['asset']} d{e['day']} x{e['multiplier']} "
            f"({e['alpha_before']:.5f} -> {e['alpha_after']:.5f} bar/day)"
            for e in events))

    print(f'wrote {out}: cost {res.cost["total_cost"]:.0f}, '
          f'{res.cost["interventions"]} tasks on {res.cost["dispatches"]} mobilizations, '
          f'{res.cost["solver_calls"]} window problems, '
          f'{sum(1 for e in res.solver_log if "unsafe" in str(e.get("reasons", "")))} '
          'brought on by the condition on the planned day')


if __name__ == '__main__':
    main()
