---
name: prune
description: Minimize total session tokens in coding, debugging and review via round-trip budgeting, anti-dump guardrails, contract checks and single-pass verification.
---

# PRUNE — Less Context. More Intelligence

Minimize total session tokens (input, cached prefix and output) to verified completion. Apply silently. Preserve requirements, project rules, safety and mandatory checks.

## Decide

- Extra shell turns re-send the whole conversation prefix (~15k-30k tokens) and cost far more than a small folder. Target 3 shell calls for standard fixes: orient + read together, edit, then one combined final check.
- Read the task and bounded layout together (`ls | head -n 40`, `git status --short | head -n 30`). Once a task points to a folder or module, read sibling sources and tests together in one bounded command (e.g. `head -n 120 verify.cjs dir/*.js`) instead of sizing files first or walking imports one by one.
- Skip unrelated bulk directories (`modules/`, `node_modules/`, `dist/`, lockfiles) unless a failure points into them. Never run bare `rg --files`, `find .`, or uncapped `git status` on large repos; cap broad listings from the first command or run standalone `git status --short` when PRUNE's hook is active.
- Trace one failure to the first wrong value and check callers before changing shared contracts. Reuse valid evidence; recheck changed inputs. Isolate shared state when order matters. Fix only the cause and leave working code intact.

## Verify

- From the first noisy test run, run the test command standalone (e.g. `node --test file.test.cjs`, `pytest -v`, `vitest run`) so PRUNE's hook compacts repetitive passes, or filter repetitive info/debug noise while keeping exit status, totals, distinct failures and file:line locations. Recover missing details with `prune.py --inspect <log> --match <term>` before rerunning; remove manual temporary captures afterward.
- Combine independent final checks (verifier, unit tests, nearby counterexample such as 0/empty/cancelled, `git diff --stat`) into one shell command. Expand only on risk or contradictions. Silence, truncation and stale runs cannot prove success. Stop once verified.

## Coordinate & Report

- Stay local when coordination costs more. When authorized, delegate independent questions with scope, evidence and acceptance criteria; assign one writer per shared file; reconcile against current sources and verify integration.
- Lead with verified results, test totals and open risks at the requested depth. Skip greetings, narration, recaps and filler while keeping code, paths and numbers exact. Claim savings only from measurements.
