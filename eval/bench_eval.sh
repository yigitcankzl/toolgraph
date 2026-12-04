#!/bin/bash
# Dev/test evaluation of the generalization graphs, one dataset after another, under a memory cap.
cd "$(dirname "$0")"
part=$1; shift
for n in "$@"; do systemd-run --user --scope -q -p CPUQuota=100% -p MemoryMax=3G nice .venv/bin/python eval/bench.py $n eval $part; done
