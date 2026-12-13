"""Reduce known output patterns and leave other bytes untouched."""

import re

from .formats import (
    POTENTIAL_DIAGNOSTIC,
    _strip_eol,
    compact_build_output,
    compact_cargo_test,
    compact_cr_progress,
    compact_git_diff,
    compact_git_status,
    compact_go_test,
    compact_interleaved_logs,
    compact_jest_vitest,
    compact_linter,
    compact_node_spec,
    compact_pytest,
    is_git_status_command,
    is_recognized_git_output,
    strip_ansi,
)

TAP_HEADERS = (b"TAP version 13\n", b"TAP version 13\r\n")
NODE_TAP_FOOTER = re.compile(
    rb"(?m)^1\.\.\d+\r?\n# tests \d+\r?\n# suites \d+\r?\n"
    rb"# pass \d+\r?\n# fail \d+\r?\n# cancelled \d+\r?\n"
    rb"# skipped \d+\r?\n# todo \d+\r?\n# duration_ms [\d.]+(?:\r?\n)?\Z"
)
TIMING_BLOCK = rb"  ---\r?\n  duration_ms: \d+(?:\.\d+)?\r?\n(?:  type: 'test'\r?\n)?  \.\.\.\r?\n"
PASS_TIMING = re.compile(rb"(?m)^(ok \d+ - [^\r\n#]+\r?\n)" + TIMING_BLOCK)
SIMPLE_PASS = re.compile(
    rb"(?m)^(?:# Subtest: (?P<heading>[^\r\n#]+)\r?\n)?"
    rb"ok (?P<number>[1-9][0-9]{0,8}) - (?P<name>[^\r\n#]+)(?P<newline>\r?\n)"
    + TIMING_BLOCK
)
NUMBERED_PROGRESS = re.compile(
    rb"(?m)^(?P<prefix>INFO (?:processing|prepared fixture) )"
    rb"(?P<number>0|[1-9][0-9]{0,8})(?P<newline>\r?\n)"
)


def compact_tap(data, *, summarize_passes=False):
    """Remove simple success timings and optionally group adjacent TAP passes."""
    if not data.startswith(TAP_HEADERS):
        return data
    if not NODE_TAP_FOOTER.search(data):
        return data
    if summarize_passes:
        passes = (match for match in SIMPLE_PASS.finditer(data) if is_simple_pass(match))
        data = summarize_numbered_runs(data, passes, minimum=4, label="# [prune] {count} passing tests")
    return PASS_TIMING.sub(rb"\1", data)


def is_simple_pass(match):
    name = match["name"]
    return match["heading"] in (None, name) and not POTENTIAL_DIAGNOSTIC.search(name)


def compact_auto(data, *, command=None):
    """Recognize native test/git/linter/build/log formats or strictly numbered progress without guessing."""
    if data.startswith(TAP_HEADERS):
        return compact_tap(data, summarize_passes=True)
    for reducer in (
        compact_node_spec,
        compact_pytest,
        compact_jest_vitest,
        compact_cargo_test,
        compact_go_test,
    ):
        reduced = reducer(data)
        if reduced is not data:
            return reduced
    git_status = is_git_status_command(command)
    if is_recognized_git_output(data, is_git_status=git_status):
        reduced = compact_git_status(data, is_git_status=git_status)
        if reduced is not data:
            return reduced
        return compact_git_diff(data)
    work = compact_cr_progress(data)
    for reducer in (
        compact_linter,
        compact_build_output,
        compact_interleaved_logs,
    ):
        reduced = reducer(work)
        if reduced is not work:
            return reduced
    return summarize_numbered_runs(
        work, NUMBERED_PROGRESS.finditer(work), minimum=16, label="[prune] {count} progress lines",
        match_groups=("prefix", "newline"),
    )


def consecutive_runs(records, match_groups):
    """Yield byte-adjacent matches with consecutive numbers and matching labels."""
    first = previous = None
    previous_number = 0
    count = 0
    for record in records:
        number = int(record["number"])
        adjacent = (
            previous is not None and record.start() == previous.end() and number == previous_number + 1
            and all(record[group] == previous[group] for group in match_groups)
        )
        if first is not None and not adjacent:
            yield first, previous, count
            first = None
            count = 0
        first = first if first is not None else record
        previous = record
        previous_number = number
        count += 1
    if first is not None:
        yield first, previous, count


def summarize_numbered_runs(data, records, *, minimum, label, match_groups=()):
    parts = []
    cursor = 0
    for first, last, count in consecutive_runs(records, match_groups):
        if count < minimum:
            continue
        start_number = int(first["number"]) + 1
        end_number = int(last["number"]) - 1
        description = label.format(count=count - 2)
        notice = f"{description} omitted ({start_number}-{end_number})".encode()
        parts.extend((data[cursor:first.end()], notice + first["newline"]))
        cursor = last.start()
    if not parts:
        return data
    parts.append(data[cursor:])
    return b"".join(parts)


def _is_interleaved_debug(raw):
    clean = strip_ansi(_strip_eol(raw))
    return (
        (clean.startswith(b"DEBUG ") or clean.startswith(b"TRACE "))
        and not POTENTIAL_DIAGNOSTIC.search(clean)
    )


def compact_progress(data, prefix):
    """Shorten adjacent runs of known progress lines, folding interleaved DEBUG/TRACE lines."""
    result = []
    first = last = b""
    count = 0
    debug_count = 0
    pending_debug = []
    buffered = []

    def finish_run():
        nonlocal first, last, count, debug_count
        if count >= 4:
            ending = b"\r\n" if first.endswith(b"\r\n") else b"\n"
            omitted = count - 2
            if debug_count:
                notice = f"[prune] {omitted} progress lines and {debug_count} debug lines omitted".encode()
            else:
                notice = f"[prune] {omitted} progress lines omitted".encode()
            result.extend((first, notice + ending, last))
            if pending_debug:
                result.extend(pending_debug)
        elif count:
            result.extend(buffered)
        first = last = b""
        count = 0
        debug_count = 0
        pending_debug.clear()
        buffered.clear()

    # Split on LF only. Other control bytes belong to the original line.
    for line in re.finditer(rb"[^\n]*\n|[^\n]+\Z", data):
        value = line.group()
        if value.startswith(prefix) and not POTENTIAL_DIAGNOSTIC.search(value):
            if not count:
                first = value
            elif pending_debug:
                debug_count += len(pending_debug)
                pending_debug.clear()
            count += 1
            last = value
            if count < 4:
                buffered.append(value)
            elif buffered:
                buffered.clear()
        elif count and _is_interleaved_debug(value):
            pending_debug.append(value)
            if count < 4:
                buffered.append(value)
        else:
            finish_run()
            result.append(value)
    finish_run()
    return b"".join(result)
