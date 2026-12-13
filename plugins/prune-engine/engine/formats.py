"""Fail-closed, ANSI-aware output reducers for common developer tools."""

from collections import Counter
import os
import re

POTENTIAL_DIAGNOSTIC = re.compile(
    rb"\b(?:err(?:or)?s?|fail(?:ed|ure|ures)?|warn(?:ing)?s?|fatal|panic|"
    rb"exception|traceback|assertion|not ok|summary|total)\b",
    re.IGNORECASE,
)

ANSI_RE = re.compile(rb"\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))")
LINE_RE = re.compile(rb"[^\n]*\n|[^\n]+\Z")

INFO_MARK = "ℹ".encode()
CHECK_MARK = "✔".encode()
VITEST_CHECK = "✓".encode()
FAIL_MARK = "✖".encode()

NODE_SPEC_FOOTER = re.compile(
    rb"(?m)^" + INFO_MARK + rb" tests \d+\r?\n"
    rb"(?:" + INFO_MARK + rb" (?:suites|pass|fail|cancelled|skipped|todo) \d+\r?\n)*"
    + INFO_MARK + rb" duration_ms \d+(?:\.\d+)?(?:\r?\n|\Z)"
)
NODE_SPEC_PASS = re.compile(rb"^(?P<indent>[ \t]*)" + CHECK_MARK + rb" (?P<name>.+)$")
NODE_SPEC_DIRECTIVE = re.compile(rb"#\s*(?:SKIP|TODO)\b", re.IGNORECASE)
NODE_SPEC_FAILURES = re.compile(rb"^" + FAIL_MARK + rb" failing tests:\s*$")

PYTEST_HEADER = re.compile(rb"(?m)^=+ test session starts =+\r?$")
PYTEST_SUMMARY = re.compile(rb"(?m)^=+ .+ in \d+(?:\.\d+)?s(?: \([^)\r\n]+\))? =+\r?$")
PYTEST_SECTION_END = re.compile(
    rb"^=+ (?:FAILURES|ERRORS|warnings summary|short test summary info|.+ in \d+(?:\.\d+)?s(?: \([^)\r\n]+\))?) =+$"
)
PYTEST_PASS = re.compile(
    rb"^(?:\[gw\d+\][ \t]+\[\s*\d+%\][ \t]+PASSED[ \t]+\S+::.+|\S+::.+[ \t]+PASSED(?:[ \t]+\[\s*\d+%\])?)[ \t]*$"
)

JEST_VITEST_FOOTER = re.compile(
    rb"(?m)^[ \t]*(?:Test Suites:|Test Files(?::|[ \t]+))[^\r\n]+\r?\n"
    rb"(?:[^\r\n]*\r?\n){0,2}"
    rb"[ \t]*Tests(?::|[ \t]+)[^\r\n]+(?:\r?\n|\Z)"
)
JEST_PASS = re.compile(rb"^(?P<indent>[ \t]*)PASS[ \t]+\S.*$")
VITEST_PASS = re.compile(
    rb"^(?P<indent>[ \t]*)(?:" + VITEST_CHECK + rb"|" + CHECK_MARK + rb")[ \t]+\S.*$"
)

CARGO_RUNNING = re.compile(rb"(?m)^running \d+ tests?\r?$")
CARGO_RESULT = re.compile(rb"(?m)^test result: (?:ok|FAILED)\.")
CARGO_PASS = re.compile(rb"^test .+ \.\.\. ok$")

GO_RUN_MARKER = re.compile(rb"(?m)^=== RUN[ \t]+\S")
GO_PASS_OR_OK = re.compile(rb"(?m)^(?:[ \t]*--- PASS:[ \t]+\S|ok\t\S)")
GO_RUN_LINE = re.compile(rb"^=== RUN[ \t]+(?P<name>\S[^\r\n]*?)[ \t]*$")
GO_PASS_LINE = re.compile(
    rb"^(?P<indent>[ \t]*)--- PASS:[ \t]+(?P<name>\S[^\r\n]*?)[ \t]+\([^)\r\n]+\)[ \t]*$"
)

