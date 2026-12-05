#!/usr/bin/env bash
# MCPMark's tasks, checks and task states for eval/mcpmark_agent.py, downloaded outside the repo (untrusted code and data).
#   bash scripts/mcpmark_fetch.sh            # -> $MCPMARK_HOME (default ../extbench): mcpmark/, mcpmark-data/, venv/, container
# Needs git, curl, unzip, uv, docker. The postgres container (pgvector/pgvector:0.8.0-pg17-bookworm, MCPMark's image) listens
# on 127.0.0.1:55432 only; the five sample databases are restored in it once, as MCPMark does.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
H=${MCPMARK_HOME:-$(cd "$REPO/.." && pwd)/extbench}
COMMIT=cd45b7f57923b9b3985467f5139927575f83141c
mkdir -p "$H" && cd "$H"
[ -d mcpmark ] || git clone -q https://github.com/eval-sys/mcpmark mcpmark
git -C mcpmark fetch -q --depth 1 origin "$COMMIT" 2>/dev/null || true
git -C mcpmark checkout -q "$COMMIT"
mkdir -p mcpmark-data/fs-zips mcpmark-data/pg mcpmark-data/fs && cd mcpmark-data
for c in desktop desktop_template file_context file_property folder_structure legal_document papers student_database threestudio votenet; do
  [ -f fs-zips/$c.zip ] || curl -sf -o fs-zips/$c.zip https://storage.mcpmark.ai/filesystem/$c.zip; done
for c in employees chinook dvdrental sports lego; do
  [ -f pg/$c.backup ] || curl -sf -o pg/$c.backup https://storage.mcpmark.ai/postgres/$c.backup; done
sha256sum -c --quiet "$REPO/data/mcpmark-sha256.txt"  # the files the committed runs used
for z in fs-zips/*.zip; do ! unzip -Z1 "$z" | grep -qE '^/|\.\./' && unzip -q -o "$z" -d fs/; done
cd "$H"
[ -x venv/bin/python ] || { uv venv -q -p 3.12 venv && VIRTUAL_ENV=$H/venv uv pip install -q psycopg2-binary==2.9.13 numpy==2.5.5; }
if ! docker ps --format '{{.Names}}' | grep -qx tgx-mcpmark-pg; then
  docker run -d --name tgx-mcpmark-pg --cpus=2 --memory=3g -e POSTGRES_PASSWORD=mcpmark -e POSTGRES_USER=postgres \
    -p 127.0.0.1:55432:5432 -v "$H/mcpmark-data/pg:/backups:ro" pgvector/pgvector:0.8.0-pg17-bookworm > /dev/null
  until docker exec tgx-mcpmark-pg pg_isready -U postgres -q; do sleep 1; done; sleep 2
fi
for db in employees chinook dvdrental sports lego; do
  if [ -z "$(docker exec tgx-mcpmark-pg psql -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$db'")" ]; then
    docker exec tgx-mcpmark-pg createdb -U postgres $db && docker exec tgx-mcpmark-pg pg_restore -U postgres -d $db /backups/$db.backup; fi; done
echo "mcpmark-fetch: ok ($H)"
