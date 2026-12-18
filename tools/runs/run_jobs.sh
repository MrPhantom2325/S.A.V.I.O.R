#!/usr/bin/env bash
# Run each line of a job file as a shell command, N at a time (default 3).
# Usage: tools/runs/run_jobs.sh JOBFILE [N]
# (macOS xargs -I cannot take lines over 255 bytes, hence this script.)
set -u
jobs_file=$1
n=${2:-3}
while IFS= read -r line; do
  [ -z "$line" ] && continue
  while [ "$(jobs -rp | wc -l)" -ge "$n" ]; do sleep 5; done
  echo "$(date '+%H:%M:%S') start: $(echo "$line" | grep -o -- '--tag [^ ]*')"
  bash -c "$line" &
done < "$jobs_file"
wait
echo "$(date '+%H:%M:%S') all done"
