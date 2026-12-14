# Chapter 6 — online predictive grouping under data uncertainty

Design rationale (for the author, in Chinese): which comparison isolates which
design choice, why the per-seed pairing is valid, how the sensitivity sweeps are
to be read -> `docs/ch6_model_and_experiment_design_zh.md`.

This directory contains the simulation package behind Chapter 6
(`STOCHASTIC PROBLEM EXPLORATION`) of the thesis. Every number, table and
figure in that chapter is produced here; nothing is entered by hand in the
LaTeX source.

## Layout

| path | role |
| --- | --- |
| `online_grouping/config.py` | scenario, policy and configuration dataclasses; the single place where parameters live |
| `online_grouping/process.py` | local-linear-trend propagation, closed-form $h$-step mean/variance, risk-adjusted crossing times |
| `online_grouping/filter.py` | recursive filter, robust event classification (reset / shock / outlier), covariance inflation |
| `online_grouping/scenarios.py` | world generator, seeded shocks, missing-data and outlier channels, realised (truth) plan |
| `online_grouping/grouping.py` | window grouping MILP of Chapter 5 (Models 1 and 2), anchoring of announced dates, greedy fallback |
| `online_grouping/controller.py` | rolling campaign: daily cycle of Section 6.4.1 (morning time update -> trigger -> solve -> dispatch of the current day), trigger conditions, fallbacks |
| `online_grouping/controller.py` | rolling loop: observe, filter, create tasks, trigger, solve, commit, execute |
| `online_grouping/policies.py` | the compared strategies S1–S7, O1, O2 |
| `online_grouping/metrics.py` | cost and safety metrics, calibration (PICP), paired Wilcoxon statistics, regret |
| `online_grouping/experiment.py` | experiment driver, writes `rows.csv`, `summary.csv`, `summary.json` |
| `online_grouping/figures.py` | vector PDF figures used by the chapter |
| `online_grouping/tex_table.py` | LaTeX tables and the list of quoted prose values |
| `run_experiments.sh` | the whole suite: main comparison plus 21 sensitivity sweeps |
| `sync_thesis_assets.sh` | copies generated figures and tables into the thesis repository |

## Regenerating everything

```bash
./run_experiments.sh > results/suite.log 2>&1      # ~45 min, 8 jobs
python3 -m online_grouping.figures --results results --out results/figures
python3 -m online_grouping.tex_table --results results/main --out results/tables
./sync_thesis_assets.sh                            # THESIS=../thesis-overleaf
```

> **Reproducibility note (2026-12-10).** The default replanning trigger set of
> Section 6.6.3 was reduced to `unsafe,periodic` (conditions 4 and 6). The
> committed `results/` artifacts, and hence the tables currently in the chapter,
> come from the previous set, so the command above no longer reproduces them.
> To reproduce what is committed, pin the old set:
>
> ```bash
> EXTRA='--set policy.triggers=initial,unassigned,overdue,unsafe,drift' \
>     ./run_experiments.sh
> ```
>
> This affects the event arms `S3_event_ch5win`, `S4_event_riskwin`,
> `S5_proposed` and `O1_oracle`; the `daily`/`periodic`/`none` arms are
> unaffected, and so are Chapters 4 and 5, whose studies go through
> `grouping.solve_window` rather than the online controller. `rows.csv` now
> carries a `triggers` column, so any artifact states the set it came from.
> Background, experiment design and results: `README_triggers.md` and
> `docs/triggers_reduction_analysis_zh.md`.

Individual commands:

```bash
# main comparison, 30 seeds
python3 -m online_grouping.experiment --seeds 30 --jobs 8 --out results/main

# one sensitivity axis
python3 -m online_grouping.experiment --variants D_high_cluster \
        --set scenario.delta_delay=10 --seeds 20 --out results/sweep_delay10_D

# a single run, with the trace used by the timeline figure
python3 -m online_grouping.experiment --dump-trace --variant D_high_cluster \
        --seed 3 --policy S5_proposed --out results/trace_run
```

