---
name: git-log-then-write-file
description: "Use when a request needs write_file: run git_log, then write_file. Worked in 16 runs, e.g. Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/la"
---

# git-log-then-write-file

Distilled by Toolgraph's experience memory from 16 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_log`: ran before filesystem.write_file in every source run
2. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs v2-qwen3.6-35b-a3b-70-git_to_file-all, v2-qwen3.6-35b-a3b-71-git_to_file-toolgraph, v3-qwen3.6-35b-a3b-11-git_changed-toolgraph

## Don't

- Don't call `git.git_log` with the arguments used here: it failed with "Error executing tool git_log: 1 validation error for logArguments
repo_path
  Field required [type=missing, input_value={'repo': '/tmp/tg-large/repo', 'limit': 1}, input_type=dict]
    For further inf" (v3-qwen3.6-35b-a3b-11-git_changed-toolgraph step 0).

## Source runs

- `v1-gpt-oss-120b-22-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v1-gpt-oss-120b-46-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v1-gpt-oss-120b-70-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v1-qwen3.6-35b-a3b-22-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v1-qwen3.6-35b-a3b-46-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v1-qwen3.6-35b-a3b-70-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-gpt-oss-120b-22-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-gpt-oss-120b-23-git_to_file-toolgraph`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-gpt-oss-120b-46-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-gpt-oss-120b-70-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-qwen3.6-35b-a3b-22-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-qwen3.6-35b-a3b-46-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-qwen3.6-35b-a3b-47-git_to_file-toolgraph`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-qwen3.6-35b-a3b-70-git_to_file-all`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v2-qwen3.6-35b-a3b-71-git_to_file-toolgraph`: Write the subject of the latest commit in /tmp/tg-large/repo to /tmp/tg-large/last-commit.txt.
- `v3-qwen3.6-35b-a3b-11-git_changed-toolgraph`: Write the names of the files changed in the latest commit of /tmp/tg-large/repo to /tmp/tg-large/changed.txt.
