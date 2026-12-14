"""Deterministic, read-only context-file auditor (AGENTS.md, CLAUDE.md, SKILL.md)."""

from __future__ import annotations

import errno
import json
import math
import os
from pathlib import Path
import re
import stat
from typing import Any, Sequence

MAX_FILE_BYTES = 4 * 1024 * 1024  # 4 MiB hard ceiling

OVERSIZED_FILE_WARN_TOKENS = 1000
OVERSIZED_FILE_HIGH_TOKENS = 2500
HEAVY_SECTION_WARN_TOKENS = 350
HEAVY_SECTION_HIGH_TOKENS = 700
LONG_CODE_BLOCK_LINES = 20
LONG_CODE_BLOCK_HIGH_LINES = 40
DUPLICATE_LINE_MIN_CHARS = 25
VERBOSE_PARAGRAPH_WARN_CHARS = 450
VERBOSE_PARAGRAPH_HIGH_CHARS = 900

_HEADING_RE = re.compile(r"^ {0,3}(#{1,3})(?:[ \t]+(.*))?$")
_ANY_HEADING_RE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_LIST_ITEM_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
_BULLET_PREFIX_RE = re.compile(r"^[-*+][ \t]+")
_TABLE_SEP_RE = re.compile(r"^\|?[\s:|-]+\|?$")
_HR_RE = re.compile(r"^(?:[-*_]\s*){3,}$|^={3,}$")
_ANSI_TEXT_RE = re.compile(r"\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])")
_CTRL_TEXT_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")

# Calibrated o200k_base-like piece splitter for offline fallback when tiktoken is unavailable.
_FALLBACK_TOKEN_RE = re.compile(
    r"[A-Z]?[a-z]+(?:['\u2019][a-z]+)?"
    r"|[A-Z]+(?=[A-Z][a-z]|\b|[^A-Za-z])"
    r"|[0-9]{1,3}"
    r"|[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af]"
    r"|[^\x00-\x7f\s]+"
    r"|_+"
    r"|[^\s\w]+"
    r"|\n+"
    r"|[ \t]{4,}"
)

_SEVERITY_ORDER = {"high": 0, "warning": 1}

_TIKTOKEN_ENCODING: Any = None
_TIKTOKEN_CHECKED = False


def _get_tiktoken_encoding() -> Any:
    """Return cached tiktoken o200k_base encoding when installed and loadable offline."""
    global _TIKTOKEN_ENCODING, _TIKTOKEN_CHECKED
    if _TIKTOKEN_CHECKED:
        return _TIKTOKEN_ENCODING
    _TIKTOKEN_CHECKED = True
    try:
        import tiktoken  # type: ignore[import-not-found]

        _TIKTOKEN_ENCODING = tiktoken.get_encoding("o200k_base")
    except Exception:
        _TIKTOKEN_ENCODING = None
    return _TIKTOKEN_ENCODING


