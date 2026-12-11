# Replanning triggers — reduction of Chapter 6, Section 6.4.2

This branch state implements the reduced trigger set requested for
Section 6.4.2: a re-solve is started **only** by

| kept | code name | thesis condition | parameter |
| --- | --- | --- | --- |
| risk margin | `margin` | 4 — *small risk margin* | `policy.risk_margin_days` = m^risk |
| maximum interval | `periodic` | 6 — *maximum interval* | `policy.replan_max_interval` = L^per |

The other four conditions (1 initial plan, 2 open task, 3 retained date not
admissible, 5 drift of the reference date) are still implemented so the earlier
configuration stays reproducible and so that they can be measured against.

## What changed in the code

* `online_grouping/config.py`
  * new `TRIGGER_NAMES` / `trigger_names()` — one vocabulary, validated at
    configuration time (a typo in `policy.triggers` now raises instead of
    silently disabling everything);
  * new `PolicyConfig.triggers = 'margin,periodic'` — the new default;
  * `replan_max_interval` is now actually read (see the bug note below).
* `online_grouping/controller.py`
  * `BOOKKEEPING_TRIGGERS`, `Strategy.triggers`, `Strategy.periodic_days` →
    `None` meaning "take `policy.replan_max_interval`";
  * `_triggers()` resolves the enabled conditions; `periodic`/`daily` coarse
    modes keep their old meaning so the Chapter 5 baselines are untouched;
  * `_at_risk()` implements condition 4 for **both** a planned task
    (`deadline − planned`) and a task that has no date yet
    (`deadline − earliest feasible`). That second form is what makes the
    two-condition set operational: without it a task that enters the window is
    never scheduled, because the old condition 2 no longer fires;
  * `_trigger()` is now driven by the enabled names; `periodic` also performs
    the first solve, so condition 1 is no longer needed as a separate name;
  * each solve records `n_at_risk` and every at-risk task is appended to
    `RunResult.risk_log` (kept apart from `event_log`, which the run overwrites
    with the filter's own event classification).
* `online_grouping/policies.py` — `S5_proposed` now runs the reduced set; new
  arms `S5_full` (`initial,unassigned,overdue,margin,drift`, i.e. the method as
  it was before the reduction), `S5_margin_only`, `S5_periodic_only`.
  All event-based arms (`S3`, `S4`, `S5`, `O1`) follow `policy.triggers`,
  because Section 6.4.2 describes the trigger set of the method, not of one arm.
* `online_grouping/experiment.py` — per-run trigger diagnostics in `rows.csv`:
  `solves_by_reason` (JSON counter), `solved_days`, `solved_share`,
  `mean_gap_solves`, `max_gap_solves`, `n_at_risk_events`; the last six are in
  `KEY_METRICS`, so they also appear in `summary.csv`.  A `triggers` column
  records the set each run used.
* `online_grouping/trigger_study.py` (new) — the study driver, see below.

### Bug found and fixed

`policy.replan_max_interval` (condition 6, L^per) was declared, validated and
documented but **never read by the controller**: in `event` mode the maximum
age of the plan was not enforced at all, and the only periodic path used
`Strategy.periodic_days`, which in turn was hard-wired to 7. Condition 6 is now
enforced in `event` mode through `_max_interval()`. Any number produced before
this fix for "the plan is at most L^per days old" came from the other
conditions firing, not from the interval.

## The two units of the risk margin

`risk_margin_days` is in **days**, not bar. The admissible set is already the
pressure-based object: `deadline` is the day at which the chance-constrained
lower bound reaches `p_min`, so a slack in days is the pressure margin divided
by the estimated rate. This keeps condition 4 comparable across compartments
with different leak rates and avoids introducing a second tolerance.

## Reproducing the study

```bash
python3 -m online_grouping.trigger_study --block all --seeds 30 --grid-seeds 20 --jobs 16
# or one block at a time
python3 -m online_grouping.trigger_study --block verify
python3 -m online_grouping.trigger_study --block ablation --seeds 30
python3 -m online_grouping.trigger_study --block grid --grid-seeds 20
python3 -m online_grouping.trigger_study --block robustness --grid-seeds 20
python3 -m online_grouping.trigger_study --block timing --seeds 30
python3 -m online_grouping.trigger_study --block trace --grid-seeds 3
```

| block | question | output |
| --- | --- | --- |
| `verify` | does the new code with the old trigger set reproduce the old numbers exactly? | `results_triggers/verify/{rows,summary}.csv`, `equivalence.json` |
| `ablation` | what does dropping conditions 1/2/3/5 cost, per scenario family? | `results_triggers/ablation/{rows,summary}.csv` (paired tests of every arm vs `S5_full`) |
| `grid` | with only two knobs left, what do m^risk and L^per do? | `results_triggers/grid/{rows.csv,grid_summary.csv,json}` |
| `robustness` | does the reduced set survive worse data? | `results_triggers/robustness/{rows.csv,channel_summary.csv}` |
| `timing` | what is the same-day cycle of Section 6.4.1 worth, on its own? | `results_triggers/timing{_tag}/{rows.csv,timing_summary.csv,json}` |
| `trace` | which condition fires on which day, and for which task? | `results_triggers/trace/{decision_days.csv,risk_margin_events.csv}` |

The order of operations of the daily cycle itself, which no summary can show,
is checked by `python3 -m online_grouping.daily_cycle_check`: it watches a run,
asserts that no plan is preceded by the record of its own day and that a day
executes exactly what that day's plan placed on it, then reruns the same seed
with a one-day lead and compares the day each task was carried out.

`results_triggers/prechange_reference/` is the frozen reference for `verify`:
960 runs (4 variants × 30 seeds × 8 policies) produced by the code **before**
the reduction. It must not be regenerated with the new code, or the check loses
its meaning. It predates the daily cycle and the removal of locks as well, so
`verify` now measures those changes too and is expected to report differences;
`ablation` and `timing` are the checks to read for the current code.

The analysis of the results is in `docs/triggers_reduction_analysis_zh.md`.

## Reproducing the pre-reduction behaviour

```bash
python3 -m online_grouping.experiment --seeds 30 --jobs 16 \
    --set policy.triggers=initial,unassigned,overdue,margin,drift

# the whole Chapter 6 suite, pinned
EXTRA='--set policy.triggers=initial,unassigned,overdue,margin,drift' ./run_experiments.sh
```

Which arms move when the default changes: every `event` arm of the Chapter 6
matrix (`S3_event_ch5win`, `S4_event_riskwin`, `S5_proposed`, `O1_oracle`) --
deliberately, because §6.4.2 defines the trigger set of the method and the
information-value and oracle comparisons only mean something inside one set.
`S1_reactive`/`S6_daily` (daily), `S2_periodic` (periodic) and `S7_static`/
`O2_offline_clair` (none) are unaffected, and Chapters 4 and 5 are structurally
untouched because their studies call `grouping.solve_window` in `ch5.py` and
never reach the online controller. Every `rows.csv` now carries a `triggers`
column, so an artifact states the set it was produced with.

## The daily cycle and the removal of locks (2026-12-11)

Two things changed in the controller itself, and both are behavioural, so every
number of the Chapter 6 study moves with them:

* **The plan decides and executes on the same day.** `scenario.lead_days` is 0:
  the morning of day $d$ propagates the filters by the time update, decides, and
  the work placed on day $d$ is carried out that day, before the record of day
  $d$ is applied. `--block timing` isolates this: the same code and seeds with a
  one-day actuation lag and without one, paired per seed.
* **Nothing is locked.** `policy.lock_days`, `WindowSpec.lock_until` and the
  lock constraints of the grouping model are gone. Stability of the announced
  dates is bought with the anchoring term $\eta^{\mathrm{stab}}$ and the trigger
  conditions only. The sensitivity arm is now `noanchor_S5` (anchoring off).

`docs/daily_cycle_and_no_locks_2026-12-11_zh.md` explains the information
convention, why the record of a day is still taken after that day's work (the
exposure measures keep the Chapter 5 convention), and what `verify` means now
that these changes are in: the frozen reference predates them, so the
equivalence check describes the trigger reduction only.

