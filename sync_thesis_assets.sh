#!/usr/bin/env bash
# Copy generated Chapter 6 assets into the thesis repository.
# Figures and tables in the thesis are always the output of the code in this
# repository; they are never edited by hand.
set -euo pipefail
cd "$(dirname "$0")"
THESIS=${THESIS:-../thesis-overleaf}

test -d "$THESIS/Thesis/figures" || { echo "thesis figures dir missing"; exit 1; }
mkdir -p "$THESIS/Thesis/tables"

if compgen -G "results/figures/fig_ch6_*.pdf" > /dev/null; then
  cp -v results/figures/fig_ch6_*.pdf "$THESIS/Thesis/figures/"
fi
# Chapter 4 figures and tables, likewise generated only from results/ch4/.
if compgen -G "results/figures/fig_ch4_*.pdf" > /dev/null; then
  cp -v results/figures/fig_ch4_*.pdf "$THESIS/Thesis/figures/"
fi
if [ -f results/ch4/summary.json ]; then
  cp -v results/ch4/summary.json "$THESIS/Thesis/tables/ch4_summary.json"
fi
# Chapter 3 figures: the real-data extracts, never edited by hand. Only the
# three the chapter includes; fig_data_fleet.pdf stays here as a diagnostic.
for f in monitoring slopes quality; do
  test -f "results/figures/fig_data_$f.pdf" && cp -v "results/figures/fig_data_$f.pdf" "$THESIS/Thesis/figures/"
done
if [ -f results/industrial/industrial_data_summary.json ]; then
  cp -v results/industrial/industrial_data_summary.json "$THESIS/Thesis/tables/"
fi
if compgen -G "results/tables/*.tex" > /dev/null; then
  cp -v results/tables/*.tex "$THESIS/Thesis/tables/"
fi
cp -v results/main/summary.csv "$THESIS/Thesis/tables/ch6_summary_main.csv"
# rows.csv (per-seed rows, ~0.8 MB) stays in this repository; the thesis
# carries the summary so that every quoted median remains traceable
echo "assets synced to $THESIS"
