# Chapter 5 comparative study reproduced by this code base

`run_ch5_study.py` runs the experiments of Section 5.5 of the thesis - the
comparison of M1, M2 and M3 over the eight scenario configurations, and the
four sensitivity sweeps - with the same implementation that reproduces the
illustrative instance of Section 5.6.1 (`online_grouping/ch5.py`).

**Status.** These figures and numbers are *not* in the thesis yet. The thesis
still carries the figures produced by the notebook code in the
`Journal-SI-Reliability-maintenance` repository. Nothing here is copied into
the thesis by `sync_thesis_assets.sh`.

## Run

```bash
python3 run_ch5_study.py                        # 30 seeds, ~35 min on 6 cores
python3 run_ch5_study.py --seeds 5 --workers 4  # smoke test
python3 -m online_grouping.ch5_study_artifacts  # figures, table, prose values
```

Rows are appended to `results/ch5_study/<experiment>.csv` as they are computed
and an interrupted run resumes where it stopped. Seeds are 40..69, the same
range the notebook study used.

## What is implemented (`online_grouping/ch5_study.py`)

* Instance generation of Section 5.5.2: initial pressure
  `U(3.21, 3.50)` bar; periodic configurations keep one rate per PMEC,
  aperiodic ones re-draw the rate per cycle with the +-5 % perturbation; the
  high-density band is `U(0.005, 0.010)` bar/day and the low-density band
  `U(0.001, 0.003)` bar/day; clustered configurations concentrate the first
  alarm of each PMEC on a Gaussian cloud around `T/4`, `T/2` or `3T/4`.
  Draws are keyed by `(seed, pmec, cycle)`, so an instance does not depend on
  the strategy that is later run on it.
* Algorithm 5.1 exactly as in `ch5.py`: windows of `L^win`, one task per PMEC
  per window, the safe deadline of eq. (5.6) in the floor form, successor
  reference-date translation, adaptive window advancement.
* M1: minimise activated clusters. M2: minimise setup cost plus the
  asymmetric shift penalty, **plus** the inter-intervention restriction
  eq. (5.31) applied by clipping the task domain to
  `[prev + 0.6 Dbar_i, prev + 1.4 Dbar_i]`, where `Dbar_i` is the mean input
  interval of the PMEC. M3: the solver-free rule of Section 5.5.1 - the
  window is cut into `Delta^adv`-day blocks and tasks in reference-date order
  take the earliest day in their block that still has capacity.
* Metrics of Table 5.2, evaluated on the completed plan with the shift
  measured against the reference date the task carried at the time its window
  was solved, plus the leakage mass under both degradation forms (reporting
  only: grouping does not price leakage).
* Two bookkeeping rules the chapter's procedure leaves open. First, capacity
  is counted across overlapping windows: adaptive window advancement lets a
  window start inside the previous one, so a day already used there arrives
  with reduced free capacity (`WindowSpec.used`). Second, a window that
  cannot be solved defers the task with the latest reference date to a later
  window and is solved again, instead of keeping the reference date and
  silently breaching `K^clus` or the safe deadline. Settings where even
  `K^clus x T` cannot hold the plan (`K^clus` = 1, 2 at the base
  configuration) are flagged `capacity_feasible = 0` and left out of the
  capacity figure.
* Sweeps: `|I|` 10..200 step 10 (T = 180), `T` 30..360 step 30 (|I| = 100),
  `eta-` in {1,2,5,10,20,30,40,50,75,100} with `eta+ = 2 eta-`,
  `eta+/eta-` in {0.1,...,10} at `eta- = 10`, `K^clus` in {1,...,20}, all at
  the high-density base configuration (|I| = 100, T = 180, c^set = 100).

## Solver note (a bug that mattered)

Windows are solved with HiGHS through `scipy.optimize.milp`. The scipy branch
of `online_grouping/grouping.py` used to charge the shift penalty on the
assignment variables for **both** objectives and left the cluster variables at
zero cost, so an M1 window was actually minimising the shift penalty rather
than the cluster count. That made M1 look like a do-nothing policy: on the
150-PMEC configuration it reported 98 clusters where it should report 41. The
objective vector is now built per model (M1: unit cost on cluster variables,
zero on assignments; M2: penalty plus setup cost). The gurobi branch was
already correct, which is why the small illustrative instance of Section 5.6.1
was unaffected; its numbers were re-verified after the fix (see README_ch5.md).

## Results

The full analysis, with the numbers for every setting, is in
`CH5_STUDY_RESULTS.md`. `results/ch5_study/summary_by_setting.csv` holds one
row per (setting, strategy) with the median of every metric over the seeds;
that file is what the analysis quotes.

## Files

| file | content |
| --- | --- |
| `online_grouping/ch5_study.py` | instance generator, the three strategies, the metric block |
| `run_ch5_study.py` | batch driver: six experiments, resumable CSVs |
| `online_grouping/ch5_study_artifacts.py` | figures `fig_ch5_{scenarios,sens_i,sens_t,sens_penalty,sens_ratio,sens_cap}.pdf`, `tab_ch5_study.tex`, and the values quoted in the analysis |
| `results/ch5_study/{scenario,size,horizon,penalty,ratio,capacity}.csv` | one row per (setting, seed, strategy) |
| `results/ch5_study/summary.json` | run inventory: rows, settings, seeds per experiment |