GIT_LONG_HEADER = re.compile(
    rb"(?m)^(?:On branch \S|HEAD detached (?:at|from) \S|Not currently on any branch\.)"
)
GIT_LONG_SECTIONS = re.compile(
    rb"(?m)^(?:Changes to be committed:|Changes not staged for commit:|Untracked files:|Ignored files:)\r?$"
)
GIT_COLLAPSIBLE_SECTIONS = frozenset({
    b"Changes to be committed:",
    b"Changes not staged for commit:",
    b"Untracked files:",
    b"Ignored files:",
})
GIT_LONG_CONFLICT = re.compile(
    rb"^(?:both (?:modified|added|deleted)|(?:deleted|added) by (?:us|them)):",
    re.IGNORECASE,
)
GIT_LONG_STATUS_PREFIX = re.compile(
    rb"^(?:modified|new file|deleted|renamed|copied|typechange):[ \t]+(?P<path>.+)$"
)
GIT_SHORT_LINE = re.compile(rb"^(?P<xy>[ MTADRC?!]{2}) (?P<path>.+)$")
GIT_CONFLICT_CODES = frozenset({b"UU", b"AA", b"DD", b"AU", b"UA", b"DU", b"UD"})

GIT_FLAGS_WITH_ARG = frozenset({
    "-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env",
})

DIFF_GIT_MARKER = re.compile(rb"(?m)^diff --git ")
DIFF_GIT_HEADER = re.compile(
    rb'^diff --git (?:"a/(?P<aq>[^"]+)"|a/(?P<a>.+?)) (?:"b/(?P<bq>[^"]+)"|b/(?P<b>.+))[ \t]*$'
)
LOCK_FILENAMES = frozenset({
    b"package-lock.json",
    b"pnpm-lock.yaml",
    b"yarn.lock",
    b"Cargo.lock",
    b"poetry.lock",
    b"uv.lock",
    b"composer.lock",
    b"Gemfile.lock",
})
GENERATED_SUFFIXES = (b".min.js", b".min.css", b".map")

INTERLEAVED_LOG_LINE = re.compile(
    rb"^(?:\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?[ \t]+)?"
    rb"(?P<level>INFO|DEBUG|TRACE) "
)

VITE_ASSET_GZIP = re.compile(
    rb"^[ \t]*\S+\.\w+[ \t]+\d+(?:\.\d+)?[ \t]*(?:kB|KB|MB|GB|KiB|MiB|B)[ \t]+"
    rb"(?:\xe2\x94\x82|\|)[ \t]*gzip:[ \t]*\d+(?:\.\d+)?[ \t]*(?:kB|KB|MB|GB|KiB|MiB|B)"
    rb"(?:[ \t]+(?:\xe2\x94\x82|\|)[ \t]*map:[ \t]*\d+(?:\.\d+)?[ \t]*(?:kB|KB|MB|GB|KiB|MiB|B))?[ \t]*$"
)
VITE_ASSET_PLAIN = re.compile(
    rb"^[ \t]*(?:\.?/)?(?:dist|build|out)/\S+\.\w+[ \t]+\d+(?:\.\d+)?[ \t]*(?:kB|KB|MB|GB|KiB|MiB|B)[ \t]*$"
)
VITE_MARKER = re.compile(
    rb"(?m)(?:building for \S+|\d+ modules transformed\.|built in \d+(?:\.\d+)?m?s)"
)
WEBPACK_ASSET = re.compile(
    rb"^[ \t]*(?:asset[ \t]+)?\S+[ \t]+\d+(?:\.\d+)?[ \t]*(?:bytes|B|kB|KB|KiB|MB|MiB|GB|GiB)[ \t]+"
    rb"[^\r\n]*\[(?:emitted|compared for emit|immutable|cached)\][^\r\n]*$"
)

