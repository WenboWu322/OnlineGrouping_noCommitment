#!/usr/bin/env bash
# Chapter 6 experiment suite.  Every number printed in the chapter comes from
# the CSV/JSON files this script writes; nothing is entered by hand.
#
# NOTE (2026-12-11).
# This script runs the configuration the chapter now describes: the daily cycle
# that acts on the day it decides (scenario.lead_days = 0), no locks, and the
# reduced trigger set of Section 6.4.3 (policy.triggers = margin,periodic) at the
# operating point of the study.  Nothing is pinned, because nothing is out of
# date: the results under results/ and the tables in the thesis are what this
# script produces.
#
# The configuration of the previous generation is still reachable, and still
# worth a comparison rather than a rerun -- the frozen copies live under
# results_triggers/prechange_reference (960 runs) and results_triggers/*_op:
#
#   EXTRA='--set policy.triggers=initial,unassigned,overdue,margin,drift \
#          --set policy.replan_max_interval=14 scenario.lead_days=1'
#
# The locks are gone from the code, so that part of the old configuration
# can no longer be asked for.
#
# See README_triggers.md and docs/daily_cycle_and_no_locks_2026-12-11_zh.md.
#
set -euo pipefail
cd "$(dirname "$0")"
# Several plans of the window problem cost the same, and which one comes back
# depends on the order the tasks happen to be held in, which follows the
# interpreter's string hash.  Fixing the hash seed makes a run repeatable; the
# aggregate results do not depend on it.
export PYTHONHASHSEED=0
JOBS=${JOBS:-8}
SEEDS=${SEEDS:-30}
SWEEP_SEEDS=${SWEEP_SEEDS:-20}
EXTRA="${EXTRA:-}"

echo "== main comparison: 4 variants x $SEEDS seeds x all policies"
python3 -m online_grouping.experiment --seeds "$SEEDS" --jobs "$JOBS" --out results/main $EXTRA

# Sensitivity axes.  Variant D (high density, clustered) is the setting where
# consolidation matters; A is used where the effect is about information only.
declare -A SWEEPS=(
  [noise_A]='--variants A_low_uniform --set policy.sigma_meas=0.020'
  [noise_C]='--variants C_high_uniform --set policy.sigma_meas=0.020'
  [clean_A]='--variants A_low_uniform --set policy.sigma_meas=0.001 policy.p_missing=0.0 policy.quantisation=0.0'
  [missing_A]='--variants A_low_uniform --set policy.p_missing=0.20'
  [eps01_A]='--variants A_low_uniform --set scenario.epsilon=0.01'
  [eps10_A]='--variants A_low_uniform --set scenario.epsilon=0.10'
  [eps25_A]='--variants A_low_uniform --set scenario.epsilon=0.25'
  [shock_C]='--variants C_high_uniform --set policy.shock_rate=0.005'
  [shock_D]='--variants D_high_cluster --set policy.shock_rate=0.005'
  [delay3_D]='--variants D_high_cluster --set scenario.delta_delay=3'
  [delay10_D]='--variants D_high_cluster --set scenario.delta_delay=10'
  [delay20_D]='--variants D_high_cluster --set scenario.delta_delay=20'
  [adv6_D]='--variants D_high_cluster --set scenario.delta_adv=6'
  [win20_D]='--variants D_high_cluster --set scenario.L_win=20'
  [cap5_D]='--variants D_high_cluster --set scenario.K_clus=5'
  [noanchor_S5]='--variants D_high_cluster --set policy.eta_stab=0.0'
  [cap3_D]='--variants D_high_cluster --set scenario.K_clus=3'
  [jitter8_D]='--variants D_high_cluster --set scenario.cluster_jitter=8.0'
  [jitter15_D]='--variants D_high_cluster --set scenario.cluster_jitter=15.0'
  [eta20_D]='--variants D_high_cluster --set scenario.eta_plus=20.0'
)

for name in "${!SWEEPS[@]}"; do
  echo "== sweep $name"
  # shellcheck disable=SC2086
  python3 -m online_grouping.experiment ${SWEEPS[$name]} --seeds "$SWEEP_SEEDS" \
      --jobs "$JOBS" --out "results/sweep_$name" $EXTRA
done
echo "== trace for the timeline figure"
python3 -m online_grouping.experiment --dump-trace --variant D_high_cluster \
    --seed 3 --policy S5_proposed --out results/trace_run $EXTRA
cp results/trace_run/trace.csv results/trace.csv

echo "== all sweeps written under results/"
