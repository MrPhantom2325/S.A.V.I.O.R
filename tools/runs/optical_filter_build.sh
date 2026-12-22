#!/bin/bash
# Build the optical-label samples for the 7 passes with a clear Sentinel-2 scene (optical_filter.py build).
cd "$(dirname "$0")/../.." || exit 1
K=datasets_used/03_flood_maps/phase1h_kaggle/results_flood_phase1h
P=datasets_used/03_flood_maps/phase1h_passes/results_flood_phase1h
O=${OUT:-datasets_used/03_flood_maps/optical_filter}
mkdir -p "$O"
while read -r base ev d; do
  [ -f "$O/${ev}__$d.npz" ] && continue
  for try in 1 2 3; do
    uv run --group flood --with pystac-client --with planetary-computer python paper/flood/analysis/optical_filter.py \
      build --pass-dir "$base/$ev/$d" --event "$ev" --date "$d" --out-dir "$O" < /dev/null && break
    sleep 60
  done
done <<LIST
$K cachar_may2022 20220429
$K cachar_jun2022_district 20220712
$K barak_2025 20250612
$P upper_assam_2026 20260604
$P upper_assam_2026 20260703
$P upper_assam_2026 20260705
$P upper_assam_2026 20260810
LIST
