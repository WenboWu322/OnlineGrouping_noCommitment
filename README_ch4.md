# Chapter 4 — task scheduling model: code and results

This directory contains the reproducible code behind the thesis chapter
**TASK SCHEDULING PROBLEM** (`thesis-overleaf/Thesis/chapters/TASK
SCHEDULING PROBLEM.tex`). Every number, table and figure that chapter
quotes comes from the files here; nothing is typed in by hand.

## Files

| file | what it is |
|---|---|
| `online_grouping/ch4.py` | the scheduling model itself: parameters, instance generator, the MILP in sparse row form, two solver adapters (HiGHS through `scipy.optimize.milp`, optional Gurobi), the two-stage solve, and the two operator benchmarks |
| `run_ch4_experiments.py` | runs the four experiments of the chapter (`--experiments main\|scale\|sensitivity\|leakfloor`) and writes `results/ch4/{main,scale,sensitivity,leakfloor}.csv` plus `results/ch4/summary.json` |
| `online_grouping/ch4_artifacts.py` | figures (`fig_ch4_*.pdf`) and tables (`tab_ch4_*.tex`) built only from those CSVs; also prints the values the prose quotes |
| `online_grouping/check_ch4_model.py` | checks the model-level claims of the chapter (equivalent formulations, Big-M values) and every number the chapter quotes against the CSVs; 394 checks, all passing on the committed results |

## What the code implements

`ch4.py` builds, for one instance, exactly the model of the chapter:

* variables `u_GR`, `u_RE` (start of an intervention), `s_GR`, `s_RE`
  (intervention in progress), `rep` (a repair has been completed),
  `zeta` (operational criterion exceeded), `p` (pressure) and `dp`
  (positive part of the daily pressure drop);
* rows: initial pressure, the two technician-window budgets, the pressure
  dynamics suspended while a compartment is occupied or already repaired,
  refilling restoration, repair pinning, the occupancy definition, the
  sliding-window no-overlap rows, the criterion counter and its penalty
  link, the one-row leakage linearisation and the leakage cap;
* objective: `c_GR * n_GR + c_RE * n_RE + lambda_ref * sum zeta`.

Two-stage solve: minimise cost, then minimise leakage among the
cost-optimal plans, so a leakage comparison never depends on which of
several equal-cost optima the solver happens to report.

Equivalent writings, all implemented and cross-checked by
`check_ch4_model.py`:

* no-overlap as a pairwise constraint (`compact=False`) or as a sliding
  window (`compact=True`, the default); note that the constraint forbids a
  second start *inside* the duration of the first (`t < t_p < t + d`), which
  is what the crew budget needs;
* the leakage linearisation with the Big-M binary selector
  (`drop_form='binary'`) or with the single row of the chapter
  (`drop_form='two_row'`, the default);
* the loose Big-M of the parameter table (`omega=3.6` bar) or a tight one
  (`omega=0.5` bar).

`solve_min_leakage()` drops the allowance and minimises the leaked mass
alone. It answers the feasibility question the chapter raises for the two
cells with no plan: on those instances the least attainable leakage sits
above the allowance, so the target, not the solver, is what fails.

## Running it

```bash
cd og
python run_ch4_experiments.py                 # full study, ~2-3 h on 4 cores
python run_ch4_experiments.py --quick         # smoke test, ~5 min
python -m online_grouping.ch4_artifacts       # figures and tables
python -m online_grouping.check_ch4_model     # model + number checks
```

The experiments write into `results/ch4/` as they go: an interrupted run
keeps what it computed, and rerunning the same command resumes, skipping
cells already present in the CSV. `run_ch4_experiments.py` caps each
branch-and-cut stage by a wall-clock limit (240 s for the grid and the
sensitivity study, 300 s for the scale study) and records the solver
status and the final relative gap of every solve; time-limited cells are
reported as such rather than dropped.

Solver: HiGHS through `scipy.optimize.milp`. The Gurobi adapter is kept
for a machine with a full licence; the models here exceed the size a
restricted academic licence accepts from `|I| = 5` upwards.

## Result files

* `results/ch4/main.csv` — the chapter grid: one row per
  (`|I|`, `|T|`, seed, policy, variant) with cost, leaked mass,
  intervention counts, alarms, solver status, gap and time.
* `results/ch4/scale.csv` — larger instances under a hard time limit.
* `results/ch4/sensitivity.csv` — allowance tightness, repair price,
  crew availability (including one person short of a repair crew),
  historical window, Big-M value.
* `results/ch4/leakfloor.csv` — the least attainable leakage per cell with
  the allowance dropped, and the cost of buying it.
* `results/ch4/summary.json` — medians per cell, the aggregates the
  chapter quotes.
* `results/figures/fig_ch4_{cost,leak,scale,sensitivity}.pdf`,
  `results/tables/tab_ch4_{main,scale,sensitivity}.tex`.

`../sync_thesis_assets.sh` copies the figures and the tables into the
thesis repository; the thesis never holds a hand-edited version of them.