Any dataclass field can be overridden with `--set section.name=value`, e.g.
`--set policy.sigma_meas=0.020`, `--set scenario.epsilon=0.10`,
`--set scenario.K_clus=3`, `--set scenario.cluster_jitter=8.0`.

## Reproducibility check of the committed artifacts

The committed `results/` tree was regenerated from scratch with the current code
(`run_experiments.sh` with a different output root, `results_repro/`), then
compared with the committed artifacts:

| Artifact | Result |
|---|---|
| `main/summary.csv` | 36 cells, identical in 67 of 69 columns; the two that differ are solver wall-clock timings |
| `sweep_*/summary.csv` (20 sweeps) | no difference outside timing columns |
| `tables/*.tex` (38 files) | identical after regeneration |
| `figures/fig_ch6_*.pdf` (4 files) | identical extracted text |
| `trace.csv` | identical |

Re-run it with:

```bash
sed 's|results/|results_repro/|g' run_experiments.sh > repro_check.sh
bash repro_check.sh > results_repro_run.log 2>&1
python3 -m online_grouping.figures --results results_repro --out results_repro/figures
python3 -m online_grouping.tex_table --results results_repro/main --out results_repro/tables
```

`results_repro/` is git-ignored; `repro_check.sh` is committed.

## Solver

Window sub-problems are the Chapter 5 MILPs. Gurobi is used while the model
fits the licence size limit; larger windows fall back to the branch-and-bound
of `scipy.optimize.milp` under the same gap tolerance and time limit, and a
greedy assignment is used if neither finds a feasible plan. The solver used
per window is recorded in the run's solver log.

## What the chapter quotes

* `results/main/summary.csv` — medians per variant and policy, and the paired
  Wilcoxon statistics against S3.
* `results/tables/tab_ch6_main_combined.tex` — Table `tab:ch6-results`.
* `results/tables/tab_ch6_paired_combined.tex` — Table `tab:ch6-paired`.
* `results/tables/tab_ch6_calibration_combined.tex` — Table `tab:ch6-calibration`.
* `results/tables/tab_ch6_sensitivity.tex` — Table `tab:ch6-sensitivity`.
* `results/tables/prose_values.txt` — every number quoted in running text.
* `results/figures/fig_ch6_policies.pdf`, `fig_ch6_calibration.pdf`,
  `fig_ch6_sensitivity.pdf`, `fig_ch6_timeline.pdf`.

## Notes on the experimental design

* The shift penalty reported in the results is evaluated against the
  *realised* alarm date of the cycle (`metrics.realized_references`), so a
  prediction error shows up in the cost instead of cancelling against the
  estimate that produced it. The objective optimised inside a window still
  uses the predicted reference date.
* Forecast horizons that contain a planned intervention are excluded from
  the calibration metrics: a refill is a structural break of the degradation
  model, not a prediction failure.
* Own refills are fed back to the filter as known process inputs; otherwise
  the filter keeps degrading a compartment that has just been refilled and
  invents duplicate tasks.
* The offline clairvoyant reference O2 (`O2_offline_clair`) separates the
  price of imperfect data from the price of rolling visibility.

## The two-policy matrix (Table 6.3 and Figure 6.5 of the chapter)

`python -m online_grouping.matrix_report` reduces `results/main_op2/rows.csv` to
the means the closing sections of Chapter 6 quote, writes the chapter's table and
figure straight into the thesis, and prints the values the running text refers to.
The two policies are `S1_reactive` (R, the reactive reference: no forecast, one
task per mobilisation) and `S5_proposed` (P). The remaining arms of the study stay
out of the chapter, and the module is deliberately small enough to read in one
sitting.

## The procedure on its own (what Chapter 6 reports now)

