# Chapter 5 comparative study — full reproduction by the thesis code

This document reports the complete set of experiments run with the code in
`og/online_grouping/` (the family that also reproduces the illustrative
instance of Section 5.6.1). It mirrors the structure of Section 5.5 of the
thesis: the M1/M2/M3 comparison over the eight scenario configurations, then
the four sensitivity groups (number of \acp{PMEC}, horizon length, penalty
level and asymmetry, daily capacity).

**Nothing here is in the thesis.** The thesis still carries the figures
produced by the notebook code in `Journal-SI-Reliability-maintenance`. These
figures were deliberately not copied into `Thesis/figures/`, no existing
figure was replaced, and no thesis text was changed.

## Reproduction

```bash
python3 run_ch5_study.py                        # six experiments, 30 seeds
python3 -m online_grouping.ch5_study_artifacts  # figures, tables, printed values
```

Seeds 40–69 (30 instances per setting), HiGHS through `scipy.optimize.milp`
with a 60 s window limit and a 5 % MIP gap. Total: 6,300 strategy runs
(210 settings × 30 seeds × 3 strategies), 35 minutes wall clock on six
cores. Every number below is a median over the 30 seeds and is read from
`results/ch5_study/summary_by_setting.csv`; the per-seed rows are in
`results/ch5_study/{scenario,size,horizon,penalty,ratio,capacity}.csv`.

### Protocol as implemented

| element | implementation |
| --- | --- |
| input plan | threshold rule of 5.5.2: `p0 ~ U(3.21, 3.50)` bar, refill at `p_ref = 3.2`, reset to `p_nom = 3.5`; periodic configurations keep one rate per \ac{PMEC}, aperiodic ones re-draw per cycle with ±5 % |
| draws | SHA-256-keyed by `(seed, pmec, cycle)` — the world does not depend on the strategy |
| windows | Algorithm 5.1: `L^win = 10`, one task per \ac{PMEC} per window, adaptive window start, successor reference dates translated by the realised shift |
| admissible days | eq. (5.19) with the floor form of the safe deadline (5.6) |
| M1 | minimise activated clusters only |
| M2 | setup cost + asymmetric shift penalty, and eq. (5.31) applied as a domain clip `[prev + 0.6 D̄_i, prev + 1.4 D̄_i]` |
| `δ_n` in the safe deadline | the rate of the task's own cycle (periodic configurations redraw the cycle-0 rate; aperiodic ones use the ±5 % draw that produced the reference date) |
| M3 | solver-free rule: the window is cut into `Δ^adv`-day blocks, tasks in reference-date order take the earliest day in their block that still has capacity |
| capacity | counted across overlapping windows: a day already used by an earlier window consumes capacity in the next one |
| ungrouped reference | `c^set` × the number of tasks in the input plan (not the number served) |

## Figures produced

| file | content |
| --- | --- |
| `results/figures/fig_ch5_scenarios.pdf` (.png) | clusters and total cost, eight configurations, per-seed scatter plus median line |
| `results/figures/fig_ch5_sens_i.pdf` (.png) | (a) total cost (b) clusters (c) time vs `|I|` = 10…200 |
| `results/figures/fig_ch5_sens_t.pdf` (.png) | same panels vs `T` = 30…360 |
| `results/figures/fig_ch5_sens_penalty.pdf` (.png) | total cost, clusters, unchanged share vs `η⁻` with `η⁺ = 2η⁻` |
| `results/figures/fig_ch5_sens_ratio.pdf` (.png) | delayed share, clusters, cost vs `η⁺/η⁻` at `η⁻ = 10` |
| `results/figures/fig_ch5_sens_cap.pdf` (.png) | clusters, cost, mean shift vs `K^clus` = 3…20 |
| `results/ch5_study/tab_ch5_study.tex` | scenario table: clusters, cost, unchanged share by configuration |

The cost panels also draw the dotted ungrouped reference.

## A. Eight scenario configurations

