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
python3 -m online_grouping.trigger_study --block trace --grid-seeds 3
```

| block | question | output |
| --- | --- | --- |
| `verify` | does the new code with the old trigger set reproduce the old numbers exactly? | `results_triggers/verify/{rows,summary}.csv`, `equivalence.json` |
| `ablation` | what does dropping conditions 1/2/3/5 cost, per scenario family? | `results_triggers/ablation/{rows,summary}.csv` (paired tests of every arm vs `S5_full`) |
| `grid` | with only two knobs left, what do m^risk and L^per do? | `results_triggers/grid/{rows.csv,grid_summary.csv,json}` |
| `robustness` | does the reduced set survive worse data? | `results_triggers/robustness/{rows.csv,channel_summary.csv}` |
| `trace` | which condition fires on which day, and for which task? | `results_triggers/trace/{decision_days.csv,risk_margin_events.csv}` |

`results_triggers/prechange_reference/` is the frozen reference for `verify`:
960 runs (4 variants × 30 seeds × 8 policies) produced by the code **before**
the reduction. It must not be regenerated with the new code, or the check loses
its meaning.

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

## Not yet done

* The thesis text of Section 6.4.2 (and the numbers of Section 6.5) still
  describe the six-condition set. Nothing in `thesis-overleaf` was touched.
* `results_triggers/` is not wired into `sync_thesis_assets.sh` on purpose.