BUILDKIT_LINE = re.compile(rb"^#(?P<step>\d+)[ \t]+(?P<body>.*)$")
BUILDKIT_PROGRESS_MARKER = re.compile(rb"(?m)^#\d+[ \t]+(?:DONE\b|CACHED\b)")
BUILDKIT_PROGRESS_BODY = re.compile(
    rb"^(?:DONE\b|CACHED\b|transferring\b|sha256:[0-9a-f]+|resolve\b|extracting\b|unpacking\b|loading\b)"
)
BUILDKIT_STEP_HEADER = re.compile(rb"^\[[^\]]+\][ \t]+")
BUILDKIT_FINAL_BODY = re.compile(rb"^(?:naming to\b|writing image\b)")

DOCKER_CLASSIC_STEP = re.compile(rb"(?m)^Step \d+/\d+ : ")
DOCKER_CLASSIC_CACHE = re.compile(rb"(?m)^[ \t]*---> Using cache[ \t]*\r?$")
DOCKER_CLASSIC_STEP_LINE = re.compile(rb"^Step \d+/\d+ : ")
DOCKER_CLASSIC_CACHE_LINE = re.compile(rb"^[ \t]*---> Using cache[ \t]*$")
DOCKER_CLASSIC_LAYER_LINE = re.compile(rb"^[ \t]*---> [0-9a-f]{10,64}[ \t]*$")

TSC_ERROR_LINE = re.compile(
    rb"^(?P<path>[^\r\n]+?)(?:\(\d+,\d+\):|:\d+:\d+ -)[ \t]+error[ \t]+(?P<code>TS\d{4,5}):[ \t]+"
)
TSC_FILE_COUNT_LINE = re.compile(rb"^[ \t]+\d+[ \t]+\S+")

ESLINT_SUMMARY = re.compile(
    rb"(?m)^" + FAIL_MARK + rb"[ \t]+\d+[ \t]+problems?[ \t]+\(\d+[ \t]+errors?,[ \t]+\d+[ \t]+warnings?\)\r?$"
)
ESLINT_WARNING_LINE = re.compile(
    rb"^(?:[ \t]+\d+:\d+[ \t]+warning[ \t]+\S|[^\r\n]+: line \d+, col \d+, Warning - )"
)


def strip_ansi(raw):
    """Strip ANSI escape sequences for pattern matching without mutating callers' bytes."""
    return ANSI_RE.sub(b"", raw) if b"\x1b" in raw else raw


def _strip_eol(raw):
    if raw.endswith(b"\r\n"):
        return raw[:-2]
    if raw.endswith(b"\n"):
        return raw[:-1]
    return raw


def _line_ending(raw):
    return b"\r\n" if raw.endswith(b"\r\n") else b"\n"


def _split_lines(data):
    return [match.group() for match in LINE_RE.finditer(data)]


def _collapse_item_runs(items, *, minimum=4, keep_head=1, keep_tail=1, notice_fn=None):
    """Collapse contiguous runs sharing a non-None key into head + notice + tail."""
    result = []
    run = []
    run_key = None
    changed = False

    def flush():
        nonlocal changed
        if not run:
            return
        if len(run) >= minimum:
            changed = True
            head = run[:keep_head]
            tail = run[-keep_tail:]
            omitted = run[keep_head:-keep_tail]
            ending = _line_ending(head[0][0])
            notice = notice_fn(omitted) if notice_fn else f"[prune] {len(omitted)} passing tests omitted".encode()
            result.extend(raw for raw, _ in head)
            result.append(notice + ending)
            result.extend(raw for raw, _ in tail)
        else:
            result.extend(raw for raw, _ in run)
        run.clear()

    for raw, key, meta in items:
        if key is not None:
            if run and key != run_key:
                flush()
            run_key = key
            run.append((raw, meta))
        else:
            flush()
            run_key = None
            result.append(raw)
    flush()
    return b"".join(result) if changed else None


def compact_node_spec(data):
    """Compact consecutive simple passing test lines in Node --test spec output."""
    if INFO_MARK not in data:
        return data
    stripped = strip_ansi(data)
    if not NODE_SPEC_FOOTER.search(stripped):
        return data

    items = []
    in_failures = False
    for raw in _split_lines(data):
        clean = strip_ansi(_strip_eol(raw))
        if NODE_SPEC_FAILURES.match(clean):
            in_failures = True
        key = None
        if not in_failures:
            match = NODE_SPEC_PASS.match(clean)
            if (
                match
                and match["name"].strip()
                and not NODE_SPEC_DIRECTIVE.search(clean)
                and not POTENTIAL_DIAGNOSTIC.search(clean)
            ):
                key = match["indent"]
        items.append((raw, key, None))
    reduced = _collapse_item_runs(items, minimum=4)
    return reduced if reduced is not None else data