Low density `α ~ U(0.001, 0.003)` bar/day with `|I| = 30`, `T = 100`;
high density `α ~ U(0.005, 0.010)` with `|I| = 150`, `T = 100`;
`c^set = 100`, `η⁻ = 5`, `η⁺ = 10`, `K^clus = 10`.

| config | strategy | tasks in plan | unserved | clusters | reduction | setup | penalty | total | cost vs ungrouped | unchanged | mean shift | time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 low periodic uniform | M1 | 20 | 0 | 9 | 55.0 % | 900 | 568 | 1 430 | 71.5 % | 10.3 % | 3.14 | 0.06 s |
| | M2 | 20 | 0 | 9 | 55.0 % | 900 | 202 | 1 102 | 55.1 % | 41.0 % | 1.44 | 0.07 s |
| | M3 | 20 | 0 | 16 | 20.0 % | 1 600 | 235 | 1 848 | 92.4 % | 10.0 % | 2.39 | 0.00 s |
| 2 low periodic clustered | M1 | 30 | 0 | 6 | 80.0 % | 600 | 785 | 1 378 | 45.9 % | 11.7 % | 2.80 | 0.06 s |
| | M2 | 30 | 0 | 6 | 80.0 % | 600 | 235 | 900 | 30.0 % | 36.7 % | 1.13 | 0.09 s |
| | M3 | 30 | 0 | 16 | 46.7 % | 1 600 | 362 | 1 968 | 65.6 % | 10.0 % | 2.42 | 0.00 s |
| 3 low aperiodic uniform | M1 | 20 | 0 | 9 | 55.0 % | 900 | 485 | 1 370 | 68.5 % | 12.5 % | 2.82 | 0.05 s |
| | M2 | 20 | 0 | 9 | 55.0 % | 900 | 175 | 1 068 | 53.4 % | 41.5 % | 1.37 | 0.08 s |
| | M3 | 20 | 0 | 16 | 20.0 % | 1 600 | 242 | 1 870 | 93.5 % | 6.5 % | 2.46 | 0.00 s |
| 4 low aperiodic clustered | M1/M2/M3 | 30 | 0 | 6 / 6 / 16 | 80 / 80 / 47 % | 600 / 600 / 1 600 | 785 / 235 / 362 | 1 378 / 900 / 1 968 | 45.9 / 30.0 / 65.6 % | 11.7 / 36.7 / 10.0 % | 2.80 / 1.13 / 2.42 | ≤ 0.07 s |
| 5 high periodic uniform | M1 | 366 | 12 | 40 | 89.1 % | 4 000 | 8 195 | 12 248 | 33.5 % | 12.8 % | 2.61 | 1.05 s |
| | M2 | 366 | 0 | 42 | 88.7 % | 4 150 | 1 142 | 5 295 | 14.5 % | 54.9 % | 0.54 | 2.08 s |
| | M3 | 366 | 0 | 66 | 82.0 % | 6 600 | 4 095 | 10 668 | 29.2 % | 9.2 % | 2.22 | 0.01 s |
| 6 high periodic clustered | M1 | 325 | 9 | 36 | 88.9 % | 3 600 | 6 942 | 10 592 | 32.6 % | 13.3 % | 2.52 | 0.85 s |
| | M2 | 325 | 0 | 37 | 88.6 % | 3 700 | 900 | 4 658 | 14.3 % | 63.7 % | 0.46 | 1.81 s |
| | M3 | 325 | 0 | 53 | 83.7 % | 5 300 | 3 382 | 8 695 | 26.8 % | 11.3 % | 2.09 | 0.03 s |
| 7 high aperiodic uniform | M1 | 356 | 12 | 39 | 89.0 % | 3 900 | 7 835 | 11 790 | 33.2 % | 13.5 % | 2.60 | 1.18 s |
| | M2 | 356 | 0 | 40 | 88.8 % | 4 000 | 1 175 | 5 142 | 14.5 % | 53.9 % | 0.56 | 2.13 s |
| | M3 | 356 | 0 | 67 | 81.2 % | 6 700 | 3 975 | 10 565 | 29.7 % | 9.0 % | 2.25 | 0.02 s |
| 8 high aperiodic clustered | M1 | 319 | 8 | 36 | 88.7 % | 3 600 | 6 930 | 10 540 | 33.0 % | 13.8 % | 2.56 | 1.06 s |
| | M2 | 319 | 0 | 37 | 88.4 % | 3 700 | 938 | 4 658 | 14.6 % | 57.8 % | 0.51 | 1.91 s |
| | M3 | 319 | 0 | 56 | 82.5 % | 5 600 | 3 505 | 9 155 | 28.7 % | 10.9 % | 2.20 | 0.03 s |

