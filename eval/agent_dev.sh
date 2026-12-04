#!/bin/bash
# Dev agent runs (SIM=1, 100 dev requests) for the arms given, both models, one after another.
cd "$(dirname "$0")"
for arm in "$@"; do
  for m in qwen3.6-35b-a3b gpt-oss-120b; do SIM=1 .venv/bin/python eval/agent_eval.py $arm $m dev > /dev/null 2>&1; done
done