## Operating point of the thesis study

The Chapter 6 text reports the method at $m^{\mathrm{risk}}=2$ days with
$L^{\mathrm{per}}=5$ days, read off the grid of Section 6.6.5 of the chapter.
Every block run at that point carries a suffix; `_op` is the generation of
numbers produced before the daily cycle and the removal of locks, **`_op2` is
the one the thesis quotes now** (see
`docs/daily_cycle_and_no_locks_2026-12-11_zh.md`):

```bash
python3 -m online_grouping.experiment --seeds 30 --jobs 18 \
        --out results/main_op2 --set policy.risk_margin_days=2 \
        --set policy.replan_max_interval=5                          # main comparison
python3 -m online_grouping.figures --results results/main_op2 --out results/main_op2/figures
python3 -m online_grouping.tex_table --results results/main_op2 --out results/tables_op2
python3 -m online_grouping.trigger_study --block ablation    --m-risk 2 --L-per 5 --tag _op2 --seeds 30 --jobs 18
python3 -m online_grouping.trigger_study --block robustness  --m-risk 2 --L-per 5 --tag _op2 --grid-seeds 20 --jobs 18
python3 -m online_grouping.trigger_study --block timing      --m-risk 2 --L-per 5 --tag _op2 --seeds 30 --jobs 18
python3 -m online_grouping.trigger_study --block grid        --m-risk 2 --L-per 5 --tag _op2 --grid-seeds 20 --jobs 18
python3 -m online_grouping.trigger_study --block trace       --m-risk 2 --L-per 5 --tag _op2 --jobs 18
python3 -m online_grouping.trigger_report --latex --tag _op2 --seeds 30 --channel-seeds 20
TAG=_op2 ./sync_thesis_assets.sh
```