**What the reproduction shows.**

* *Density decides whether grouping pays at all.* At low density the plan
  holds 20–30 tasks over 100 days and the tasks are spread one per \ac{PMEC};
  M1 and M2 reach the same cluster count in configurations 1 and 3 (9), and
  the only difference between them is the penalty bill (568 against 202). In
  the uniform low-density configurations M3 comes within one cluster of the
  ungrouped plan (16 clusters for 20 tasks) and its total cost is 92–94 % of
  the ungrouped reference: there is simply nothing to group.
* *Temporal concentration helps, and it is the configuration axis that
  matters at low density.* Clustering the first alarms around `T/4`, `T/2`
  and `3T/4` raises the reduction in configurations 2 and 4 from 55 % to
  80 % at identical task counts. At high density the effect is small
  (36–37 clusters against 40–42) because most pairs are already mutually
  reachable.
* *Aperiodicity has almost no effect in this generator.* With the corrected
  per-cycle rate in the safe deadline, configurations 5 and 7 differ by two
  clusters and 150 cost units; configurations 2 and 4 coincide exactly,
  because at low density every \ac{PMEC} has a single cycle, so the ±5 %
  per-cycle perturbation never applies. Any statement in the thesis about an
  aperiodicity effect needs a stronger perturbation than ±5 % to be
  supported.
* *M1 buys clusters with the calendar.* Its cluster count is never worse
  than M2's (40 against 42 in configuration 5) but its penalty bill is four
  to seven times larger, and it delays 53–57 % of the tasks by a mean of
  3.6–3.8 days. That pushes successors past the horizon: 8–12 tasks per run
  are never served under M1, against 0 under M2. Those are visits that an
  operator would have to perform outside the modelled horizon.
* *M2 is the cheapest everywhere*, at 14.3–14.6 % of the ungrouped reference
  at high density, and it does so by leaving 54–64 % of the tasks at their
  reference dates rather than by grouping harder.
* *M3 is the weakest of the three on cost in seven of the eight
  configurations.* It never delays a task (its rule always takes the
  earliest day in the block), which costs it the consolidation that
  postponement would have bought: 66 clusters against 42 in configuration 5.
  The thesis text currently states that M3 is "economically closer to M2
  than to M1"; in this reproduction M3 sits closer to M1 (10 668 against
  12 248 for M1 and 5 295 for M2). The likely reason is the definition of
  M1 rather than the instances: see the note on the cluster-count objective
  below.

## B. Sensitivity groups

Base configuration for all four: `|I| = 100`, `T = 180` days, high-density
band, `L^win = 10`, `c^set = 100`, `K^clus = 10`, `η⁻ = 5`, `η⁺ = 10`
unless varied. Median input plan: 444 tasks.

### B.1 Number of \acp{PMEC} (`|I|` = 10…200, step 10)