`python -m online_grouping.method_study` runs `S5_proposed` over the four
instances and thirty seeds at the operating point the chapter states
(`L^per = 7` days (condition 4 carries no threshold), which the module asks for explicitly rather
than relying on the module defaults), and writes

    results_method/runs.csv                 one row per run
    Thesis/tables/tab_ch6_method.tex        the measures, one column per instance
    Thesis/figures/fig_ch6_method.pdf       solves by condition, consolidation, spread over seeds
    Thesis/figures/fig_ch6_panel_{solves,consolidation,cost}.pdf
                                            the same three, as square figures for separate typesetting
    Thesis/figures/fig_ch6_predictive.pdf   coverage of the bound, error of the alarm date

The study pins `policy.solver_threads = 1`.  A threaded search breaks ties
differently from run to run, and a different optimal assignment shifts the triggers
of the days that follow, so the committed artifacts are only reproducible with one
thread.  With that pinned, the run for `C_high_uniform`, seed 13 -- the one the chapter shows -- reproduces the
worked example exactly (cost 3990, 28 window problems, 26 mobilisations, 101 days
below the alarm, 3 of the 28 solutions brought on by condition 4), which is how the
figure in §6.6.5 and the study in §6.7 are known to be the same procedure at the
same parameters.  Seed 13 was chosen for the figure because it is one of the runs
in which condition 4 acts, and acts on the day the shown task is moved.  The policy comparison lives on in
`matrix_report.py` and `trigger_interplay.py`.

### Condition 4 as it now stands

Condition 4 has no threshold: a solution is computed as soon as some task's
planned day lies past the last day that task may use,
`t_n^plan > d_bar_n(epsilon)` (`Controller._unsafe_plan`).  The parameter
`policy.risk_margin_days` and the trigger name `margin` are gone; the trigger is
`unsafe`, the run records are `RunResult.unsafe_log`, and the study columns are
`solves_unsafe`, `min_plan_slack` and `days_slack_le1`.

What the committed artifacts measure at `L^per = 7`: the interval brings on 18 to
26 window problems a run, condition 4 adds 0.1 to 0.6 (it fires in 4 to 13 runs of
30, 38 times over the 120 runs), and the two never fire on the same day.  Dates
are changed 5 to 12 times a run; no run took the pressure below the floor.
`min_plan_slack` is the smallest `last admissible day - planned day` a run ever
presented, between -4 and -2 where it is negative: when the condition acts, the
estimate has usually moved several days at once.

The condition was also read over every task holding a planned day, not only the
tasks the window reaches, on 40 runs: identical fires, so the narrower check is
not missing anything the chapter promises.
### The interval condition on its own

`python -m online_grouping.interval_sweep` moves `L^per` alone over
`3, 5, 7, 10, 14` days, thirty seeds and the four instances, and writes
`results_interval/sweep.csv`, including who brought each solution on.  The
exposure is flat from 3 to 10 days (53 to 58 PMEC-days below the alarm, floor
untouched) and doubles at 14, while the effort keeps falling (51 to 12 window
problems); that is the fact the choice of seven days in §6.6.1 rests on.

### The anchoring weight, and an alternative arm

The method does not anchor announced dates: `S5_proposed` runs with
`policy.stability` off, which is the configuration the numbers of §6.7 come from,
and `S5_full` pins it on to keep the pre-reduction configuration reproducible.  The
arm with anchoring is one command away:

    PYTHONHASHSEED=0 python3 -m online_grouping.method_study \
        --eta-stab 0 --out results_method_noanchor --tables none

On the four instances the two arms agree to about one per cent on cost, on
mobilisations and on exposure, and differ on one measure: dates moved per run,
which is a third to a half higher without the term.  The worked example of §6.6.5
is more sensitive than the averages, because its story is one date being moved
once; `worked_example._build` takes `eta_stab` for the same reason.

### The instance the chapter shows end to end (§6.7.2)

