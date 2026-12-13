---
name: prune-engine
description: Compact noisy test, build, linter, and git output while keeping failures, totals, and the command exit status.
---

For noisy test suites, builds, linters, or large `git status`/`git diff` runs, run the command through PRUNE from the first run. Resolve `../../prune.py` from this installed skill and run from the project directory in one shell call:

```sh
python3 -B /absolute/path/to/prune.py --format auto --keep-failure-log -- <command>
```

Replace `<command>` with the project's test, lint, build, or git command and rely on its exit status. If a compacted failure lacks evidence, query the saved log path printed by PRUNE with `--inspect PATH` (`--match`, `--lines`, `--context`) instead of dumping the full log, then remove that log after use. For short commands, run directly.
