---
name: list-allowed-directories-then-git-log-then-write-file
description: "Use when a request needs write_file: run list_allowed_directories, then git_log, then write_file. Worked in 6 runs, e.g. Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/la"
---

# list-allowed-directories-then-git-log-then-write-file

Distilled by Toolgraph's experience memory from 6 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: git.git_log needs it: Ensures the repo_path is within the set of directories the git server is permitted to access
2. `git.git_log`: ran before filesystem.write_file in every source run
3. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs v2-gpt-oss-120b-47-git_to_file-toolgraph, v2-gpt-oss-120b-71-git_to_file-toolgraph, v2-qwen3.6-35b-a3b-23-git_to_file-toolgraph

## Don't

- Don't call `filesystem.write_text_file` with the arguments used here: it failed with "filesystem: Tool write_text_file not found" (v2-qwen3.6-35b-a3b-23-git_to_file-toolgraph step 2).

## Source runs

- `v1-gpt-oss-120b-47-git_to_file-toolgraph`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v1-qwen3.6-35b-a3b-23-git_to_file-toolgraph`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v1-qwen3.6-35b-a3b-47-git_to_file-toolgraph`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-gpt-oss-120b-47-git_to_file-toolgraph`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-gpt-oss-120b-71-git_to_file-toolgraph`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-qwen3.6-35b-a3b-23-git_to_file-toolgraph`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
