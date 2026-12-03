---
name: list-allowed-directories-then-create-directory-then-write-file
description: "Use when you need to create any missing directories and write specified content to a file at a given path."
---

# list-allowed-directories-then-create-directory-then-write-file

Distilled by Toolgraph's experience memory from 4 successful runs (status: accepted). The steps come from
`(:Skill)-[:USES {i}]->(:Tool)`, each warning from an `(:AntiPattern)-[:GROUNDED_IN]->(:Run)` in the memory graph.

## Steps

1. `filesystem.list_allowed_directories`: filesystem.create_directory needs it: Need allowed directories to validate that the target path resolves within permitted locations
2. `filesystem.create_directory`: ran before filesystem.write_file in every source run
3. `filesystem.write_file` (main tool): the main tool: the call that did the task in runs 464341-1796318957, 464705-1796318975, 467111-1796319053

## Don't

- Don't call `filesystem.list_directory` before `filesystem.create_directory`: it failed with "ENOENT: no such file or directory, scandir '/tmp/tg-skilldemo/alpha/one'" (463446-1796318898 step 1).

## Source runs

- `463446-1796318898`: Write the text 'first note' into the file /tmp/tg-skilldemo/alpha/one/notes.txt.
- `464341-1796318957`: Write the text 'third note' into the file /tmp/tg-skilldemo/gamma/three/notes.txt.
- `464705-1796318975`: Write the text 'second note' into the file /tmp/tg-skilldemo/beta/two/notes.txt.
- `467111-1796319053`: Write the text 'fourth note' into the file /tmp/tg-skilldemo/delta/four/notes.txt.
