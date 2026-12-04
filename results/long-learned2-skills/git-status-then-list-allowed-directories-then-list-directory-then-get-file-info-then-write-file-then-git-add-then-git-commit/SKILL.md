---
name: git-status-then-list-allowed-directories-then-list-directory-then-get-file-info-then-write-file-then-git-add-then-git-commit
description: "Use when a request needs git_commit: run git_status, then list_allowed_directories, then list_directory, then get_file_info, then write_file, then git_add, then git_commit. Worked in 2 runs, e.g. In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and c"
---

# git-status-then-list-allowed-directories-then-list-directory-then-get-file-info-then-write-file-then-git-add-then-git-commit

Distilled by Toolgraph's experience memory from 2 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `git.git_status`: git.git_add needs it: Can be used after git_add to read the updated staging area (shows which files are now staged).
2. `filesystem.list_allowed_directories`: filesystem.list_directory needs it: provides the list of allowed directories so the caller can validate the 'path' argument before calling list_directory
3. `filesystem.list_directory`: ran before git.git_commit in every source run
4. `filesystem.get_file_info`: filesystem.write_file needs it: Reads metadata of the target file (if it exists) before overwriting, useful for confirming overwrite intent
5. `filesystem.write_file`: ran before git.git_commit in every source run
6. `git.git_add`: git.git_commit needs it: Changes must be staged before a commit can succeed
7. `git.git_commit` (main tool): the main tool: the call that did the task in runs v3-qwen3.6-35b-a3b-25-git_edit_commit-toolgraph, v3-qwen3.6-35b-a3b-41-git_edit_commit-toolgraph

## Source runs

- `v3-qwen3.6-35b-a3b-25-git_edit_commit-toolgraph`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
- `v3-qwen3.6-35b-a3b-41-git_edit_commit-toolgraph`: In the git repo /tmp/tg-large/repo, change README.md to say '# graph shop' and commit it with the message 'Rename shop'.