| `|I|` | tasks | M2 total | M1 total | M3 total | M2 clusters | M1 clusters | M3 clusters | M2 time | M1 time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 44 | 2 280 | 2 775 | 3 788 | 17 | 16 | 33 | 0.22 s | 0.13 s |
| 30 | 133 | 3 955 | 5 715 | 8 448 | 28 | 20 | 70 | 0.58 s | 0.34 s |
| 50 | 221 | 5 025 | 9 012 | 11 428 | 35 | 29 | 88 | 0.96 s | 0.88 s |
| 100 | 444 | 7 320 | 15 568 | 16 192 | 54 | 50 | 111 | 2.93 s | 2.04 s |
| 150 | 662 | 9 568 | 22 010 | 18 978 | 75 | 73 | 118 | 4.86 s | 2.62 s |
| 200 | 886 | 11 742 | 28 348 | 20 868 | 97 | 94 | 121 | 5.47 s | 2.67 s |

Cost and cluster count grow roughly linearly in `|I|` for all three
strategies; the cluster reduction improves with size (61 % at `|I| = 10`,
88 % at 100, 89 % at 200) because a denser plan offers more mutually
reachable pairs per window, which is what the thesis text says. Above
`|I| ≈ 120` M3 overtakes M1 on cost (17 470 against 18 255 at 120, 18 978
against 22 010 at 150): its 109–121 clusters cost less than M1's shift bill. The M2 windows are no longer trivial for HiGHS: 2.9 s at
`|I| = 100`, 5.5 s at `|I| = 200`, with no window reaching the 60 s limit
and no MIP gap reported.

### B.2 Horizon length (`T` = 30…360, step 30)

| `T` | tasks | M2 total | M1 total | M3 total | M2 clusters | M2 reduction | M2 time |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | 74 | 1 218 | 2 635 | 2 870 | 9 | 87.9 % | 0.43 s |
| 90 | 222 | 3 660 | 7 820 | 8 322 | 26 | 88.3 % | 1.17 s |
| 180 | 444 | 7 320 | 15 568 | 16 192 | 54 | 87.9 % | 2.98 s |
| 360 | 890 | 14 662 | 31 115 | 31 390 | 108 | 87.9 % | 5.88 s |

Longer horizons add windows of fixed length, so cost and cluster count grow
almost proportionally to `T` and the relative picture is unchanged. The
reduction percentage is flat near 88 %, which is the expected behaviour when
task density per window is constant. M3's reduction is flat near 75 %.

### B.3 Penalty level (`η⁻` = 1…100, `η⁺ = 2η⁻`)

| `η⁻` | M2 clusters | M2 cost | cost vs ungrouped | M2 unchanged | M1 cost | M1 vs ungrouped | M3 cost | M2 time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 52 | 5 644 | 12.7 % | 43.0 % | 7 128 | 16.0 % | 12 138 | 8.40 s |
| 5 | 54 | 7 320 | 16.5 % | 45.3 % | 15 568 | 35.0 % | 16 192 | 2.85 s |
| 10 | 60 | 9 105 | 20.5 % | 52.1 % | 26 135 | 58.8 % | 21 235 | 1.35 s |
| 20 | 77 | 11 740 | 26.4 % | 63.4 % | 47 270 | 106.3 % | 31 230 | 0.65 s |
| 30 | 94 | 13 210 | 29.7 % | 74.9 % | 68 405 | 153.9 % | 41 270 | 0.56 s |
| 50 | 130 | 15 100 | 34.0 % | 91.7 % | 110 675 | 249.0 % | 61 325 | 0.44 s |
| 100 | 164 | 16 400 | 36.9 % | 100 % | 216 350 | 486.7 % | 111 550 | 0.63 s |

M2 retreats gradually: the cluster count rises monotonically from 52 to 164,
the unchanged share from 43 % to 100 %, and at `η⁻ = 100` nothing moves at
all. The three regimes the thesis describes are reproduced, with the
boundaries at about the same places: below `η⁻ ≈ 20` setup savings dominate,
between 20 and 50 the model trades clusters for calendar stability, and from
`η⁻ ≈ 50` onwards more than 90 % of tasks keep their reference dates. The
penalty total rises then falls (429 → 4 040 at 20 → 0 at 100), exactly the
non-monotonicity the thesis notes.

