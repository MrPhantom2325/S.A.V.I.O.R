#!/bin/bash
# Filtered probability maps (vh_filtered_prob.py) for every pass used in the phase1h next-pass routing test.
cd "$(dirname "$0")/../.." || exit 1
D=datasets_used/03_flood_maps
O=$D/vh_cutoff_prob
one() {
  for _ in 1 2 3; do
    uv run --group flood --with pystac-client --with planetary-computer \
      python paper/flood/analysis/vh_filtered_prob.py --pass-dir "$1" --key "$2" --out-dir "$O" < /dev/null && return 0
    sleep 15
  done
  echo "FAILED $1"
}
grep -oE -- '--(eval-)?prob [^ ]*|--key [^ ]*' tools/runs/phase1h_next_pass.txt |
  awk '$1=="--key"{k=$2;next}{n=split($2,x,"/"); sub("/"x[n]"$","",$2); print $2, k}' | sort -u |
  { while read -r p k; do
      while [ "$(jobs -rp | wc -l)" -ge 2 ]; do sleep 1; done
      one "$p" "$k" &
    done; wait; }