def estimate_tokens(text: str) -> int:
    """Deterministic stdlib token estimator calibrated against o200k_base."""
    if not text:
        return 0
    total = 0.0
    for match in _FALLBACK_TOKEN_RE.finditer(text):
        tok = match.group(0)
        c0 = tok[0]
        if c0 == "\n":
            total += max(1, (len(tok) + 1) // 2) * 0.65
        elif c0 in " \t":
            total += max(1, len(tok) // 4) * 0.75
        elif c0 == "_":
            if len(tok) == 1:
                total += 0.1
            else:
                total += max(1.0, math.ceil(len(tok) / 4.0))
        elif c0.isascii() and c0.isalpha():
            length = len(tok)
            if length <= 11:
                total += 1.0
            else:
                total += 1.0 + (length - 11) / 6.0
        elif c0.isascii() and c0.isdigit():
            total += 1.0
        elif not c0.isascii():
            if len(tok) == 1:
                total += 2.0 if ord(c0) > 0xFFFF else 1.2
            else:
                total += max(1.0, sum(2.0 if ord(ch) > 0xFFFF else 1.0 / 3.0 for ch in tok))
        else:
            if len(set(tok)) == 1:
                total += max(1.0, math.ceil(len(tok) / 4.0))
            else:
                total += max(1.0, len(tok) * 0.75)
    return max(1, round(total))


def count_tokens(text: str, *, allow_tiktoken: bool = True) -> tuple[int, str]:
    """Count tokens using tiktoken o200k_base when available, else stdlib estimator."""
    enc = _get_tiktoken_encoding() if allow_tiktoken else None
    if not text:
        return (0, "o200k_base" if enc is not None else "estimated")
    if enc is not None:
        return (len(enc.encode_ordinary(text)), "o200k_base")
    return (estimate_tokens(text), "estimated")


def _read_regular_file(path: Path | str) -> tuple[str, int]:
    """Safely read a regular UTF-8 file, refusing symlinks, special files, and >4 MiB files."""
    target = Path(path)
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if nofollow == 0:
        info = os.lstat(target)
        if stat.S_ISLNK(info.st_mode):
            raise OSError(errno.ELOOP, "refusing to follow symlink", str(target))

    flags = os.O_RDONLY | nofollow | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(target, flags)
    try:
        info = os.fstat(fd)
        if stat.S_ISDIR(info.st_mode):
            raise OSError(errno.EISDIR, "refusing to audit directory", str(target))
        if not stat.S_ISREG(info.st_mode):
            raise OSError(errno.EINVAL, "refusing to audit non-regular file", str(target))
        if info.st_size > MAX_FILE_BYTES:
            raise ValueError(
                f"file exceeds {MAX_FILE_BYTES:,} byte limit ({info.st_size:,} bytes): {target}"
            )
    except BaseException:
        os.close(fd)
        raise

    with os.fdopen(fd, "rb") as stream:
        raw = stream.read(MAX_FILE_BYTES + 1)

    if len(raw) > MAX_FILE_BYTES:
        raise ValueError(f"file exceeds {MAX_FILE_BYTES:,} byte limit: {target}")
    return raw.decode("utf-8", errors="replace"), len(raw)


def _match_fence_open(line_no_nl: str) -> tuple[str, int] | None:
    """Return (fence_char, fence_len) if line opens a CommonMark fenced code block."""
    match = _FENCE_OPEN_RE.match(line_no_nl)
    if not match:
        return None
    marker, info = match.group(1), match.group(2)
    if marker[0] == "`" and "`" in info:
        return None
    return (marker[0], len(marker))


def _is_fence_close(line_no_nl: str, fence_char: str, fence_len: int) -> bool:
    """Return True if line closes an open fenced code block."""
    stripped_lead = line_no_nl.lstrip(" ")
    if len(line_no_nl) - len(stripped_lead) > 3:
        return False
    stripped = stripped_lead.rstrip(" \t")
    return len(stripped) >= fence_len and set(stripped) == {fence_char}


def _find_frontmatter_end(lines: list[str]) -> int:
    """Return 1-based closing line number of YAML frontmatter, or 0 if absent."""
    if not lines:
        return 0
    first = lines[0].lstrip("\ufeff").rstrip("\r\n").strip()
    if first != "---":
        return 0
    for idx in range(1, len(lines)):
        marker = lines[idx].rstrip("\r\n").strip()
        if marker in ("---", "..."):
            return idx + 1
    return 0


def _split_sections(lines: list[str], frontmatter_end: int) -> list[dict[str, Any]]:
    """Split lines into frontmatter + Markdown heading (#, ##, ###) sections."""
    if not lines:
        return []

    raw_sections: list[tuple[str, int, list[str]]] = []
    start_idx = 0

    if frontmatter_end > 0:
        raw_sections.append(("(frontmatter)", 1, lines[:frontmatter_end]))
        start_idx = frontmatter_end

    current_heading: str | None = None
    current_start = start_idx + 1
    current_lines: list[str] = []
    fence: tuple[str, int] | None = None

    for idx in range(start_idx, len(lines)):
        lineno = idx + 1
        line = lines[idx]
        line_no_nl = line.rstrip("\r\n")

        if fence is not None:
            current_lines.append(line)
            if _is_fence_close(line_no_nl, fence[0], fence[1]):
                fence = None
            continue

        opened = _match_fence_open(line_no_nl)
        if opened is not None:
            fence = opened
            if not current_lines and current_heading is None:
                current_start = lineno
            current_lines.append(line)
            continue

        heading_match = _HEADING_RE.match(line_no_nl)
        if heading_match:
            if current_lines:
                label = current_heading if current_heading is not None else "(preamble)"
                if current_heading is not None or any(item.strip() for item in current_lines):
                    raw_sections.append((label, current_start, current_lines))
            hashes = heading_match.group(1)
            title = (heading_match.group(2) or "").rstrip(" \t").rstrip("#").strip()
            current_heading = f"{hashes} {title}".strip()
            current_start = lineno
            current_lines = [line]
        else:
            if not current_lines and current_heading is None:
                if not line.strip():
                    continue
                current_start = lineno
            current_lines.append(line)

    if current_lines:
        if current_heading is not None:
            raw_sections.append((current_heading, current_start, current_lines))
        elif any(item.strip() for item in current_lines):
            raw_sections.append(("(body)", current_start, current_lines))

    sections: list[dict[str, Any]] = []
    for heading, sec_start, sec_lines in raw_sections:
        trimmed = list(sec_lines)
        while len(trimmed) > 1 and not trimmed[-1].strip():
            trimmed.pop()
        sec_text = "".join(trimmed)
        sec_tokens, _ = count_tokens(sec_text)
        sec_bytes = len(sec_text.encode("utf-8"))
        sec_end = sec_start + len(trimmed) - 1
        sections.append(
            {
                "heading": heading,
                "line_start": sec_start,
                "line_end": sec_end,
                "lines": len(trimmed),
                "bytes": sec_bytes,
                "tokens": sec_tokens,
                "share_pct": 0.0,
            }
        )
    return sections


def _detect_long_code_blocks(lines: list[str], frontmatter_end: int) -> list[dict[str, Any]]:
    """Detect fenced code blocks exceeding LONG_CODE_BLOCK_LINES content lines."""
    findings: list[dict[str, Any]] = []
    fence: tuple[str, int] | None = None
    open_line = 0
    block_lines: list[str] = []

    def _finalize(end_line: int, closed: bool) -> None:
        inner_count = len(block_lines) - (2 if closed else 1)
        if inner_count > LONG_CODE_BLOCK_LINES:
            block_text = "".join(block_lines)
            block_tokens, _ = count_tokens(block_text)
            est_savings = max(1, block_tokens - min(block_tokens, 15))
            severity = "high" if inner_count > LONG_CODE_BLOCK_HIGH_LINES else "warning"
            findings.append(
                {
                    "kind": "long_code_block",
                    "line": open_line,
                    "severity": severity,
                    "detail": (
                        f"Fenced code block is {inner_count} lines ({block_tokens:,} tokens, "
                        f"lines {open_line}-{end_line}); trim or reference a file path"
                    ),
                    "est_savings_tokens": est_savings,
                }
            )

    for idx in range(frontmatter_end, len(lines)):
        lineno = idx + 1
        line = lines[idx]
        line_no_nl = line.rstrip("\r\n")
        if fence is not None:
            block_lines.append(line)
            if _is_fence_close(line_no_nl, fence[0], fence[1]):
                _finalize(lineno, closed=True)
                fence = None
                block_lines = []
            continue
        opened = _match_fence_open(line_no_nl)
        if opened is not None:
            fence = opened
            open_line = lineno
            block_lines = [line]

    if fence is not None:
        _finalize(len(lines), closed=False)

    return findings


def _is_ignored_for_duplicates(line_no_nl: str) -> bool:
    """Ignore empty lines, fence delimiters, horizontal rules, and table separators."""
    stripped = line_no_nl.strip()
    if not stripped:
        return True
    if _FENCE_OPEN_RE.match(line_no_nl):
        return True
    if _HR_RE.match(stripped):
        return True
    if "|" in stripped and "-" in stripped and _TABLE_SEP_RE.match(stripped):
        return True
    return False


def _detect_duplicate_lines(lines: list[str], frontmatter_end: int) -> list[dict[str, Any]]:
    """Detect normalized non-trivial lines (>=25 chars) repeated 2+ times."""
    occurrences: dict[str, list[tuple[int, str]]] = {}

    for idx in range(frontmatter_end, len(lines)):
        lineno = idx + 1
        line_no_nl = lines[idx].rstrip("\r\n")
        if _is_ignored_for_duplicates(line_no_nl):
            continue
        stripped = line_no_nl.strip()
        without_bullet = _BULLET_PREFIX_RE.sub("", stripped)
        norm = " ".join(without_bullet.split()).lower()
        if len(norm) < DUPLICATE_LINE_MIN_CHARS:
            continue
        occurrences.setdefault(norm, []).append((lineno, stripped))

    findings: list[dict[str, Any]] = []
    for entries in occurrences.values():
        if len(entries) < 2:
            continue
        count = len(entries)
        line_nums = [lineno for lineno, _ in entries]
        sample = entries[0][1]
        preview = sample if len(sample) <= 72 else sample[:69] + "..."
        line_tokens, _ = count_tokens(sample)
        est_savings = max(1, line_tokens * (count - 1))
        severity = "high" if count >= 4 else "warning"
        findings.append(
            {
                "kind": "duplicate_line",
                "line": line_nums[1],
                "severity": severity,
                "detail": (
                    f"Line repeated {count}x (lines {', '.join(str(n) for n in line_nums)}): "
                    f"{preview!r}"
                ),
                "est_savings_tokens": est_savings,
            }
        )
    return findings


def _detect_verbose_paragraphs(lines: list[str], frontmatter_end: int) -> list[dict[str, Any]]:
    """Detect contiguous unstructured prose paragraphs exceeding 450 characters."""
    findings: list[dict[str, Any]] = []
    fence: tuple[str, int] | None = None
    in_list_item = False
    para_lines: list[tuple[int, str]] = []

    def _flush() -> None:
        nonlocal para_lines
        if not para_lines:
            return
        start_line = para_lines[0][0]
        end_line = para_lines[-1][0]
        para_text = " ".join(part for _, part in para_lines)
        para_lines = []
        if len(para_text) > VERBOSE_PARAGRAPH_WARN_CHARS:
            para_tokens, _ = count_tokens(para_text)
            est_savings = max(1, round(para_tokens * 0.4))
            severity = "high" if len(para_text) > VERBOSE_PARAGRAPH_HIGH_CHARS else "warning"
            findings.append(
                {
                    "kind": "verbose_paragraph",
                    "line": start_line,
                    "severity": severity,
                    "detail": (
                        f"Verbose prose paragraph is {len(para_text):,} chars "
                        f"({para_tokens:,} tokens, lines {start_line}-{end_line}); "
                        f"convert to concise bullets"
                    ),
                    "est_savings_tokens": est_savings,
                }
            )

    for idx in range(frontmatter_end, len(lines)):
        lineno = idx + 1
        line = lines[idx]
        line_no_nl = line.rstrip("\r\n")
        stripped = line_no_nl.strip()

        if fence is not None:
            if _is_fence_close(line_no_nl, fence[0], fence[1]):
                fence = None
            continue

        opened = _match_fence_open(line_no_nl)
        if opened is not None:
            _flush()
            in_list_item = False
            fence = opened
            continue

        if not stripped:
            _flush()
            in_list_item = False
            continue

        if _ANY_HEADING_RE.match(line_no_nl) or _HR_RE.match(stripped):
            _flush()
            in_list_item = False
            continue

        if _LIST_ITEM_RE.match(line_no_nl):
            _flush()
            in_list_item = True
            continue

        if in_list_item and (line_no_nl.startswith("  ") or line_no_nl.startswith("\t")):
            continue

        if (
            stripped.startswith(">")
            or stripped.startswith("<")
            or ("|" in stripped and (stripped.startswith("|") or stripped.endswith("|")))
        ):
            _flush()
            in_list_item = False
            continue

        in_list_item = False
        para_lines.append((lineno, stripped))

    _flush()
    return findings


def audit_text(text: str, *, path: str = "<stdin>") -> dict[str, Any]:
    """Audit Markdown context-file text and return deterministic stats and findings."""
    raw_bytes = len(text.encode("utf-8"))
    lines = text.splitlines(keepends=True)
    line_count = len(lines)
    total_tokens, token_method = count_tokens(text)

    frontmatter_end = _find_frontmatter_end(lines)
    sections = _split_sections(lines, frontmatter_end)
    for section in sections:
        section["share_pct"] = (
            round((section["tokens"] / total_tokens) * 100.0, 1) if total_tokens > 0 else 0.0
        )

    findings: list[dict[str, Any]] = []

    if total_tokens > OVERSIZED_FILE_WARN_TOKENS:
        severity = "high" if total_tokens > OVERSIZED_FILE_HIGH_TOKENS else "warning"
        findings.append(
            {
                "kind": "oversized_file",
                "line": 1,
                "severity": severity,
                "detail": (
                    f"File is {total_tokens:,} tokens ({total_tokens * 10:,} over 10 turns; "
                    f"target <= {OVERSIZED_FILE_WARN_TOKENS:,})"
                ),
                "est_savings_tokens": max(1, total_tokens - OVERSIZED_FILE_WARN_TOKENS),
            }
        )

    for section in sections:
        if section["tokens"] > HEAVY_SECTION_WARN_TOKENS:
            severity = "high" if section["tokens"] > HEAVY_SECTION_HIGH_TOKENS else "warning"
            findings.append(
                {
                    "kind": "heavy_section",
                    "line": section["line_start"],
                    "severity": severity,
                    "detail": (
                        f"Section {section['heading']!r} is {section['tokens']:,} tokens "
                        f"({section['share_pct']:.1f}% of file, "
                        f"lines {section['line_start']}-{section['line_end']})"
                    ),
                    "est_savings_tokens": max(1, section["tokens"] - HEAVY_SECTION_WARN_TOKENS),
                }
            )

    findings.extend(_detect_long_code_blocks(lines, frontmatter_end))
    findings.extend(_detect_duplicate_lines(lines, frontmatter_end))
    findings.extend(_detect_verbose_paragraphs(lines, frontmatter_end))

    findings.sort(
        key=lambda item: (
            _SEVERITY_ORDER.get(item["severity"], 99),
            item["line"],
            item["kind"],
            item["detail"],
        )
    )

    return {
        "path": str(path),
        "bytes": raw_bytes,
        "lines": line_count,
        "tokens": total_tokens,
        "token_method": token_method,
        "cost_10_turns": total_tokens * 10,
        "cost_30_turns": total_tokens * 30,
        "sections": sections,
        "findings": findings,
        "findings_count": len(findings),
    }


def audit_file(path: Path | str) -> dict[str, Any]:
    """Read and audit a single context file safely without modifying it."""
    target = Path(path)
    text, raw_bytes = _read_regular_file(target)
    report = audit_text(text, path=str(target))
    report["bytes"] = raw_bytes
    return report


def audit_paths(paths: Sequence[Path | str]) -> dict[str, Any]:
    """Audit one or more context files and return an aggregated report."""
    files = [audit_file(p) for p in paths]
    total_tokens = sum(item["tokens"] for item in files)
    total_bytes = sum(item["bytes"] for item in files)
    total_lines = sum(item["lines"] for item in files)
    findings_count = sum(len(item["findings"]) for item in files)
    if files:
        token_method = files[0]["token_method"]
    else:
        _, token_method = count_tokens("")

    return {
        "files": files,
        "total_tokens": total_tokens,
        "total_bytes": total_bytes,
        "total_lines": total_lines,
        "cost_10_turns": total_tokens * 10,
        "cost_30_turns": total_tokens * 30,
        "token_method": token_method,
        "findings_count": findings_count,
    }


def _normalize_report(report: dict[str, Any]) -> dict[str, Any]:
    """Accept either an aggregate audit_paths report or a single audit_file report."""
    if "files" in report:
        return report
    tokens = report.get("tokens", 0)
    findings = report.get("findings", [])
    return {
        "files": [report],
        "total_tokens": tokens,
        "total_bytes": report.get("bytes", 0),
        "total_lines": report.get("lines", 0),
        "cost_10_turns": report.get("cost_10_turns", tokens * 10),
        "cost_30_turns": report.get("cost_30_turns", tokens * 30),
        "token_method": report.get("token_method", "estimated"),
        "findings_count": len(findings),
    }


def _sanitize_terminal_text(text: str) -> str:
    """Strip ANSI escape sequences and C0/C1 control characters while preserving clean UTF-8."""
    cleaned = _ANSI_TEXT_RE.sub("", text) if "\x1b" in text else text
    return _CTRL_TEXT_RE.sub("", cleaned)


def format_audit_report(report: dict[str, Any]) -> str:
    """Format an audit report as a crisp, readable terminal summary."""
    agg = _normalize_report(report)
    files = agg["files"]
    method = agg["token_method"]
    prefix = "" if method == "o200k_base" else "~"

    out: list[str] = [
        f"PRUNE context audit ({method})",
        (
            f"  Total:     {prefix}{agg['total_tokens']:,} tokens  "
            f"({agg['total_lines']:,} lines, {agg['total_bytes']:,} bytes)"
        ),
        (
            f"  Per-turn:  10 turns = {prefix}{agg['cost_10_turns']:,} tokens  |  "
            f"30 turns = {prefix}{agg['cost_30_turns']:,} tokens"
        ),
        f"  Findings:  {agg['findings_count']:,}",
    ]

    if not files:
        return "\n".join(out) + "\n"

    out.append("")
    out.append("Files:")
    safe_paths = [_sanitize_terminal_text(str(item["path"])) for item in files]
    name_width = max(len("File"), max(len(path) for path in safe_paths))
    tok_strs = [f"{prefix}{item['tokens']:,}" for item in files]
    line_strs = [f"{item['lines']:,}" for item in files]
    byte_strs = [f"{item['bytes']:,}" for item in files]
    c10_strs = [f"{prefix}{item['cost_10_turns']:,}" for item in files]
    c30_strs = [f"{prefix}{item['cost_30_turns']:,}" for item in files]
    find_strs = [str(len(item["findings"])) for item in files]

    w_tok = max(len("Tokens"), max(len(s) for s in tok_strs))
    w_lin = max(len("Lines"), max(len(s) for s in line_strs))
    w_byt = max(len("Bytes"), max(len(s) for s in byte_strs))
    w_10 = max(len("10 turns"), max(len(s) for s in c10_strs))
    w_30 = max(len("30 turns"), max(len(s) for s in c30_strs))
    w_fnd = max(len("Findings"), max(len(s) for s in find_strs))

    out.append(
        f"  {'File':<{name_width}}  {'Tokens':>{w_tok}}  {'Lines':>{w_lin}}  "
        f"{'Bytes':>{w_byt}}  {'10 turns':>{w_10}}  {'30 turns':>{w_30}}  {'Findings':>{w_fnd}}"
    )
    for safe_path, t_s, l_s, b_s, t10_s, t30_s, f_s in zip(
        safe_paths, tok_strs, line_strs, byte_strs, c10_strs, c30_strs, find_strs
    ):
        out.append(
            f"  {safe_path:<{name_width}}  {t_s:>{w_tok}}  {l_s:>{w_lin}}  "
            f"{b_s:>{w_byt}}  {t10_s:>{w_10}}  {t30_s:>{w_30}}  {f_s:>{w_fnd}}"
        )

    for item, safe_path in zip(files, safe_paths):
        sections = item["sections"]
        findings = item["findings"]
        out.append("")
        out.append(f"Top sections ({safe_path}):")
        if not sections:
            out.append("  (empty)")
        else:
            top_sections = sorted(
                sections, key=lambda sec: (-sec["tokens"], sec["line_start"])
            )[:8]
            safe_headings = [_sanitize_terminal_text(str(sec["heading"])) for sec in top_sections]
            sec_w = min(max(len(heading) for heading in safe_headings), 48)
            sec_tok_strs = [f"{prefix}{sec['tokens']:,}" for sec in top_sections]
            sec_tok_w = max(len(s) for s in sec_tok_strs)
            for sec, heading, tok_s in zip(top_sections, safe_headings, sec_tok_strs):
                label = heading
                if len(label) > 48:
                    label = label[:45] + "..."
                rng = f"L{sec['line_start']}-{sec['line_end']}"
                out.append(
                    f"  {label:<{sec_w}}  {tok_s:>{sec_tok_w}} tok  "
                    f"{sec['share_pct']:>5.1f}%  ({rng}, {sec['lines']} lines)"
                )

        if findings:
            out.append(f"Findings ({safe_path}):")
            for finding in findings:
                tag = "HIGH" if finding["severity"] == "high" else "WARN"
                save = finding["est_savings_tokens"]
                safe_detail = _sanitize_terminal_text(str(finding["detail"]))
                out.append(
                    f"  [{tag}] L{finding['line']} {finding['kind']}: {safe_detail} "
                    f"(est. save {prefix}{save:,} tok/turn, {prefix}{save * 10:,}/10t)"
                )
        else:
            out.append(f"Findings ({safe_path}): none")

    return "\n".join(out) + "\n"


def format_audit_json(report: dict[str, Any]) -> str:
    """Format an audit report as clean indented JSON."""
    return json.dumps(report, indent=2, ensure_ascii=False) + "\n"