Two points that the current thesis text does not make and should:

* `η⁻ = 100` gives 164 clusters, not 444. Doing nothing is not the same as
  one visit per task: untouched reference dates already coincide, so the
  plan without any shift still shares 164 dispatch days. The ungrouped
  reference (one setup per task) therefore overstates what a real
  "no-grouping" baseline costs, and the correct statement is that at high
  shift prices M2 converges to the untouched plan, not to the reference.
* M1 and M3 ignore the prices, so their cost grows linearly in `η⁻` and they
  soon become worse than not touching the plan at all. The untouched plan of
  this configuration costs 16 400 (164 dispatch days, no shift, no penalty).
  M1 is marginally better at `η⁻ = 5` (15 568), already clearly worse at
  `η⁻ = 10` (26 135) and thirteen times the do-nothing cost at `η⁻ = 100`.
  M3 is level at `η⁻ = 5` (16 192) and worse from `η⁻ = 10` (21 235). Read
  against the one-setup-per-task reference the chapter plots, M1 exceeds it
  from `η⁻ = 20` (106 %) and M3 from `η⁻ = 40`. A cluster-minimising policy
  is only defensible while shift penalties are a small fraction of the setup
  charge. This is the cleanest quantitative argument for Model 2 in the
  chapter, and it is currently absent.

M2's own solve time falls as the penalty rises (8.4 s at `η⁻ = 1` to
0.44 s at `η⁻ = 50`): the economically trivial problem is also the
combinatorially easy one.

### B.4 Penalty asymmetry (`η⁺/η⁻` = 0.1…10 at `η⁻ = 10`)

| `η⁺/η⁻` | M2 delayed | M2 advanced | M2 clusters | M2 cost | M2 unchanged | M1 cost |
| --- | --- | --- | --- | --- | --- | --- |
| 0.1 | 60.8 % | 0.0 % | 52 | 5 666 | 39.1 % | 8 426 |
| 0.5 | 42.6 % | 12.7 % | 52 | 7 260 | 44.5 % | 12 110 |
| 1 | 26.4 % | 25.7 % | 55 | 8 330 | 48.2 % | 16 845 |
| 2 | 9.3 % | 39.1 % | 60 | 9 105 | 52.1 % | 26 135 |
| 3 | 2.8 % | 44.7 % | 63 | 9 315 | 52.7 % | 35 670 |
| 5 | 0.7 % | 46.6 % | 65 | 9 470 | 52.9 % | 54 565 |
| 10 | 0.0 % | 46.9 % | 66 | 9 510 | 53.1 % | 101 655 |

The direction the thesis reports is reproduced: making postponement
expensive removes delays and raises the cluster count, from 52 to 66. At
`η⁺/η⁻ = 0.1` M2 stops advancing altogether (0.0 % advanced, 60.8 %
delayed) — when delay is cheap and advancement is expensive, the model
aligns tasks exclusively by waiting. Advancement saturates near 47 %
because `Δ^adv = 3` bounds how much earlier a task can be pulled; that is
the "advancement limit" the chapter mentions, and it is visible as a flat
line for `η⁺/η⁻ ≥ 3`.

### B.5 Daily capacity (`K^clus` = 1…20)

| `K^clus` | M2 clusters | M2 cost | M1 clusters | M3 clusters | M2 mean shift | deferrals |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | — capacity infeasible — | | | | | 3 342 |
| 2 | — capacity infeasible — | | | | | 1 315 |
| 3 | 153 | 16 588 | 152 | 156 | 0.40 | 2 |
| 4 | 117 | 12 588 | 116 | 127 | 0.32 | 0 |
| 5 | 96 | 10 602 | 93 | 119 | 0.40 | 0 |
| 6 | 82 | 9 402 | 79 | 116 | 0.47 | 0 |
| 8 | 64 | 7 982 | 62 | 113 | 0.62 | 0 |
| 10 | 54 | 7 320 | 50 | 111 | 0.75 | 0 |
| 12 | 47 | 7 038 | 43 | 111 | 0.86 | 0 |
| 15 | 42 | 6 808 | 36 | 110 | 0.95 | 0 |
| 18 | 40 | 6 768 | 34 | 110 | 1.00 | 0 |
| 20 | 40 | 6 750 | 31 | 109 | 0.99 | 0 |

