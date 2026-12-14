"""Recompute the published averages with Python 3. No API calls."""

import hashlib
import json
from pathlib import Path
from statistics import mean

SKILL_SHA256 = "574baebb805b3d4fe7d80adf781289848ae53f38126f8458e1ced8448ef3e71a"

root = Path(__file__).resolve().parent
skill = (root.parent / "SKILL.md").read_bytes()
if hashlib.sha256(skill).hexdigest() != SKILL_SHA256:
    raise ValueError("SKILL.md differs from the published v0.6.0 hash")

# 1. Verify historical 18 skill trials (v0.4 / v0.5)
rows = [json.loads(line) for line in (root / "trials.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
tasks = ("grande", "logs", "grande-clean")
versions = ("control", "v0.4", "v0.5")
keys = {(t, v, n) for t in tasks for v in versions for n in (1, 2)}
if len(rows) != len(keys) or {(r["task"], r["version"], r["run"]) for r in rows} != keys:
    raise ValueError("Missing, duplicated or unexpected trial in trials.jsonl")

print("=== Historical skill trials (trials.jsonl, 18 runs) ===")
for task in tasks:
    for version in versions:
        group = [r for r in rows if r["task"] == task and r["version"] == version]
        wins = sum(r["passed"] is True for r in group)
        total = sum(r["input"] + r["output"] for r in group)
        cost = f"{total / wins:,.1f}" if wins else "n/a"
        chars = mean(r["characters"] for r in group)
        print(f"{task:14} {version:8} {wins}/2  {cost:>10} tokens/fix  {chars:>9,.1f} chars/run")

# 2. Verify 24 paired live sessions for v0.6.0 (turn-master-sessions.jsonl)
sessions = [
    json.loads(line)
    for line in (root / "turn-master-sessions.jsonl").read_text(encoding="utf-8").splitlines()
    if line.strip()
]
cases = ("grande-clean", "grande-staged", "logs", "node-spec")
arms = ("controle", "v05", "turn-master")
session_keys = {(c, a, n) for c in cases for a in arms for n in (1, 2)}
if len(sessions) != len(session_keys) or {(r["case"], r["arm"], r["repeat"]) for r in sessions} != session_keys:
    raise ValueError("Missing, duplicated or unexpected session in turn-master-sessions.jsonl")
if not all(r.get("verified") is True for r in sessions):
    raise ValueError("Expected 24/24 verified sessions in turn-master-sessions.jsonl")

print("\n=== Paired live sessions (turn-master-sessions.jsonl, 24 runs) ===")
for case in cases:
    ctrl_avg = mean(r["total_tokens"] for r in sessions if r["case"] == case and r["arm"] == "controle")
    for arm in arms:
        group = [r for r in sessions if r["case"] == case and r["arm"] == arm]
        tot = mean(r["total_tokens"] for r in group)
        unc = mean(r["uncached_plus_output"] for r in group)
        cmds = mean(r["commands"] for r in group)
        sec = mean(r["seconds"] for r in group)
        delta = (tot - ctrl_avg) / ctrl_avg * 100
        print(
            f"{case:14} {arm:12} 2/2  {tot:>9,.1f} tok ({delta:+5.1f}%)  "
            f"{unc:>8,.1f} uncached+out  {cmds:4.1f} cmds  {sec:5.2f}s"
        )

print("\n=== Overall averages across all 4 scenarios (8 runs/arm) ===")
ctrl_overall = mean(r["total_tokens"] for r in sessions if r["arm"] == "controle")
for arm in arms:
    group = [r for r in sessions if r["arm"] == arm]
    tot = mean(r["total_tokens"] for r in group)
    unc = mean(r["uncached_plus_output"] for r in group)
    cmds = mean(r["commands"] for r in group)
    sec = mean(r["seconds"] for r in group)
    delta = (tot - ctrl_overall) / ctrl_overall * 100
    print(
        f"{arm:12} 8/8  {tot:>9,.1f} tok ({delta:+5.1f}%)  "
        f"{unc:>8,.1f} uncached+out  {cmds:4.2f} cmds  {sec:5.2f}s"
    )

# 3. Verify heavy multi-module stress benchmark (ledger-heavy.jsonl, 4 runs)
heavy = [
    json.loads(line)
    for line in (root / "ledger-heavy.jsonl").read_text(encoding="utf-8").splitlines()
    if line.strip()
]
heavy_arms = ("controle", "prune")
heavy_keys = {(a, n) for a in heavy_arms for n in (1, 2)}
if len(heavy) != len(heavy_keys) or {(r["arm"], r["repeat"]) for r in heavy} != heavy_keys:
    raise ValueError("Missing, duplicated or unexpected session in ledger-heavy.jsonl")
if not all(r.get("verified") is True for r in heavy):
    raise ValueError("Expected 4/4 verified sessions in ledger-heavy.jsonl")

print("\n=== Heavy multi-module benchmark — Codex (ledger-heavy.jsonl, 4 runs) ===")
heavy_ctrl = mean(r["total_tokens"] for r in heavy if r["arm"] == "controle")
for arm in heavy_arms:
    group = [r for r in heavy if r["arm"] == arm]
    tot = mean(r["total_tokens"] for r in group)
    unc = mean(r["uncached_plus_output"] for r in group)
    cmds = mean(r["commands"] for r in group)
    sec = mean(r["seconds"] for r in group)
    delta = (tot - heavy_ctrl) / heavy_ctrl * 100
    print(
        f"{arm:12} 2/2  {tot:>9,.1f} tok ({delta:+5.1f}%)  "
        f"{unc:>8,.1f} uncached+out  {cmds:4.2f} cmds  {sec:5.2f}s"
    )

# 4. Verify heavy multi-module stress benchmark on Antigravity (ledger-heavy-agy.jsonl, 4 runs)
heavy_agy = [
    json.loads(line)
    for line in (root / "ledger-heavy-agy.jsonl").read_text(encoding="utf-8").splitlines()
    if line.strip()
]
if len(heavy_agy) != len(heavy_keys) or {(r["arm"], r["repeat"]) for r in heavy_agy} != heavy_keys:
    raise ValueError("Missing, duplicated or unexpected session in ledger-heavy-agy.jsonl")
if not all(r.get("verified") is True for r in heavy_agy):
    raise ValueError("Expected 4/4 verified sessions in ledger-heavy-agy.jsonl")

print("\n=== Heavy multi-module benchmark — Antigravity / Gemini 4 Neon High (ledger-heavy-agy.jsonl, 4 runs) ===")
agy_ctrl = mean(r["total_tokens"] for r in heavy_agy if r["arm"] == "controle")
for arm in heavy_arms:
    group = [r for r in heavy_agy if r["arm"] == arm]
    tot = mean(r["total_tokens"] for r in group)
    unc = mean(r["uncached_plus_output"] for r in group)
    tools = mean(r["tool_calls"] for r in group)
    sec = mean(r["seconds"] for r in group)
    delta = (tot - agy_ctrl) / agy_ctrl * 100
    print(
        f"{arm:12} 2/2  {tot:>9,.1f} tok ({delta:+5.1f}%)  "
        f"{unc:>8,.1f} uncached+out  {tools:4.1f} tools  {sec:5.2f}s"
    )