`--m-risk`, `--L-per` and `--tag` are propagated to every block, so the
comparison of trigger sets, the daily-cycle comparison, the record-quality
sensitivity, the parameter sweep and the trace describe the same configuration
as the main table. `verify` refuses a non-default operating point, because its
reference was frozen at the default and predates these changes.

What the thesis reads from here:

| thesis object | source |
|---|---|
| Table 6.3 `tab:ch6-results` | `results/tables_op2/tab_ch6_main_combined.tex`, from `results/main_op2` |
| Table 6.4 `tab:unc-timing` | `results_triggers/latex/tab_ch6_timing.tex`, from `results_triggers/timing_op2` |
| Table 6.5 `tab:unc-triggers` | `results_triggers/latex/tab_ch6_triggers.tex`, from `results_triggers/ablation_op2` |
| Table 6.6 `tab:unc-channels` | `results_triggers/latex/tab_ch6_channels.tex`, from `results_triggers/robustness_op2` |
| Figure 6.3 `fig:unc-triggers` | `results_triggers/figures/fig_ch6_triggers.pdf`, from `results_triggers/grid_op2` |

`Table~\ref{tab:ch6-results}` and the tables of the trigger studies report the
mean and the median respectively, which is what their captions say; the
generator in `online_grouping/tex_table.py` writes the means.

`run_experiments.sh` now runs the whole Chapter 6 suite at that same operating
point (`EXTRA='--set policy.risk_margin_days=2 policy.replan_max_interval=5'`, or
nothing at all, since it is the default), and `sync_thesis_assets.sh` copies the
five objects above together with the per-variant and sensitivity tables from
`results/tables`. The chapter `\input`s only the combined table and the three
objects of this study, but everything under `Thesis/tables/` is now the output of
the current code, so nothing there refers to a configuration the code no longer
runs.

## Still open

* The `clean` channel of the record-quality block is far more expensive than the
  degraded channels for **both** trigger sets (a median of $10.9$k against $3$k),
  and the cost is dominated by the premium of interventions arranged outside the
  plan: about $620$ fallbacks and $20$ emergency dispatches per run, against
  fewer than twenty fallbacks and none on the noisy records. The reading given in
  the chapter is that with the noise removed the predictive variance collapses,
  the lower bound falls onto the mean and the admissible sets lose the slack the
  window problem consolidates with. It is a property of the window, not of the
  trigger set; the event classification and the filter were not touched.
* `m^{\mathrm{risk}}` defaults to 2 days, the operating point of the study.
  `verify` pins it back to 0 because the frozen reference was produced there, and
  it can no longer be read as an equivalence check: the reference predates the
  daily cycle and the removal of locks as well.
* `results_triggers/` is deliberately not wired into `sync_thesis_assets.sh`:
  the objects above are committed as generated files, so the thesis does not
  depend on a run of this repository.

## The worked example of Section 6.6.5

```bash
python3 -m online_grouping.worked_example --variant D_high_cluster --seed 3 \
        --out results_triggers/example
```

Draws `fig_ch6_example.pdf` (the figure the chapter includes as
Figure~6.3 of Section 6.6.5), together with `example_trace.csv`,
`example_events.csv` and `example_facts.json`.  The module runs the proposed
method once at the operating point above, chooses the compartment from the run
(it prefers a task whose date was moved by a solution the risk-margin condition
brought on, and among those the one that ended in the largest mobilisation), and
plots the simulated pressure, the filtered estimate with its interval, the
prediction of the chosen decision day, the corridor of admissible days, every
date the task was given and the day it was carried out.  Nothing is typed into
the figure: the text quoted in the chapter comes from `example_facts.json`.

Two things make it repeatable, and neither is a property of the study:

* several assignments of the window problem cost the same, and the one that
  comes back depends on the order the tasks are held in, which follows the
  interpreter's string hash.  `run_experiments.sh` exports `PYTHONHASHSEED=0`,
  and the module restarts itself once with that seed if it is not already set.
  Left alone, repeated runs give the same cost and the same counts, but not the
  same pairing of task to day -- which is all a figure that names a day rests on.
* `policy.solver_threads` (0 = solver's choice) is set to 1 for the figure.
  `_build` also lists the tasks of the window problem in a fixed order.