def compact_pytest(data):
    """Compact consecutive verbose PASSED lines in pytest output."""
    if b"test session starts" not in data:
        return data
    stripped = strip_ansi(data)
    if not (PYTEST_HEADER.search(stripped) and PYTEST_SUMMARY.search(stripped)):
        return data

    items = []
    in_tests = False
    for raw in _split_lines(data):
        clean = strip_ansi(_strip_eol(raw))
        if PYTEST_HEADER.match(clean):
            in_tests = True
            items.append((raw, None, None))
            continue
        if in_tests and PYTEST_SECTION_END.match(clean):
            in_tests = False
            items.append((raw, None, None))
            continue
        key = None
        if in_tests and PYTEST_PASS.match(clean) and not POTENTIAL_DIAGNOSTIC.search(clean):
            key = b"pytest"
        items.append((raw, key, None))
    reduced = _collapse_item_runs(items, minimum=4)
    return reduced if reduced is not None else data


def compact_jest_vitest(data):
    """Compact consecutive passing file/suite lines in Jest or Vitest output."""
    if b"Test Suites:" not in data and b"Test Files" not in data:
        return data
    stripped = strip_ansi(data)
    if not JEST_VITEST_FOOTER.search(stripped):
        return data

    items = []
    for raw in _split_lines(data):
        clean = strip_ansi(_strip_eol(raw))
        key = None
        if not POTENTIAL_DIAGNOSTIC.search(clean):
            match = JEST_PASS.match(clean)
            if match:
                key = (b"jest", match["indent"])
            else:
                match = VITEST_PASS.match(clean)
                if match and not NODE_SPEC_DIRECTIVE.search(clean):
                    key = (b"vitest", match["indent"])
        items.append((raw, key, None))
    reduced = _collapse_item_runs(items, minimum=4)
    return reduced if reduced is not None else data


def compact_cargo_test(data):
    """Compact consecutive passing test lines in Rust cargo test output."""
    if b"test result:" not in data or b"running " not in data:
        return data
    stripped = strip_ansi(data)
    if not (CARGO_RUNNING.search(stripped) and CARGO_RESULT.search(stripped)):
        return data

    items = []
    for raw in _split_lines(data):
        clean = strip_ansi(_strip_eol(raw))
        key = b"cargo" if CARGO_PASS.match(clean) and not POTENTIAL_DIAGNOSTIC.search(clean) else None
        items.append((raw, key, None))
    reduced = _collapse_item_runs(items, minimum=4)
    return reduced if reduced is not None else data


def compact_go_test(data):
    """Compact consecutive passing === RUN / --- PASS: blocks in go test output."""
    if b"=== RUN" not in data:
        return data
    stripped = strip_ansi(data)
    if not (GO_RUN_MARKER.search(stripped) and GO_PASS_OR_OK.search(stripped)):
        return data

    lines = _split_lines(data)
    cleaned = [strip_ansi(_strip_eol(raw)) for raw in lines]
    items = []
    index = 0
    total = len(lines)
    while index < total:
        run_match = GO_RUN_LINE.match(cleaned[index])
        if run_match and index + 1 < total:
            pass_match = GO_PASS_LINE.match(cleaned[index + 1])
            if (
                pass_match
                and not pass_match["indent"]
                and pass_match["name"] == run_match["name"]
                and not POTENTIAL_DIAGNOSTIC.search(cleaned[index])
                and not POTENTIAL_DIAGNOSTIC.search(cleaned[index + 1])
            ):
                items.append((lines[index] + lines[index + 1], (b"pair", b""), None))
                index += 2
                continue
        pass_match = GO_PASS_LINE.match(cleaned[index])
        if pass_match and pass_match["indent"] and not POTENTIAL_DIAGNOSTIC.search(cleaned[index]):
            items.append((lines[index], (b"subpass", pass_match["indent"]), None))
            index += 1
            continue
        items.append((lines[index], None, None))
        index += 1

    reduced = _collapse_item_runs(items, minimum=4)
    return reduced if reduced is not None else data