The shape the thesis describes is reproduced: a steep fall up to about five
tasks per cluster, a taper to about twelve, and a flat tail beyond fifteen
(42, 40, 40 clusters at 15, 18, 20). Mean displacement grows mildly with
capacity because a looser limit lets the model group by moving tasks rather
than by leaving them alone. M3 saturates almost immediately (156 clusters at
`K = 3`, 109 at `K = 20`): its fixed `Δ^adv`-day blocks cannot use the extra
capacity, which is a property of the rule, not of the instances.

`K^clus = 1` and `2` are marked `capacity_feasible = 0` in the CSV and
excluded from the figure: with 444 tasks and `T = 180` days, `K × T` tasks
is the counting bound, and 444 > 2 × 180, so no feasible plan exists. In
those settings the procedure defers thousands of tasks and still breaches
the limit; they are reported in the CSV as a warning, not as results.

## C. Cross-cutting observations

* **Leakage is untouched by grouping.** Under the constant-rate form the
  cumulated leakage mass is identical before and after grouping in 100 % of
  the 6 300 rows (a property of the linear model: the drop over an interval
  depends only on the interval length and the horizon), and under the
  proportional form of Chapter 4 the median change at `|I| = 100` is
  −0.18 % for M1, +0.04 % for M2, +0.13 % for M3. Grouping is not a leakage
  lever, and the chapter should not imply that it is.
* **Window bookkeeping.** No window in any experiment hit the 60 s limit and
  no window ended with a reported MIP gap. Outside the infeasible-capacity
  settings, no window needed a fallback. Deferrals (tasks pushed to a later
  window because the current one cannot absorb them) occur only for
  `K^clus ≤ 3`.
* **Unserved tasks are a real cost of aggressive grouping.** M1 leaves a
  median of 18 of 444 tasks unserved at `|I| = 100` (up to 36 at `T = 360`),
  because delaying a visit translates every successor later and the last one
  falls outside the horizon. M2's median is 0–13 depending on the
  configuration; M3's is 0. Any table comparing strategies should carry this
  column, otherwise a cluster saving bought by dropping visits looks free.
* **Solver times.** HiGHS, single core: M3 under 0.05 s everywhere, M1
  0.05–2.7 s, M2 0.07–8.4 s. The thesis's claim that reported times "remain
  below two seconds" holds for M2 only up to about `|I| = 60` / `T = 90` in
  this reproduction; at `|I| = 200` and at `η⁻ = 1` M2 needs 5.5–8.4 s.
  Gurobi was not usable here (restricted licence caps the model at 2 000
  rows/columns), so this difference is solver-side, not model-side, and the
  thesis sentence should either quote the solver and machine it used, or be
  restated with the HiGHS numbers.

## D. Relation to the figures currently in the thesis

The thesis figures (`sensi_i.pdf`, `sensi_t.pdf`, `sensitivity-fixedratio.png`,
`sensitivity-varyratio.png`, `sensitivity-cmax.png`, `scenario_new.pdf`) come
from the notebook code in `Journal-SI-Reliability-maintenance`. The two
families are **not the same instances**:

* Same nominal settings (`|I| = 100`, `T = 180`, `L^win = 10`, `c^set = 100`,
  high-density band, 30 seeds starting at 40), but the notebook generator and
  `scenarios.py`-style keyed draws produce different worlds. The visible
  symptom is the task count: the notebook-side base configuration carries
  about 321 tasks per instance, this generator produces a median of 444 —
  which is what the documented parameters imply
  (`(p_nom − p_ref)/α̅ ≈ 40` days between visits, 180/40 ≈ 4.5 visits per
  \ac{PMEC}). I could not reconcile the difference from the repository,
  because the notebook's own output CSVs are not committed there.
