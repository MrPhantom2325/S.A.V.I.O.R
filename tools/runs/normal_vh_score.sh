#!/bin/bash
# Score the change-from-normal rule on every pass of the given areas (normal_vh.py score), two at a time.
# Usage: tools/runs/normal_vh_score.sh cachar_barak|upper_assam|assam2024 ...
cd "$(dirname "$0")/../.." || exit 1
D=datasets_used/03_flood_maps
one() {
  for _ in 1 2 3; do
    uv run --group flood --with pystac-client --with planetary-computer python paper/flood/analysis/normal_vh.py score \
      --pass-dir "$1" --box "$2" --normals $D/normal_vh --optical $D/optical_filter_v2 --cache $D/normal_vh_cache \
      --out-dir results/flood/phase1h/normal_vh < /dev/null && return 0
    sleep 15
  done
  echo "FAILED $1"
}
for box in "$@"; do
  case $box in
    cachar_barak) P="$D/phase1h_kaggle/results_flood_phase1h/cachar_may2022/20* $D/phase1h_kaggle/results_flood_phase1h/cachar_jun2022_district/20* $D/phase1h_kaggle/results_flood_phase1h/barak_2025/20*" ;;
    upper_assam) P="$D/phase1h_passes/results_flood_phase1h/upper_assam_2026/20*" ;;
    assam2024) P="$D/phase1e_passes/results_flood_phase1e/assam2024/20*" ;;
  esac
  for p in $P; do
    ls "$p"/gfm_agreement_*.tif > /dev/null 2>&1 || continue
    while [ "$(jobs -rp | wc -l)" -ge 2 ]; do sleep 1; done
    one "$p" "$box" &
  done
done
wait