def is_git_status_command(command):
    """Return True when command argv invokes `git status`."""
    if not command:
        return False
    executable = os.path.basename(command[0]).lower()
    if executable not in ("git", "git.exe"):
        return False
    index = 1
    while index < len(command):
        arg = command[index]
        if arg in GIT_FLAGS_WITH_ARG:
            index += 2
            continue
        if arg.startswith("-"):
            index += 1
            continue
        return arg == "status"
    return False


def _top_dir(raw_path):
    path = raw_path.strip().strip(b'"').replace(b"\\", b"/")
    if b" -> " in path:
        path = path.rsplit(b" -> ", 1)[1].strip().strip(b'"')
    while path.startswith(b"./"):
        path = path[2:]
    if b"/" in path:
        head = path.split(b"/", 1)[0]
        if head:
            return head.decode("utf-8", errors="replace")
    return "."


def _git_status_notice(omitted):
    counts = Counter(_top_dir(path) for _, path in omitted)
    top = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:3]
    summary = ", ".join(f"{name}: {count}" for name, count in top)
    return f"[prune] {len(omitted)} lines omitted (top dirs: {summary})".encode()


def _is_git_status_long(stripped):
    return bool(GIT_LONG_HEADER.search(stripped) and GIT_LONG_SECTIONS.search(stripped))


def compact_git_status(data, *, is_git_status=False):
    """Compact long contiguous blocks of normal git status lines."""
    has_long_marker = (
        b"On branch " in data
        or b"HEAD detached " in data
        or b"Not currently on any branch." in data
    )
    if not has_long_marker and not is_git_status:
        return data

    stripped = strip_ansi(data)
    if has_long_marker and _is_git_status_long(stripped):
        items = []
        section = None
        for raw in _split_lines(data):
            clean = strip_ansi(_strip_eol(raw))
            if clean in GIT_COLLAPSIBLE_SECTIONS:
                section = clean
                items.append((raw, None, None))
                continue
            if clean == b"Unmerged paths:":
                section = b"unmerged"
                items.append((raw, None, None))
                continue
            if not clean:
                items.append((raw, None, None))
                continue
            if clean.startswith(b"  ("):
                items.append((raw, None, None))
                continue
            if section in GIT_COLLAPSIBLE_SECTIONS and (clean.startswith(b"\t") or clean.startswith(b"    ")):
                body = clean.lstrip(b" \t")
                if body and not GIT_LONG_CONFLICT.match(body) and not POTENTIAL_DIAGNOSTIC.search(clean):
                    status_match = GIT_LONG_STATUS_PREFIX.match(body)
                    path = status_match["path"] if status_match else body
                    items.append((raw, section, path))
                    continue
                items.append((raw, None, None))
                continue
            section = None
            items.append((raw, None, None))
        reduced = _collapse_item_runs(
            items, minimum=16, keep_head=5, keep_tail=2, notice_fn=_git_status_notice,
        )
        return reduced if reduced is not None else data

    if not is_git_status:
        return data

    items = []
    for raw in _split_lines(data):
        clean = strip_ansi(_strip_eol(raw))
        match = GIT_SHORT_LINE.match(clean)
        if (
            match
            and match["xy"] != b"  "
            and match["xy"] not in GIT_CONFLICT_CODES
            and not POTENTIAL_DIAGNOSTIC.search(clean)
        ):
            items.append((raw, b"short", match["path"]))
        else:
            items.append((raw, None, None))
    reduced = _collapse_item_runs(
        items, minimum=16, keep_head=5, keep_tail=2, notice_fn=_git_status_notice,
    )
    return reduced if reduced is not None else data


