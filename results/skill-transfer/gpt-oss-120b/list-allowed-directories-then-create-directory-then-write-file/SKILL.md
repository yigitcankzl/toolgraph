---
name: list-allowed-directories-then-create-directory-then-write-file
description: "Use when a request needs write_file: run list_allowed_directories, then create_directory, then write_file. Worked in 4 runs, e.g. Write the text 'first note' into the file /tmp/tg-skilltransfer/alpha/one/notes."
---

# list-allowed-directories-then-create-directory-then-write-file

Distilled by Toolgraph's experience memory from 4 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.create_directory needs it: Need allowed directories to validate that the target path resolves within permitted locations
2. `filesystem.create_directory`: ran before filesystem.write_file in every source run
3. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs 1435578-1796394841, 1435710-1796394857, 1435895-1796394873

## Don't

- Don't call `filesystem.list_directory` before `filesystem.create_directory`: it failed with "ENOENT: no such file or directory, scandir '/tmp/tg-skilltransfer/alpha/one'" (1435208-1796394821 step 1).

## Source runs

- `1435208-1796394821`: Write the text 'first note' into the file /tmp/tg-skilltransfer/alpha/one/notes.txt.
- `1435578-1796394841`: Write the text 'second note' into the file /tmp/tg-skilltransfer/beta/two/notes.txt.
- `1435710-1796394857`: Write the text 'third note' into the file /tmp/tg-skilltransfer/gamma/three/notes.txt.
- `1435895-1796394873`: Write the text 'fourth note' into the file /tmp/tg-skilltransfer/delta/four/notes.txt.
