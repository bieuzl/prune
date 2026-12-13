"""Execute a command and compact its combined output, inspect logs, or report local stats."""

import argparse
from collections import deque
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

from engine.reduce import compact_auto, compact_progress, compact_tap
from engine.stats import format_stats, load_stats, record_run, reset_stats

MAX_REDUCTION_BYTES = 16 * 1024 * 1024
DEFAULT_INSPECT_CONTEXT = 3
DEFAULT_INSPECT_MAX_LINES = 120


@contextmanager
def capture(path):
    if path is None:
        with tempfile.TemporaryFile() as stream:
            yield stream
    else:
        # An exclusive open protects existing files and refuses symlinks.
        with open(path, "x+b", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
            yield stream


def execute(options, original):
    child = subprocess.run(options.command[1:], stdout=original, stderr=subprocess.STDOUT)
    size = original.tell()
    original.seek(0)
    if size > MAX_REDUCTION_BYTES or (options.format == "plain" and not options.progress_prefix):
        shutil.copyfileobj(original, sys.stdout.buffer)
        out_bytes = size
        shortened = False
    else:
        data = original.read()
        output = data
        if options.format == "auto":
            output = compact_auto(data, command=options.command[1:])
        elif options.format == "node-tap":
            output = compact_tap(data, summarize_passes=options.summarize_passes)
        if options.progress_prefix:
            output = compact_progress(output, os.fsencode(options.progress_prefix))
        sys.stdout.buffer.write(output)
        out_bytes = len(output)
        shortened = output != data
    status = 128 - child.returncode if child.returncode < 0 else child.returncode
    record_run(
        command=options.command[1:],
        raw_bytes=size,
        out_bytes=out_bytes,
        shortened=shortened,
        status=status,
    )
    return status, shortened


def cleanup_stale_logs(max_age_seconds=86400):
    """Best-effort silent removal of old private prune-*.log files in tempdir."""
    try:
        cutoff = time.time() - max_age_seconds
        uid = os.getuid() if hasattr(os, "getuid") else None
        temp_dir = tempfile.gettempdir()
        with os.scandir(temp_dir) as entries:
            for entry in entries:
                name = entry.name
                if not (name.startswith("prune-") and name.endswith(".log")):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                    if not stat.S_ISREG(info.st_mode):
                        continue
                    if uid is not None and info.st_uid != uid:
                        continue
                    if info.st_mtime < cutoff:
                        os.unlink(entry.path)
                except OSError:
                    continue
    except OSError:
        return


def run_with_failure_log(options):
    cleanup_stale_logs()
    keep = False
    with tempfile.NamedTemporaryFile(prefix="prune-", suffix=".log", delete=False) as original:
        path = Path(original.name)
        try:
            status, shortened = execute(options, original)
            keep = status != 0 and shortened
            if keep:
                sys.stdout.buffer.flush()
                print(f"[prune] Original failure log: {path}", file=sys.stderr)
            return status
        finally:
            if not keep:
                original.close()
                path.unlink(missing_ok=True)


def parse_line_range(spec):
    if ":" not in spec:
        raise ValueError("expected START:END")
    start_str, end_str = spec.split(":", 1)
    if ":" in end_str or (not start_str and not end_str):
        raise ValueError("expected START:END")
    if start_str:
        if not start_str.isdigit() or int(start_str) < 1:
            raise ValueError("start line must be a positive integer")
        start = int(start_str)
    else:
        start = 1
    if end_str:
        if not end_str.isdigit() or int(end_str) < 1:
            raise ValueError("end line must be a positive integer")
        end = int(end_str)
        if end < start:
            raise ValueError("end line must be >= start line")
    else:
        end = None
    return start, end


def _decode_line(raw):
    if raw.endswith(b"\r\n"):
        raw = raw[:-2]
    elif raw.endswith(b"\n"):
        raw = raw[:-1]
    return raw.decode("utf-8", errors="replace")


def inspect_log(path, *, match=None, pattern_re=None, line_range=None, context=None, max_lines=None):
    """Stream and surgically query a saved log file without loading it into memory."""
    ctx = DEFAULT_INSPECT_CONTEXT if context is None else max(0, min(50, context))
    cap = DEFAULT_INSPECT_MAX_LINES if max_lines is None else max(1, min(1000, max_lines))

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise OSError(errno.EINVAL, "refusing to inspect non-regular file", str(path))
        size_bytes = info.st_size
    except BaseException:
        os.close(fd)
        raise

    with os.fdopen(fd, "rb") as stream:
        if match is None and line_range is None:
            first_lines = []
            last_lines = deque(maxlen=20)
            total = 0
            for lineno, raw in enumerate(stream, 1):
                total = lineno
                if lineno <= 20:
                    first_lines.append((lineno, _decode_line(raw)))
                last_lines.append((lineno, raw))

            print(f"[prune] {path.name}: {total} lines, {size_bytes} bytes")
            emitted = 0
            capped = False
            if total <= 40:
                rows = first_lines + [(n, _decode_line(r)) for n, r in last_lines if n > 20]
                for lineno, text in rows:
                    if emitted < cap:
                        print(f"{lineno}: {text}")
                        emitted += 1
                    else:
                        capped = True
                        break
            else:
                for lineno, text in first_lines:
                    if emitted < cap:
                        print(f"{lineno}: {text}")
                        emitted += 1
                    else:
                        capped = True
                        break
                if not capped:
                    print(f"[prune] ... ({total - 40} lines omitted) ...")
                    for lineno, raw in last_lines:
                        if emitted < cap:
                            print(f"{lineno}: {_decode_line(raw)}")
                            emitted += 1
                        else:
                            capped = True
                            break
            if capped:
                print(f"[prune] output capped at {cap} lines (total lines: {total})")
            return 0

        if match is not None:
            if pattern_re is not None:
                matcher = pattern_re.search
            else:
                needle = match.lower()
                matcher = lambda text: needle in text.lower()
            before = deque(maxlen=ctx)
            after_remaining = 0
            last_emitted = 0
            emitted = 0
            matches = 0
            capped = False
            total = 0
            for lineno, raw in enumerate(stream, 1):
                total = lineno
                if line_range is not None:
                    start, end = line_range
                    if lineno < start or (end is not None and lineno > end):
                        continue
                text = _decode_line(raw)
                if matcher(text):
                    matches += 1
                    for b_no, b_text in before:
                        if b_no > last_emitted:
                            if emitted < cap:
                                print(f"{b_no}: {b_text}")
                                emitted += 1
                                last_emitted = b_no
                            else:
                                capped = True
                    before.clear()
                    if lineno > last_emitted:
                        if emitted < cap:
                            print(f"{lineno}: {text}")
                            emitted += 1
                            last_emitted = lineno
                        else:
                            capped = True
                    after_remaining = ctx
                elif after_remaining > 0:
                    if emitted < cap:
                        print(f"{lineno}: {text}")
                        emitted += 1
                        last_emitted = lineno
                    else:
                        capped = True
                    after_remaining -= 1
                elif ctx > 0:
                    before.append((lineno, text))
            if capped:
                print(f"[prune] output capped at {cap} lines (total lines: {total})")
            elif matches == 0:
                print(f"[prune] 0 matches (total lines: {total})")
            return 0

        start, end = line_range
        emitted = 0
        capped = False
        total = 0
        for lineno, raw in enumerate(stream, 1):
            total = lineno
            if lineno < start or (end is not None and lineno > end):
                continue
            if emitted < cap:
                print(f"{lineno}: {_decode_line(raw)}")
                emitted += 1
            else:
                capped = True
        if capped:
            print(f"[prune] output capped at {cap} lines (total lines: {total})")
        return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("plain", "node-tap", "auto"), default="plain")
    reduction = parser.add_mutually_exclusive_group()
    reduction.add_argument("--progress-prefix", help="literal prefix for repetitive progress only")
    reduction.add_argument(
        "--summarize-passes", action="store_true",
        help="group consecutive passing Node TAP tests with recoverable failure output",
    )
    storage = parser.add_mutually_exclusive_group()
    storage.add_argument("--capture", type=Path, help="save the original output to a new private file")
    storage.add_argument(
        "--keep-failure-log", action="store_true",
        help="save a private temporary log only when a failing command's output is compacted",
    )

    inspect_group = parser.add_argument_group("log inspection")
    inspect_group.add_argument("--inspect", type=Path, metavar="PATH", help="inspect a saved log file")
    inspect_group.add_argument("--match", metavar="PATTERN", help="search lines in --inspect (case-insensitive)")
    inspect_group.add_argument("--regex", action="store_true", help="treat --match as a regular expression")
    inspect_group.add_argument("--lines", metavar="START:END", help="1-based inclusive line range for --inspect")
    inspect_group.add_argument("--context", type=int, metavar="N", help="context lines around --match (0..50)")
    inspect_group.add_argument("--max-lines", type=int, metavar="N", help="cap --inspect output lines (1..1000)")

    stats_group = parser.add_mutually_exclusive_group()
    stats_group.add_argument("--stats", action="store_true", help="show offline local compression summary")
    stats_group.add_argument("--stats-json", action="store_true", help="show offline local compression stats as JSON")
    stats_group.add_argument("--stats-reset", action="store_true", help="remove the offline local stats file")

    parser.add_argument("command", nargs=argparse.REMAINDER, help="program and arguments after --")
    options = parser.parse_args(argv)

    has_inspect_opts = any((
        options.match is not None,
        options.regex,
        options.lines is not None,
        options.context is not None,
        options.max_lines is not None,
    ))
    stats_mode = options.stats or options.stats_json or options.stats_reset
    run_opts_used = any((
        bool(options.command),
        options.capture is not None,
        options.keep_failure_log,
        options.progress_prefix is not None,
        options.summarize_passes,
        options.format != "plain",
    ))

    if has_inspect_opts and options.inspect is None:
        parser.error("--match, --regex, --lines, --context, and --max-lines require --inspect")
    if options.regex and options.match is None:
        parser.error("--regex requires --match")
    if options.inspect is not None and stats_mode:
        parser.error("--inspect cannot be combined with --stats options")

    if options.inspect is not None:
        if run_opts_used:
            parser.error("--inspect cannot be combined with command execution or compaction options")
        line_range = None
        if options.lines is not None:
            try:
                line_range = parse_line_range(options.lines)
            except ValueError as error:
                parser.error(f"invalid --lines value: {error}")
        pattern_re = None
        if options.regex:
            try:
                pattern_re = re.compile(options.match, re.IGNORECASE)
            except re.error as error:
                parser.error(f"invalid --match regex: {error}")
        try:
            return inspect_log(
                options.inspect,
                match=options.match,
                pattern_re=pattern_re,
                line_range=line_range,
                context=options.context,
                max_lines=options.max_lines,
            )
        except FileNotFoundError as error:
            print(f"prune: {error}", file=sys.stderr)
            return 127
        except OSError as error:
            print(f"prune: {error}", file=sys.stderr)
            return 126

    if stats_mode:
        if run_opts_used:
            parser.error("--stats options cannot be combined with command execution or compaction options")
        try:
            if options.stats_reset:
                reset_stats()
                return 0
            summary = load_stats()
            if options.stats_json:
                print(json.dumps(summary, indent=2, sort_keys=True))
            else:
                sys.stdout.write(format_stats(summary))
            return 0
        except OSError as error:
            print(f"prune: {error}", file=sys.stderr)
            return 126

    if not options.command or options.command[0] != "--" or len(options.command) < 2:
        parser.error("expected -- followed by a program and its arguments")
    recoverable = options.capture is not None or options.keep_failure_log
    if options.format == "auto":
        if not recoverable:
            parser.error("--format auto requires --capture or --keep-failure-log")
        if options.progress_prefix is not None or options.summarize_passes:
            parser.error("--format auto selects the reduction and cannot be combined with explicit reductions")
    if options.summarize_passes and (options.format != "node-tap" or not recoverable):
        parser.error("--summarize-passes requires --format node-tap with --capture or --keep-failure-log")
    if options.progress_prefix is not None and (
        not options.progress_prefix.strip() or any(c in options.progress_prefix for c in "\r\n")
    ):
        parser.error("the progress prefix must be non-empty and on one line")

    try:
        if options.keep_failure_log:
            return run_with_failure_log(options)
        with capture(options.capture) as original:
            return execute(options, original)[0]
    except FileNotFoundError as error:
        print(f"prune: {error}", file=sys.stderr)
        return 127
    except OSError as error:
        print(f"prune: {error}", file=sys.stderr)
        return 126


if __name__ == "__main__":
    raise SystemExit(main())
