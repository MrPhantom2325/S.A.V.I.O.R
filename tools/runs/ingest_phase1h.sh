#!/usr/bin/env bash
# Ingest the peak pass of each new event as a routable scene (auto 30 km AOI, roads as of the pass date)
set -u
R=$(cd "$(dirname "$0")/../.." && pwd)
H=$R/datasets_used/03_flood_maps/phase1h_passes/results_flood_phase1h
K=$R/datasets_used/03_flood_maps/phase1h_kaggle/results_flood_phase1h
F=$R/flood-management/data/fabdem
cd "$R/Clustering"
ing() {  # key name map dem date
  echo "=== $1"
  uv run --group flood python sar_scenes.py ingest "$3" --key "$1" --name "$2" --dem "$4" --roads-date "$5T00:00:00Z"
}
ing sar_upper_assam_2026_ne "Upper Assam, 27 July 2026 (North-East fine-tuned)" "$(ls $H/upper_assam_2026/20260727/*_disaster_map_geo.tif)" $F/fabdem_N26-27E094.tif 2026-07-27
ing sar_barak_2025_ne "Barak valley, 2 June 2025 (North-East fine-tuned)" "$(ls $K/barak_2025/20250602/*_disaster_map_geo.tif)" $F/fabdem_N24E092.tif 2025-06-02
ing sar_cachar_may2022_ne "Cachar, 23 May 2022 (North-East fine-tuned)" "$(ls $K/cachar_may2022/20220523/*_disaster_map_geo.tif)" $F/fabdem_N24E092.tif 2022-05-23
