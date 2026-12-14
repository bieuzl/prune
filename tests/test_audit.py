"""Unit tests for the deterministic context-file auditor (engine.audit)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "prune-engine"
sys.path.insert(0, str(PLUGIN))

from engine import audit  # noqa: E402
from engine.audit import (  # noqa: E402
    MAX_FILE_BYTES,
    audit_file,
    audit_paths,
    audit_text,
    count_tokens,
    estimate_tokens,
    format_audit_json,
    format_audit_report,
)


def _build_bloated_claude_md() -> tuple[str, dict[str, int]]:
    """Build a synthetic bloated CLAUDE.md and return (content, key_line_numbers)."""
    lines: list[str] = []
    markers: dict[str, int] = {}

    def add(line: str = "") -> int:
        lines.append(line)
        return len(lines)

    # Frontmatter (lines 1-4)
    add("---")
    add("name: bloated-project-rules")
    add("scope: monorepo")
    add("---")
    add("")

    add("# Project Instructions")
    add("")

    # Table separators (>25 chars) repeated across two tables must NOT trigger duplicate_line
    add("| Column Alpha | Column Beta | Column Gamma |")
    add("| ------------ | ----------- | ------------ |")
    add("| alpha value  | beta value  | gamma value  |")
    add("")
    add("| Column Delta | Column Echo | Column Foxtrot |")
    add("| ------------ | ----------- | ------------ |")
    add("| delta value  | echo value  | foxtrot value  |")
    add("")

    # Heavy section with verbose prose paragraph (>450 chars) + extra bullets (>350 tokens)
    markers["heavy_section"] = add("## Architecture and Mandatory Engineering Guidelines")
    add("")
    markers["verbose_paragraph"] = add(
        "Whenever an engineer prepares a pull request across the billing, inventory, "
        "notifications, analytics, or authentication services, they must thoroughly document "
        "every single assumption, rollback plan, schema migration ordering, feature flag "
        "lifecycle, telemetry metric name, alerting threshold, runbook link, and downstream "
        "consumer compatibility matrix inside the repository before requesting peer review, "
        "and they should also repeat the historical rationale from previous incidents in full "
        "narrative prose so every reader sees the entire context."
    )
    add("")
    # Add unique detailed rules so this section exceeds 350 tokens and file exceeds 1000 tokens
    for idx in range(1, 35):
        add(
            f"- Rule {idx:02d}: Verify service component_{idx:02d} contract invariants, "
            f"retry backoff ceilings, structured error codes, and deterministic fixtures "
            f"before merging branch_{idx:02d}."
        )
    add("")

    # Duplicate rule lines (>= 25 chars)
    markers["dup_first"] = add(
        "- Always run the full integration suite locally before pushing commits to main."
    )
    add("- Keep database migrations backward compatible with the previous release.")
    markers["dup_second"] = add(
        "* Always run the full integration suite locally before pushing commits to main."
    )
    add("")

    # 30-line fenced code block containing `# comments` that must NOT split sections
    add("## Reference Deployment Script")
    add("")
    markers["code_block"] = add("```python")
    for idx in range(1, 31):
        add(f"# step {idx:02d}: execute deployment stage {idx:02d}")
    add("```")
    add("")

    # Extra section so total easily exceeds 1,000 tokens without crossing 2,500
    add("## Release Checklist")
    add("")
    for idx in range(1, 20):
        add(
            f"- Release step {idx:02d}: Validate staging artifact checksum_{idx:02d}, "
            f"canary latency budget, and rollback trigger_{idx:02d}."
        )

    return "\n".join(lines) + "\n", markers


class AuditCleanSkillTests(unittest.TestCase):
    def test_root_skill_md_is_clean_and_frontmatter_parsed(self) -> None:
        skill_path = ROOT / "SKILL.md"
        before_bytes = skill_path.read_bytes()
        before_hash = hashlib.sha256(before_bytes).hexdigest()

        report = audit_file(skill_path)

        after_bytes = skill_path.read_bytes()
        self.assertEqual(hashlib.sha256(after_bytes).hexdigest(), before_hash)

        self.assertEqual(report["path"], str(skill_path))
        self.assertEqual(report["bytes"], len(before_bytes))
        self.assertEqual(report["lines"], 25)
        self.assertIn(report["token_method"], ("o200k_base", "estimated"))
        self.assertGreaterEqual(report["tokens"], 500)
        self.assertLessEqual(report["tokens"], 620)
        self.assertEqual(report["cost_10_turns"], report["tokens"] * 10)
        self.assertEqual(report["cost_30_turns"], report["tokens"] * 30)

        # Clean concise file: zero findings across all detectors
        finding_kinds = {f["kind"] for f in report["findings"]}
        self.assertNotIn("oversized_file", finding_kinds)
        self.assertNotIn("heavy_section", finding_kinds)
        self.assertNotIn("long_code_block", finding_kinds)
        self.assertNotIn("duplicate_line", finding_kinds)
        self.assertNotIn("verbose_paragraph", finding_kinds)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["findings_count"], 0)

        # Frontmatter + 4 headings parsed cleanly
        sections = report["sections"]
        self.assertEqual(sections[0]["heading"], "(frontmatter)")
        self.assertEqual(sections[0]["line_start"], 1)
        self.assertEqual(sections[0]["line_end"], 4)
        self.assertEqual(sections[0]["lines"], 4)

        headings = [s["heading"] for s in sections]
        self.assertEqual(
            headings,
            [
                "(frontmatter)",
                "# PRUNE — Less Context. More Intelligence",
                "## Decide",
                "## Verify",
                "## Coordinate & Report",
            ],
        )
        for sec in sections:
            for key in ("heading", "line_start", "line_end", "lines", "bytes", "tokens", "share_pct"):
                self.assertIn(key, sec)
            self.assertGreater(sec["tokens"], 0)
            self.assertGreater(sec["bytes"], 0)
            self.assertGreater(sec["share_pct"], 0.0)


class AuditBloatedFileTests(unittest.TestCase):
    def test_bloated_claude_md_detects_all_findings_and_never_mutates(self) -> None:
        content, markers = _build_bloated_claude_md()
        with tempfile.TemporaryDirectory() as tmp:
            claude_path = Path(tmp) / "CLAUDE.md"
            claude_path.write_text(content, encoding="utf-8")
            before_bytes = claude_path.read_bytes()

            report = audit_file(claude_path)

            # Pure read-only guarantee
            self.assertEqual(claude_path.read_bytes(), before_bytes)

            # File totals and turn projections
            self.assertEqual(report["bytes"], len(before_bytes))
            self.assertGreater(report["tokens"], 1000)
            self.assertLessEqual(report["tokens"], 2500)
            self.assertEqual(report["cost_10_turns"], report["tokens"] * 10)
            self.assertEqual(report["cost_30_turns"], report["tokens"] * 30)

            # `# step ...` comments inside the fenced code block must NOT appear as headings
            headings = [sec["heading"] for sec in report["sections"]]
            self.assertFalse(any(h.startswith("# step") for h in headings))
            self.assertIn("## Reference Deployment Script", headings)

            by_kind: dict[str, list[dict]] = {}
            for finding in report["findings"]:
                self.assertEqual(
                    set(finding.keys()),
                    {"kind", "line", "severity", "detail", "est_savings_tokens"},
                )
                self.assertIn(finding["severity"], ("warning", "high"))
                self.assertGreaterEqual(finding["line"], 1)
                self.assertGreater(finding["est_savings_tokens"], 0)
                by_kind.setdefault(finding["kind"], []).append(finding)

            # 1. oversized_file (warning for >1000 and <=2500)
            self.assertEqual(len(by_kind["oversized_file"]), 1)
            self.assertEqual(by_kind["oversized_file"][0]["line"], 1)
            self.assertEqual(by_kind["oversized_file"][0]["severity"], "warning")

            # 2. heavy_section
            self.assertGreaterEqual(len(by_kind["heavy_section"]), 1)
            heavy_lines = {f["line"] for f in by_kind["heavy_section"]}
            self.assertIn(markers["heavy_section"], heavy_lines)

            # 3. long_code_block
            self.assertEqual(len(by_kind["long_code_block"]), 1)
            self.assertEqual(by_kind["long_code_block"][0]["line"], markers["code_block"])
            self.assertIn("30 lines", by_kind["long_code_block"][0]["detail"])

            # 4. duplicate_line (table separators ignored, normalized rule caught)
            self.assertEqual(len(by_kind["duplicate_line"]), 1)
            self.assertEqual(by_kind["duplicate_line"][0]["line"], markers["dup_second"])
            self.assertIn(str(markers["dup_first"]), by_kind["duplicate_line"][0]["detail"])
            self.assertIn(str(markers["dup_second"]), by_kind["duplicate_line"][0]["detail"])

            # 5. verbose_paragraph
            self.assertEqual(len(by_kind["verbose_paragraph"]), 1)
            self.assertEqual(
                by_kind["verbose_paragraph"][0]["line"], markers["verbose_paragraph"]
            )

    def test_oversized_file_high_severity_above_2500_tokens(self) -> None:
        sections = ["# Massive AGENTS.md\n"]
        for sec_idx in range(1, 20):
            sections.append(f"## Section {sec_idx:02d}\n")
            for item_idx in range(1, 14):
                sections.append(
                    f"- Directive {sec_idx:02d}.{item_idx:02d}: Inspect module_{sec_idx:02d}_{item_idx:02d} "
                    f"interfaces, state transitions, and deterministic error payloads before shipping.\n"
                )
        report = audit_text("".join(sections), path="AGENTS.md")
        self.assertGreater(report["tokens"], 2500)
        oversized = [f for f in report["findings"] if f["kind"] == "oversized_file"]
        self.assertEqual(len(oversized), 1)
        self.assertEqual(oversized[0]["severity"], "high")

    def test_empty_and_headingless_text_edge_cases(self) -> None:
        empty = audit_text("", path="empty.md")
        self.assertEqual(empty["tokens"], 0)
        self.assertEqual(empty["lines"], 0)
        self.assertEqual(empty["bytes"], 0)
        self.assertEqual(empty["sections"], [])
        self.assertEqual(empty["findings"], [])

        plain = audit_text("Keep responses short.\nVerify commands before reporting.\n", path="plain.md")
        self.assertEqual(len(plain["sections"]), 1)
        self.assertEqual(plain["sections"][0]["heading"], "(body)")
        self.assertEqual(plain["findings"], [])


class AuditMultiFileAndFormatTests(unittest.TestCase):
    def test_audit_paths_report_and_json_schema(self) -> None:
        bloated, _ = _build_bloated_claude_md()
        with tempfile.TemporaryDirectory() as tmp:
            clean_path = Path(tmp) / "AGENTS.md"
            bloated_path = Path(tmp) / "CLAUDE.md"
            clean_path.write_text("# Agents\n\n- Keep changes minimal.\n", encoding="utf-8")
            bloated_path.write_text(bloated, encoding="utf-8")

            report = audit_paths([clean_path, bloated_path])

            expected_keys = {
                "files",
                "total_tokens",
                "total_bytes",
                "total_lines",
                "cost_10_turns",
                "cost_30_turns",
                "token_method",
                "findings_count",
            }
            self.assertEqual(set(report.keys()), expected_keys)
            self.assertEqual(len(report["files"]), 2)
            self.assertEqual(
                report["total_tokens"], sum(f["tokens"] for f in report["files"])
            )
            self.assertEqual(
                report["total_bytes"], sum(f["bytes"] for f in report["files"])
            )
            self.assertEqual(
                report["total_lines"], sum(f["lines"] for f in report["files"])
            )
            self.assertEqual(report["cost_10_turns"], report["total_tokens"] * 10)
            self.assertEqual(report["cost_30_turns"], report["total_tokens"] * 30)
            self.assertEqual(
                report["findings_count"],
                sum(len(f["findings"]) for f in report["files"]),
            )
            self.assertGreaterEqual(report["findings_count"], 5)

            rendered = format_audit_report(report)
            self.assertIn("PRUNE context audit", rendered)
            self.assertIn("10 turns", rendered)
            self.assertIn("30 turns", rendered)
            self.assertIn("AGENTS.md", rendered)
            self.assertIn("CLAUDE.md", rendered)
            self.assertIn("Top sections", rendered)
            self.assertIn("oversized_file", rendered)
            self.assertIn("long_code_block", rendered)
            self.assertIn("duplicate_line", rendered)
            self.assertIn("verbose_paragraph", rendered)
            self.assertTrue(rendered.endswith("\n"))

            # Single-file report formatting also works cleanly
            single_rendered = format_audit_report(report["files"][0])
            self.assertIn("Findings", single_rendered)
            self.assertIn(": none", single_rendered)

            # JSON output round-trips cleanly and is indented
            raw_json = format_audit_json(report)
            self.assertTrue(raw_json.endswith("\n"))
            self.assertIn("\n  \"files\": [", raw_json)
            parsed = json.loads(raw_json)
            self.assertEqual(parsed, report)


class TokenizerTests(unittest.TestCase):
    def test_forced_stdlib_fallback_tokenizer(self) -> None:
        skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")

        # Force fallback via allow_tiktoken=False AND monkeypatching _get_tiktoken_encoding
        with mock.patch.object(audit, "_get_tiktoken_encoding", return_value=None):
            empty_toks, empty_method = count_tokens("")
            self.assertEqual((empty_toks, empty_method), (0, "estimated"))

            toks_a, method_a = count_tokens(skill_text)
            toks_b, method_b = count_tokens(skill_text)
            self.assertEqual(method_a, "estimated")
            self.assertEqual(method_b, "estimated")
            self.assertEqual(toks_a, toks_b)
            # Calibrated closely against SKILL.md's 566 o200k_base tokens
            self.assertGreaterEqual(toks_a, 520)
            self.assertLessEqual(toks_a, 620)

            report = audit_text(skill_text, path="SKILL.md")
            self.assertEqual(report["token_method"], "estimated")
            self.assertEqual(report["tokens"], toks_a)

        # Direct allow_tiktoken=False path also bypasses tiktoken
        toks_direct, method_direct = count_tokens(skill_text, allow_tiktoken=False)
        self.assertEqual(method_direct, "estimated")
        self.assertEqual(toks_direct, estimate_tokens(skill_text))

        # Monotonicity and non-ASCII / code handling
        short_toks = estimate_tokens("Run pytest before commit.")
        long_toks = estimate_tokens("Run pytest before commit.\n" * 10)
        self.assertGreater(long_toks, short_toks * 5)
        self.assertGreater(estimate_tokens("中文测试 🚀 snake_case_identifier 123456"), 5)

    def test_tiktoken_path_uses_encode_ordinary(self) -> None:
        class FakeEncoding:
            def __init__(self) -> None:
                self.calls: list[str] = []

            def encode_ordinary(self, text: str) -> list[int]:
                self.calls.append(text)
                return list(range(len(text.split())))

        fake = FakeEncoding()
        with mock.patch.object(audit, "_get_tiktoken_encoding", return_value=fake):
            toks, method = count_tokens("one two three four")
            self.assertEqual((toks, method), (4, "o200k_base"))
            self.assertEqual(fake.calls, ["one two three four"])

            empty_toks, empty_method = count_tokens("")
            self.assertEqual((empty_toks, empty_method), (0, "o200k_base"))


class AuditSecurityTests(unittest.TestCase):
    def test_refuses_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            real_file = Path(tmp) / "real.md"
            real_file.write_text("# Real\n", encoding="utf-8")
            link_path = Path(tmp) / "AGENTS.md"
            os.symlink(real_file, link_path)

            with self.assertRaises(OSError):
                audit_file(link_path)

    def test_refuses_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            subdir = Path(tmp) / "subdir"
            subdir.mkdir()
            with self.assertRaises(OSError):
                audit_file(subdir)

    def test_missing_file_raises_file_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "DOES_NOT_EXIST.md"
            with self.assertRaises(FileNotFoundError):
                audit_file(missing)

    def test_refuses_oversized_file_over_4_mib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            huge = Path(tmp) / "HUGE.md"
            with open(huge, "wb") as handle:
                handle.truncate(MAX_FILE_BYTES + 1)

            with self.assertRaises(ValueError):
                audit_file(huge)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "mkfifo unavailable on this platform")
    def test_refuses_fifo_without_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fifo = Path(tmp) / "pipe.md"
            os.mkfifo(fifo)
            with self.assertRaises(OSError):
                audit_file(fifo)

    def test_heading_regex_linear_time_redos_regression(self) -> None:
        n = 8000
        adversarial = "# " + (" " * n) + "#" + (" " * n) + "!"
        t0 = time.monotonic()
        match = audit._HEADING_RE.match(adversarial)
        elapsed = time.monotonic() - t0
        self.assertIsNotNone(match)
        self.assertLess(elapsed, 0.1, f"_HEADING_RE took {elapsed:.3f}s (expected < 0.1s)")

        # Trailing hashes & whitespace still stripped properly in _split_sections
        report = audit_text("## Clean Title ##  \n\nBody text.\n", path="test.md")
        self.assertEqual(report["sections"][0]["heading"], "## Clean Title")

    def test_format_audit_report_strips_ansi_and_control_chars_preserves_utf8(self) -> None:
        evil_path = "docs/\x1b[31mFAKE\x1b[0m\x07\x1b]0;pwn\x07AGENTS.md"
        evil_md = "# \x1b[31mInjected\x1b[0m — 中文 🚀\x07\n\nKeep output concise.\n"
        report = audit_text(evil_md, path=evil_path)
        rendered = format_audit_report(report)
        self.assertNotIn("\x1b", rendered)
        self.assertNotIn("\x07", rendered)
        self.assertIn("docs/FAKEAGENTS.md", rendered)
        self.assertIn("# Injected — 中文 🚀", rendered)


if __name__ == "__main__":
    unittest.main()
