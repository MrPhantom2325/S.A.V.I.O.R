#!/bin/bash
# Fixed VH cut-off on every pass that has a GFM comparison, two at a time (vh_cutoff_passes.py). Rerun to fill gaps.
cd "$(dirname "$0")/../.." || exit 1
D=datasets_used/03_flood_maps
O=results/flood/phase1h/vh_cutoff
mkdir -p "$O"
one() {
  ls "$1"/gfm_agreement_*.tif > /dev/null 2>&1 || return 0
  for _ in 1 2 3; do
    uv run --group flood --with pystac-client --with planetary-computer \
      python paper/flood/analysis/vh_cutoff_passes.py --pass-dir "$1" --out-dir "$O" < /dev/null && return 0
    sleep 20
  done
  echo "FAILED $1"
}
for p in $D/phase1h_kaggle/results_flood_phase1h/{cachar_may2022,cachar_jun2022_district,barak_2025}/20* \
  $D/phase1h_passes/results_flood_phase1h/upper_assam_2026/20* $D/phase1e_passes/results_flood_phase1e/assam2024/20*; do
  while [ "$(jobs -rp | wc -l)" -ge 2 ]; do sleep 1; done
  one "$p" &
done
wait
