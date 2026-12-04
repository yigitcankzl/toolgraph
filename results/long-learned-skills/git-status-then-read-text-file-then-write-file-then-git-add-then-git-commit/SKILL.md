---
name: git-status-then-read-text-file-then-write-file-then-git-add-then-git-commit
description: "Use when a request needs git_commit: run git_status, then read_text_file, then write_file, then git_add, then git_commit. Worked in 3 runs, e.g. In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and c"
---

# git-status-then-read-text-file-then-write-file-then-git-add-then-git-commit

Distilled by Toolgraph's experience memory from 3 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_status`: git.git_add needs it: Can be used after git_add to read the updated staging area (shows which files are now staged).
2. `filesystem.read_text_file`: ran before git.git_commit in every source run
3. `filesystem.write_file`: ran before git.git_commit in every source run
4. `git.git_add`: git.git_commit needs it: Changes must be staged before a commit can succeed
5. `git.git_commit` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-52-git_edit_commit-all, v3-gpt-oss-120b-60-git_edit_commit-all, v3-gpt-oss-120b-68-git_edit_commit-all

## Source runs

- `v3-gpt-oss-120b-52-git_edit_commit-all`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
- `v3-gpt-oss-120b-60-git_edit_commit-all`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
- `v3-gpt-oss-120b-68-git_edit_commit-all`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