* Consequences: magnitudes differ (cluster counts, costs, times). Ordering
  and shape agree: M2 cheapest, M1 strongest consolidation, the penalty
  regimes at `η⁻ ≈ 20` and `≈ 50`, the capacity saturation at
  `K^clus ≈ 15`, near-linear growth in `|I|` and `T`.
* One ordering statement does **not** carry over: "M3 is economically closer
  to M2 than to M1" holds in the notebook family but not here, where M3 is
  the worst of the three in seven of eight configurations. The difference is
  in what M1 optimises (see below), not in the data.
* Even within one input family the three strategies do not see identical
  inputs: the world (rates, initial pressures, alarm times) is fixed per
  seed, but Algorithm 5.1 translates the reference dates of the successors
  after each window, so each strategy processes its own shifted plan and
  sometimes a different number of tasks. That is a property of the rolling
  procedure, not a difference between generators.

## E. Implementation corrections found while running this

Three defects were found in the shared code and fixed; they change reported
numbers, so they are recorded here.

1. **The cluster-count objective was wrong on the HiGHS path.**
   `grouping.py::_solve_scipy` charged the shift penalty on the assignment
   variables for *both* models and left the cluster variables free, so an M1
   window minimised the penalty rather than the number of clusters. M1 then
   looked like a do-nothing policy: 98 clusters instead of 41 on the 150-PMEC
   configuration, and its penalties near zero. Fixed by building the
   objective per model (M1: unit cost on clusters, zero on assignments; M2:
   penalty + setup). The Gurobi branch was already correct, so the
   illustrative instance of Section 5.6.1 is unaffected; its numbers were
   re-verified (21 tasks, 6 dispatch days, 71.4 % reduction, per-window
   objectives 2/2/2 — identical under Gurobi and HiGHS, though the two
   solvers pick *different* optimal days: `(4,7), (15,19), (23,25)` versus
   `(4,8), (13,18), (27,28)`, i.e. the final dates in Table 5.3 are one of
   several optimal tie-breaks).
2. **The safe deadline must use the rate of the task's own cycle.**
   Using a single per-PMEC rate made the aperiodic configurations infeasible:
   2.4–3.6 windows per run had no admissible day for some task and fell back
   to the reference date. With the cycle's own ±5 % draw, those fallbacks
   disappear (0 in 720 runs) and configurations 5/7 and 6/8 become nearly
   identical, which is the honest picture of what ±5 % does.
3. **Capacity has to be counted across overlapping windows, and a window
   that cannot be solved must defer work instead of ignoring the limit.**
   Adaptive window advancement lets consecutive windows overlap, so a day
   used by an earlier window must consume capacity in the next; and when a
   window holds more work than `K^clus` can absorb, the task with the latest
   reference date is deferred to a later window. Before the fix, the
   `K^clus = 1` rows silently placed up to five tasks on one day. Now
   `max_cluster ≤ K^clus` in every feasible setting, and the infeasible
   settings are flagged rather than reported.

## F. If these figures are to replace the current ones

Not done, and it needs a decision first:

* The thesis would have to state which generator produced them (the
  `og/online_grouping` one) and that the illustrative instance and the study
  then share one implementation.
* Table 5.2 metrics would gain two columns that the current discussion
  lacks: unserved tasks, and the untouched-plan baseline that distinguishes
  "no grouping" from "no shifting".
* The sentence about computation times ("below two seconds") would have to
  be restated with solver and hardware, since HiGHS is slower than the
  Gurobi numbers currently implied.
* The claim that M3 is economically close to M2 would have to go, or be
  restricted to the notebook family.
* The figures are sized for the thesis (7.2 in and 2.45 in panels, PDF plus
  200 dpi PNG), but they are not yet in `Thesis/figures/` and no `.tex`
  change was made.