def _is_generated_or_lock_path(path):
    name = path.replace(b"\\", b"/").rsplit(b"/", 1)[-1]
    if name in LOCK_FILENAMES:
        return True
    return any(len(name) > len(suffix) and name.endswith(suffix) for suffix in GENERATED_SUFFIXES)


def compact_git_diff(data):
    """Collapse only oversized lockfile/generated-bundle diffs, leaving normal code verbatim."""
    if b"diff --git " not in data:
        return data
    stripped = strip_ansi(data)
    if not DIFF_GIT_MARKER.search(stripped):
        return data

    sections = []
    preamble = []
    current_header = None
    current_paths = None
    current_body = []

    for raw in _split_lines(data):
        clean = strip_ansi(_strip_eol(raw))
        header_match = DIFF_GIT_HEADER.match(clean)
        if header_match:
            if current_header is not None:
                sections.append((current_header, current_paths, current_body))
            current_header = raw
            a_path = header_match["aq"] or header_match["a"]
            b_path = header_match["bq"] or header_match["b"]
            current_paths = (a_path, b_path)
            current_body = []
        elif current_header is None:
            preamble.append(raw)
        else:
            current_body.append(raw)

    if current_header is not None:
        sections.append((current_header, current_paths, current_body))
    if not sections:
        return data

    result = list(preamble)
    changed = False
    for header, (a_path, b_path), body in sections:
        if (
            len(body) > 40
            and _is_generated_or_lock_path(a_path)
            and _is_generated_or_lock_path(b_path)
        ):
            changed = True
            result.append(header)
            ending = _line_ending(header)
            result.append(f"[prune] {len(body)} diff lines omitted for generated/lock file".encode() + ending)
        else:
            result.append(header)
            result.extend(body)
    return b"".join(result) if changed else data


def is_recognized_git_output(data, *, is_git_status=False):
    """Return True when data is a recognized git diff or git status stream."""
    if b"diff --git " in data and DIFF_GIT_MARKER.search(strip_ansi(data)):
        return True
    if is_git_status:
        return True
    if (
        b"On branch " in data
        or b"HEAD detached " in data
        or b"Not currently on any branch." in data
    ) and _is_git_status_long(strip_ansi(data)):
        return True
    return False


def compact_cr_progress(data):
    """Collapse bare-CR terminal progress bar overwrites on single lines without touching CRLF."""
    if b"\r" not in data:
        return data
    result = []
    changed = False
    for raw in _split_lines(data):
        if raw.endswith(b"\r\n"):
            body, eol = raw[:-2], b"\r\n"
        elif raw.endswith(b"\n"):
            body, eol = raw[:-1], b"\n"
        else:
            body, eol = raw, b""
        if b"\r" in body:
            segments = body.split(b"\r")
            non_empty = [seg for seg in segments if strip_ansi(seg).strip()]
            if (
                len(non_empty) >= 4
                and not any(POTENTIAL_DIAGNOSTIC.search(strip_ansi(seg)) for seg in segments)
            ):
                result.append(non_empty[-1] + eol)
                changed = True
                continue
        result.append(raw)
    return b"".join(result) if changed else data


def compact_interleaved_logs(data):
    """Collapse long contiguous runs in explicit multi-level INFO + DEBUG/TRACE log streams."""
    if b"INFO" not in data or (b"DEBUG" not in data and b"TRACE" not in data):
        return data
    items = []
    info_count = 0
    debug_count = 0
    for raw in _split_lines(data):
        clean = strip_ansi(_strip_eol(raw))
        match = INTERLEAVED_LOG_LINE.match(clean)
        if match and not POTENTIAL_DIAGNOSTIC.search(clean):
            if match["level"] == b"INFO":
                info_count += 1
            else:
                debug_count += 1
            items.append((raw, b"log", None))
        else:
            items.append((raw, None, None))
    if info_count < 1 or debug_count < 1 or (info_count + debug_count) < 40:
        return data
    reduced = _collapse_item_runs(
        items,
        minimum=16,
        keep_head=1,
        keep_tail=1,
        notice_fn=lambda omitted: f"[prune] {len(omitted)} log lines omitted".encode(),
    )
    return reduced if reduced is not None else data


