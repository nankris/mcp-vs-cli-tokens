#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
limit=20
models=strong
while (($#)); do
  case "$1" in
    --limit) limit="${2:?missing limit}"; shift 2 ;;
    --models) models="${2:?missing model}"; shift 2 ;;
    *) echo 'Usage: ./run_all.sh [--limit N] [--models strong|cheap]' >&2; exit 2 ;;
  esac
done
python3 run.py --limit "$limit" --models "$models"
python3 analyze.py --models "$models"
if [ "$models" = strong ] && [ "$limit" = 20 ]; then python3 measure_overhead.py && python3 extra_analysis.py; fi
