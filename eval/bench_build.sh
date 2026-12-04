#!/bin/bash
# Builds the generalization graphs (bench.py), small catalogs first. Logs in bench/logs/.
cd "$(dirname "$0")"
mkdir -p bench/logs
for spec in "$@"; do
  name=${spec%:*}; arm=${spec#*:}
  .venv/bin/python eval/bench.py $name build $arm > bench/logs/$name-$arm.log 2>&1 &
done
wait
