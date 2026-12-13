"""Reduce known output patterns and leave other bytes untouched."""

import re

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
POTENTIAL_DIAGNOSTIC = re.compile(
    rb"\b(?:err(?:or)?s?|fail(?:ed|ure|ures)?|warn(?:ing)?s?|fatal|panic|"
    rb"exception|traceback|assertion|not ok|summary|total)\b",
    re.IGNORECASE,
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


def compact_auto(data):
    """Recognize native TAP or strictly numbered progress without guessing a prefix."""
    if data.startswith(TAP_HEADERS):
        return compact_tap(data, summarize_passes=True)
    return summarize_numbered_runs(
        data, NUMBERED_PROGRESS.finditer(data), minimum=16, label="[prune] {count} progress lines",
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


def compact_progress(data, prefix):
    """Shorten adjacent runs of known progress lines, keeping their boundaries."""
    result = []
    first = last = b""
    count = 0

    def finish_run():
        if count >= 4:
            ending = b"\r\n" if first.endswith(b"\r\n") else b"\n"
            result.extend((first, f"[prune] {count - 2} progress lines omitted".encode() + ending, last))
        elif count:
            result.extend(short_run)

    short_run = []
    # Split on LF only. Other control bytes belong to the original line.
    for line in re.finditer(rb"[^\n]*\n|[^\n]+\Z", data):
        value = line.group()
        if value.startswith(prefix) and not POTENTIAL_DIAGNOSTIC.search(value):
            if not count:
                first = value
            count += 1
            last = value
            if count <= 3:
                short_run.append(value)
        else:
            finish_run()
            count = 0
            short_run.clear()
            result.append(value)
    finish_run()
    return b"".join(result)
