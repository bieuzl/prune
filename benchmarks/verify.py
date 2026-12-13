"""Recompute the published averages with Python 3. No API calls."""
import hashlib
import json
from pathlib import Path
from statistics import mean

root = Path(__file__).resolve().parent
skill = (root.parent / 'SKILL.md').read_bytes()
if hashlib.sha256(skill).hexdigest() != '917f5c16cda0da74ac8e0d547053e2466942f2619cfb492bbe75914e7222171b':
    raise ValueError('The skill differs from the version tested for v0.5.0-beta')

rows = [json.loads(line) for line in (root / 'trials.jsonl').read_text().splitlines()]
tasks = ('grande', 'logs', 'grande-clean')
versions = ('control', 'v0.4', 'v0.5')
keys = {(t, v, n) for t in tasks for v in versions for n in (1, 2)}
if len(rows) != len(keys) or {(r['task'], r['version'], r['run']) for r in rows} != keys:
    raise ValueError('Missing, duplicated or unexpected trial')

for task in tasks:
    for version in versions:
        group = [r for r in rows if r['task'] == task and r['version'] == version]
        wins = sum(r['passed'] is True for r in group)
        total = sum(r['input'] + r['output'] for r in group)
        cost = f'{total / wins:,.1f}' if wins else 'n/a'
        chars = mean(r['characters'] for r in group)
        print(f'{task:14} {version:8} {wins}/2  {cost:>10} tokens/fix  {chars:>9,.1f} chars/run')
