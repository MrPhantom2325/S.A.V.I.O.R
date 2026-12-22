#!/bin/bash
# Normal monsoon VH per area (normal_vh.py fetch), one area after another. Rerun to fill gaps.
cd "$(dirname "$0")/../.." || exit 1
D=datasets_used/03_flood_maps
f() {
  uv run --group flood --with pystac-client --with planetary-computer python paper/flood/analysis/normal_vh.py fetch \
    --map "$(ls $D/$1/*_disaster_map_geo.tif)" --box "$2" --orbits "$3" --out-dir $D/normal_vh < /dev/null
}
f phase1h_kaggle/results_flood_phase1h/barak_2025/20250521 cachar_barak 41,77
f phase1h_passes/results_flood_phase1h/upper_assam_2026/20260604 upper_assam 4,143
f phase1e_passes/results_flood_phase1e/assam2024/20240617 assam2024 41,77,143
