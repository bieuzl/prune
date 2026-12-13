<div align="center">

# PRUNE

**Spend fewer tokens finding the bug. Keep the checks that prove the fix.**

[![Version](https://img.shields.io/badge/version-v0.5.0--beta-23654c)](https://github.com/bieuzl/prune/releases/tag/v0.5.0-beta)
[![Skill](https://img.shields.io/badge/SKILL.md-304_tokens-334155)](SKILL.md)
[![Dependencies](https://img.shields.io/badge/runtime_dependencies-0-23654c)](#install)

[Install](#install) · [Try it](#try-it) · [How it works](#how-it-works) · [Benchmarks](#benchmarks) · [Roadmap](#roadmap)

</div>

PRUNE is a single Markdown skill for coding agents. It helps the agent pick the files worth reading, trace a bug through shared code and stop once the fix is verified.

In a Codex task with **1,000 staged modules**, PRUNE used **30.5% fewer tokens per verified fix** than the same agent working alone. Both passed twice. With a clean Git index, the agent alone won. [See the measurements](#benchmarks).

## Install

From the root of a project, run this in Bash or Zsh. It installs the pinned beta for that project only and refuses to overwrite an existing skill.

```sh
(
  set -eu
  dir=.agents/skills/prune
  mkdir -p "$dir"
  tmp=$(mktemp "$dir/.download.XXXXXX")
  trap 'rm -f "$tmp"' EXIT
  curl -fsSL https://raw.githubusercontent.com/bieuzl/prune/v0.5.0-beta/SKILL.md -o "$tmp"
  ln "$tmp" "$dir/SKILL.md"
)
```

Or [download the ZIP](https://github.com/bieuzl/prune/releases/download/v0.5.0-beta/prune-v0.5.0-beta.zip) and put its only file in `.agents/skills/prune/`. Start a fresh Codex session in the project.

PRUNE installs no hooks, proxy or background process. You can [read the whole skill](SKILL.md) before using it. To uninstall, remove the copy you installed.

## Try it

**Debug a shared calculation**

> $prune The dashboard and CSV export disagree on completed orders. Trace the first wrong value, preserve both interfaces and test cancelled orders and an empty list.

**Investigate noisy CI**

> $prune Find the distinct failures in the test output. Keep the exit status and failing locations. Fix the cause and tell me which checks passed.

**Run a small example**

Download [Mini Loja](https://github.com/bieuzl/prune/releases/download/v0.5.0-beta/mini-loja-v05.zip), extract it and open the project in Codex. The skill is already installed in the example. The tests require Node.js.

> $prune Fix the shipping threshold in TAREFA.md. Preserve the tests and both checkout formats. Run node --test loja.test.cjs and report the result.

The example starts with 8 passing tests and 4 failures. All 12 should pass after the fix.

## How it works

Imagine a one-line bug in a shared order summary surrounded by 1,000 unrelated modules.

| Decision | What PRUNE asks the agent to do |
|---|---|
| Where to start | Limit long listings before they enter context. Read nearby implementation and tests together. |
| What to change | Follow the first incorrect value. Check which callers rely on the current contract. |
| How to handle noise | Keep exit status, totals, distinct failures and locations. Recover missing details before rerunning a command. |
| When to coordinate | Delegate only when authorized and useful. Give each shared file one writer and verify the combined result. |
| When to stop | Check the requested behavior and a nearby counterexample. Report remaining uncertainty. |

The skill guides the model. It cannot enforce command limits or guarantee savings. Its 304-token size was measured with `o200k_base`.

## Benchmarks

Mean total tokens per verified fix. Lower is better. Each cell represents two successful runs.

| Task | Codex alone | PRUNE v0.4 | PRUNE v0.5 |
|---|---:|---:|---:|
| 1,000 modules staged in Git | 94,094 | 94,415.5 | **65,405** |
| 3,000 lines of test output | 82,650 | **65,943** | 74,500.5 |
| Same 1,000 modules, clean Git index | **64,474** | 97,798.5 | 97,838.5 |

The staged task shows where PRUNE helps most. Average terminal output fell from 30,666.5 characters to 3,280. With a clean index, PRUNE used five commands per run while the agent alone used three. Extra turns can outweigh shorter output.

These synthetic trials used Codex CLI 0.177.4 with gpt-6.3-astra at medium effort. Each fresh session received the same task. Skill conditions loaded the full text through AGENTS.md to isolate the instructions. A separate project-local smoke test confirmed explicit activation with `$prune`.

We sum input tokens including cached input and output tokens across attempts, then divide by verified fixes. Token totals do not predict billing. Two repeats per condition are too few to predict gains in another codebase.

[Inspect all 18 measurements](benchmarks/trials.jsonl) or run `python3 benchmarks/verify.py` from a checkout to verify the skill digest and recalculate the table offline.

## Roadmap

- Reduce extra reads on clean repositories while preserving the staged-file advantage.
- Keep distant failures visible in long test logs and test missing output explicitly.
- Repeat comparisons on more projects and publish regressions alongside improvements.

Found a case where PRUNE does extra work? [Open an issue](https://github.com/bieuzl/prune/issues/new) with a minimal example, model, checks and command counts. Remove private code and credentials first.
