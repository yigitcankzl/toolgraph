#!/usr/bin/env bash
# MCPMark's own harness on the 51 standard filesystem + postgres tasks, plain vs Toolgraph's serve.py in front of the same
# server (PREREG "MCPMark's own harness: plain vs Toolgraph in front of the same server"). Everything runs outside this repo:
#   MCPMARK_RUN   a copy of MCPMark at cd45b7f with .mcp_env (OPENAI_API_KEY, OPENAI_BASE_URL and OPENAI_API_BASE of the
#                 endpoint, POSTGRES_HOST/USERNAME/PASSWORD/DATABASE, FILESYSTEM_TEST_ROOT) and test_environments/
#   MCPMARK_VENV  a venv with MCPMark's dependencies (pyproject.toml; litellm 1.80.0)
#   TG_CODE       this repo's code at the PREREG commit (serve.py and this glue run from it); TG_PY its Python (.venv)
#   TG_STORE      a read-only copy of stores/mcpmark.rl
#   PG_PLAIN / PG_TOOLGRAPH   ports of two postgres containers (MCPMark's image, the five sample databases restored):
#                 one per arm, each running one model at a time (roles are per cluster; MCPMark's database names
#                 carry a timestamp in seconds, so two jobs on one cluster can collide)
#   bash scripts/mcpmark_official.sh job ARM SERVICE MODEL EXP   # one job, then MCPMark's resume twice (SUITE, TASKS: a test)
#   bash scripts/mcpmark_official.sh all EXP                       # filesystem: 4 jobs at once; postgres: 2 at once
#   bash scripts/mcpmark_official.sh data EXP                      # easy postgres, k=3: toolgraph on PG_TOOLGRAPH, toolgraph-data on PG_DATA
set -euo pipefail
: "${MCPMARK_RUN:?}" "${MCPMARK_VENV:?}" "${TG_CODE:?}" "${TG_PY:?}" "${TG_STORE:?}" "${PG_PLAIN:?}" "${PG_TOOLGRAPH:?}"
LOGS=${LOGS:-/tmp/tg-official-runs}
mkdir -p "$LOGS"

job() {  # ARM SERVICE MODEL EXP
  local arm=$1 svc=$2 model=$3 exp=$4 extra=() port=$PG_PLAIN
  [ "$arm" != plain ] && { extra=(--toolgraph "$TG_CODE" --python "$TG_PY" --store "$TG_STORE" --boxes "$LOGS/boxes-$exp"); port=$PG_TOOLGRAPH; }
  [ "$arm" = toolgraph-data ] && port=${PG_DATA:?}
  for pass in 1 2 3; do  # passes 2 and 3: MCPMark's resume (pipeline.py reruns only results with its retryable errors)
    POSTGRES_PORT=$port "$MCPMARK_VENV/bin/python" -I "$TG_CODE/eval/mcpmark_official.py" --mcpmark "$MCPMARK_RUN" --arm "$arm" "${extra[@]}" \
      -- --mcp "$svc" --models "openai/$model" --k "${K:-1}" --task-suite "${SUITE:-standard}" --tasks "${TASKS:-all}" --exp-name "$exp-$arm" \
      >> "$LOGS/$exp-$arm-$svc-$model.log" 2>&1 || echo "pass $pass exited $?" >> "$LOGS/$exp-$arm-$svc-$model.log"
  done
}

case "${1:-}" in
  job) job "$2" "$3" "$4" "$5" ;;
  all)
    for arm in plain toolgraph; do for m in gpt-oss-120b qwen3.6-35b-a3b; do job $arm filesystem $m "$2" & done; done
    for arm in plain toolgraph; do (job $arm postgres gpt-oss-120b "$2"; job $arm postgres qwen3.6-35b-a3b "$2") & done
    wait ;;
  data)  # PREREG "The data graph": easy postgres, k=3, toolgraph vs toolgraph-data (PG_DATA: a third container)
    for arm in toolgraph toolgraph-data; do (for m in gpt-oss-120b qwen3.6-35b-a3b; do SUITE=easy K=3 job $arm postgres $m "$2"; done) & done
    wait ;;
  *) sed -n '2,16p' "$0"; exit 1 ;;
esac
