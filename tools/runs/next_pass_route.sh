#!/bin/bash
# Route on today's / recalibrated / forecast maps for all 41 next-pass pairs, three at a time. Finished pairs are skipped.
cd "$(dirname "$0")/../.." || exit 1
M=datasets_used/03_flood_maps/next_pass_maps
O=${OUT:-results/flood/phase1h/next_pass_model/routes}
for f in "$M"/*_forecast_prob_u8.tif; do
  b=$(basename "$f" _forecast_prob_u8.tif); p=${b: -17}; e=${b%_"$p"}
  while [ "$(jobs -rp | wc -l)" -ge "${JOBS:-3}" ]; do sleep 2; done
  uv run --group flood python paper/flood/analysis/next_pass_route.py --event "$e" --pair "$p" --maps "$M" --nd datasets_used/03_flood_maps/next_pass_nd --out-dir "$O" < /dev/null || echo "FAILED $b" &
done
wait
