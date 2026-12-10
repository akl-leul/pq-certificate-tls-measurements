#!/bin/bash
# Resume the E2 to E6 measurements. Finished jobs are skipped, so this is safe to run again after an interruption.
HERE="$(cd "$(dirname "$0")" && pwd)"
LOG="$HERE/../data/raw/run_v2.log"
# refuse to start twice
exec 9>/tmp/p2_resume.lock
flock -n 9 || { echo "already running"; exit 0; }
python3 -u "$HERE/run_experiments.py" run --workers 6 --exp E2,E3,E4,E5,E6 --out-suffix _v2 >> "$LOG" 2>&1
echo "RUN_FINISHED $(date)" >> "$LOG"