def _compact_asset_table(data):
    """Collapse long contiguous Vite or Webpack asset emission tables."""
    has_vite_hint = b"gzip:" in data or b"built in " in data or b"modules transformed" in data or b"building for " in data
    has_webpack_hint = b"[emitted]" in data or b"[compared for emit]" in data or b"[immutable]" in data or b"[cached]" in data
    if not has_vite_hint and not has_webpack_hint:
        return data
    stripped = strip_ansi(data)
    vite_context = has_vite_hint and bool(VITE_MARKER.search(stripped))
    items = []
    for raw in _split_lines(data):
        clean = strip_ansi(_strip_eol(raw))
        key = None
        if not POTENTIAL_DIAGNOSTIC.search(clean):
            if VITE_ASSET_GZIP.match(clean) or (vite_context and VITE_ASSET_PLAIN.match(clean)):
                key = b"vite"
            elif has_webpack_hint and WEBPACK_ASSET.match(clean):
                key = b"webpack"
        items.append((raw, key, None))
    reduced = _collapse_item_runs(
        items,
        minimum=16,
        keep_head=4,
        keep_tail=2,
        notice_fn=lambda omitted: f"[prune] {len(omitted)} build lines omitted".encode(),
    )
    return reduced if reduced is not None else data


def _compact_docker_build(data):
    """Collapse long contiguous progress/cache runs in Docker BuildKit or classic Docker builds."""
    has_buildkit = b"#" in data and (b"DONE" in data or b"CACHED" in data)
    has_classic = b"Step " in data and b"Using cache" in data
    if not has_buildkit and not has_classic:
        return data

    stripped = strip_ansi(data)
    if has_buildkit and BUILDKIT_PROGRESS_MARKER.search(stripped):
        lines = _split_lines(data)
        cleaned = [strip_ansi(_strip_eol(raw)) for raw in lines]
        step_done_or_cached = set()
        step_tainted = set()
        for clean in cleaned:
            match = BUILDKIT_LINE.match(clean)
            if not match:
                continue
            step = match["step"]
            body = match["body"]
            if POTENTIAL_DIAGNOSTIC.search(clean) or BUILDKIT_FINAL_BODY.match(body):
                step_tainted.add(step)
            elif body.startswith(b"DONE") or body.startswith(b"CACHED"):
                step_done_or_cached.add(step)
            elif not (BUILDKIT_PROGRESS_BODY.match(body) or BUILDKIT_STEP_HEADER.match(body)):
                step_tainted.add(step)

        items = []
        for raw, clean in zip(lines, cleaned):
            key = None
            match = BUILDKIT_LINE.match(clean)
            if match and not POTENTIAL_DIAGNOSTIC.search(clean):
                step = match["step"]
                body = match["body"]
                if not BUILDKIT_FINAL_BODY.match(body):
                    if BUILDKIT_PROGRESS_BODY.match(body):
                        key = b"buildkit"
                    elif (
                        BUILDKIT_STEP_HEADER.match(body)
                        and step in step_done_or_cached
                        and step not in step_tainted
                    ):
                        key = b"buildkit"
            items.append((raw, key, None))
        reduced = _collapse_item_runs(
            items,
            minimum=12,
            keep_head=2,
            keep_tail=1,
            notice_fn=lambda omitted: f"[prune] {len(omitted)} build lines omitted".encode(),
        )
        return reduced if reduced is not None else data

    if has_classic and DOCKER_CLASSIC_STEP.search(stripped) and DOCKER_CLASSIC_CACHE.search(stripped):
        lines = _split_lines(data)
        cleaned = [strip_ansi(_strip_eol(raw)) for raw in lines]
        total = len(lines)
        items = []
        index = 0
        while index < total:
            clean = cleaned[index]
            if DOCKER_CLASSIC_STEP_LINE.match(clean) and not POTENTIAL_DIAGNOSTIC.search(clean):
                look = index + 1
                pure_cache = False
                all_cache_or_layer = True
                while look < total and not DOCKER_CLASSIC_STEP_LINE.match(cleaned[look]):
                    sub = cleaned[look]
                    if POTENTIAL_DIAGNOSTIC.search(sub):
                        all_cache_or_layer = False
                        break
                    if DOCKER_CLASSIC_CACHE_LINE.match(sub):
                        pure_cache = True
                        look += 1
                    elif DOCKER_CLASSIC_LAYER_LINE.match(sub):
                        look += 1
                    else:
                        all_cache_or_layer = False
                        break
                if all_cache_or_layer and (pure_cache or look > index + 1):
                    for pos in range(index, look):
                        items.append((lines[pos], b"docker-classic", None))
                    index = look
                    continue
            if (
                (DOCKER_CLASSIC_CACHE_LINE.match(clean) or DOCKER_CLASSIC_LAYER_LINE.match(clean))
                and not POTENTIAL_DIAGNOSTIC.search(clean)
            ):
                items.append((lines[index], b"docker-classic", None))
            else:
                items.append((lines[index], None, None))
            index += 1
        reduced = _collapse_item_runs(
            items,
            minimum=12,
            keep_head=2,
            keep_tail=1,
            notice_fn=lambda omitted: f"[prune] {len(omitted)} build lines omitted".encode(),
        )
        return reduced if reduced is not None else data

    return data


