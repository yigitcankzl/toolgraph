---
name: list-allowed-directories-then-write-file-then-git-add-then-git-commit
description: "Use when a request needs git_commit: run list_allowed_directories, then write_file, then git_add, then git_commit. Worked in 2 runs, e.g. In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and c"
---

# list-allowed-directories-then-write-file-then-git-add-then-git-commit

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.write_file needs it: Provides the list of allowed base directories so the given path can be validated against the server's access policy
2. `filesystem.write_file`: ran before git.git_commit in every source run
3. `git.git_add`: git.git_commit needs it: Changes must be staged before a commit can succeed
4. `git.git_commit` (main tool): the main tool: the call that did the task in runs v3-gpt-oss-120b-9-git_edit_commit-toolgraph, v3-gpt-oss-120b-41-git_edit_commit-toolgraph

## Source runs

- `v3-gpt-oss-120b-9-git_edit_commit-toolgraph`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
- `v3-gpt-oss-120b-41-git_edit_commit-toolgraph`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
