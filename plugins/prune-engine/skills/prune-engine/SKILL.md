---
name: prune-engine
description: Compact noisy test output while keeping failures, totals and the test exit status.
---

For noisy tests, run the requested test command through PRUNE from the first run. Resolve `../../prune.py` from this installed skill. Run from the project directory in one shell call.

```sh
python3 -B /absolute/path/to/prune.py --format auto --keep-failure-log -- node --test --test-reporter=tap
```

Replace the command after `--` with the project's test command. Use its exit status. If a reduced failure report lacks evidence, query the saved original path printed by PRUNE with `--inspect PATH` (`--match`, `--lines`, `--context`) instead of dumping the full log. Remove that log after use. For a short test, run the command directly.