`python -m online_grouping.plot_artifacts --variant C_high_uniform --seed 13`
runs the procedure once, at the operating point of the study, and writes the
directory (`results_example/`) that the two plotting scripts of the repository
take: `plot_trajectories.py` and `plot_grouping.py`.  The adapter is a subclass of
`OnlineRunner`, so what it records is the run of the chapter and not a re-reading
of an old artifact directory.

```
python3 -m online_grouping.plot_artifacts --variant C_high_uniform --seed 13
# the filtered estimate against the reports; the simulated pressure is not drawn
python3 plot_trajectories.py --results results_example \
    --assets PMEC_006 PMEC_014 PMEC_018 PMEC_027 \
    --show-replanning \
    --out ../thesis-overleaf/Thesis/figures/fig_ch6_example_trajectories.png
# ten of the thirty compartments: the whole site does not read on a page
python3 plot_grouping.py --results results_example --mode executed \
    --assets PMEC_003 PMEC_006 PMEC_010 PMEC_012 PMEC_014 PMEC_015 PMEC_018 \
             PMEC_021 PMEC_027 PMEC_028 \
    --figsize 8.5 7.5 \
    --out ../thesis-overleaf/Thesis/figures/fig_ch6_example_grouping.png
```

`plot_grouping.py` gained `--figsize W H`, because the default canvas is wide and
the letters come out small once the file is scaled into a page, and `--assets ...`,
because thirty rows of compartments do not read on one page.  `--decision-day` takes
a list, so a local view can span several solves: one solve dates only its own window,
which covers too little to read, and a longer span therefore means more solves rather
than a longer window.  Each solve's dates keep the colour of their movement and take a
rim of their own, named in the legend, and a compartment keeps one row with its solves
spread a little vertically.  All three options keep the previous behaviour when
omitted.  The ten compartments drawn are the six served on day 34 plus the four that
most often share a day with them.

Seed 13 was chosen because the first trigger condition acts in it (three re-solves, on
days 29, 87 and 166 of 28), and because the six compartments it places on day 34 show
the two directions of the shift at once.

### A campaign where two compartments suddenly leak faster (`rate_event_demo.py`)

The environment perturbs leak rates upwards only: `shocks_on` reports a
multiplier `1 + u`.  A rate that falls -- a flange that stops moving -- is the
other half of that story, and the one a plan drawn in advance cannot answer.
`python3 -m online_grouping.rate_event_demo` runs a ten-compartment campaign in
which two compartments multiply their rate mid-cycle, writes the artifacts of the
online run (`results_rate_jump/`), and prints three arms:

* **online (Ch. 6)** -- the procedure as the chapter states it;
* **dates held** -- the same procedure with committed dates anchored
  (`S5_full`, `--eta-stab`), which stands for a plan that keeps the dates it gave;
* **plan drawn once** (`S7_static`) -- reported for completeness only: it never
  re-plans, serves half the tasks and leaves the floor breached, so it is not a
  fair comparator and should not be quoted.

Seed 7, PMEC_002 x6 on day 45 (0.00429 -> 0.0258 bar/day) and PMEC_007 x5 on day 80
(0.00444 -> 0.0222): online 36 tasks on 16 mobilizations, cost 2330, 24 window
problems; dates held 37 tasks on 22 mobilizations, cost 2770, 68 window problems.
The same campaign without the two events: 36 tasks on 15 mobilizations, cost 2130.

Two things worth knowing before quoting this.  The condition on the planned day
never fires in this campaign: the jump is caught the next morning by the filter and
by the interval, which together pull the work forward (PMEC_002 is served on day 55
against day 63 had nothing happened, PMEC_007 on day 95 against day 117).  And
the pull forward is not free in a different way than one might expect: the campaign
gains only one compartment-day below the alarm (47 against 46), but the two jumped
compartments come down to 3.065 bar against 3.178 in the control -- the exposure is
the same in days and far closer to the floor in level.  Mobilizations go from 15 to
16 and cost from 2010 to 2330.