def compact_build_output(data):
    """Compact noisy Vite/Webpack asset tables or Docker build cache/progress streams."""
    reduced = _compact_asset_table(data)
    if reduced is not data:
        return reduced
    return _compact_docker_build(data)


def _compact_tsc(data):
    """Deduplicate repeated TypeScript error codes (>= 12) while keeping all distinct codes verbatim."""
    if b"TS" not in data or b"error" not in data:
        return data
    entries = []
    counts = Counter()
    lines = _split_lines(data)
    index = 0
    total = len(lines)
    while index < total:
        raw = lines[index]
        clean = strip_ansi(_strip_eol(raw))
        match = TSC_ERROR_LINE.match(clean)
        if match:
            code = match["code"]
            chunk = [raw]
            index += 1
            while index < total:
                next_clean = strip_ansi(_strip_eol(lines[index]))
                if (
                    next_clean.startswith(b"  ")
                    and not TSC_ERROR_LINE.match(next_clean)
                    and not TSC_FILE_COUNT_LINE.match(next_clean)
                ):
                    chunk.append(lines[index])
                    index += 1
                else:
                    break
            counts[code] += 1
            entries.append((code, b"".join(chunk)))
        else:
            entries.append((None, raw))
            index += 1

    repeated = {code: count for code, count in counts.items() if count >= 12}
    if not repeated:
        return data

    result = []
    seen = Counter()
    for code, raw in entries:
        if code is None or code not in repeated:
            result.append(raw)
            continue
        idx = seen[code]
        seen[code] += 1
        total_for_code = repeated[code]
        if idx < 5 or idx >= total_for_code - 2:
            result.append(raw)
        elif idx == 5:
            omitted = total_for_code - 7
            ending = _line_ending(raw)
            code_text = code.decode("ascii")
            result.append(f"[prune] {omitted} additional {code_text} errors omitted".encode() + ending)
    return b"".join(result)


def _compact_eslint(data):
    """Collapse contiguous ESLint warning runs (>= 8) while keeping errors and summary verbatim."""
    if FAIL_MARK not in data or b"problem" not in data:
        return data
    stripped = strip_ansi(data)
    if not ESLINT_SUMMARY.search(stripped):
        return data
    items = []
    for raw in _split_lines(data):
        clean = strip_ansi(_strip_eol(raw))
        key = b"eslint-warn" if ESLINT_WARNING_LINE.match(clean) else None
        items.append((raw, key, None))
    reduced = _collapse_item_runs(
        items,
        minimum=8,
        keep_head=3,
        keep_tail=1,
        notice_fn=lambda omitted: f"[prune] {len(omitted)} lint warning lines omitted".encode(),
    )
    return reduced if reduced is not None else data


def compact_linter(data):
    """Compact repeated TypeScript error codes or contiguous ESLint warning runs."""
    reduced = _compact_tsc(data)
    if reduced is not data:
        return reduced
    return _compact_eslint(data)
