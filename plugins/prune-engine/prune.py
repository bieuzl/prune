"""Execute a command and compact its combined output."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from engine.reduce import compact_auto, compact_progress, compact_tap

MAX_REDUCTION_BYTES = 16 * 1024 * 1024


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
        shortened = False
    else:
        data = original.read()
        output = data
        if options.format == "auto":
            output = compact_auto(data)
        elif options.format == "node-tap":
            output = compact_tap(data, summarize_passes=options.summarize_passes)
        if options.progress_prefix:
            output = compact_progress(output, os.fsencode(options.progress_prefix))
        sys.stdout.buffer.write(output)
        shortened = output != data
    status = 128 - child.returncode if child.returncode < 0 else child.returncode
    return status, shortened


def run_with_failure_log(options):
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
    parser.add_argument("command", nargs=argparse.REMAINDER, help="program and arguments after --")
    options = parser.parse_args(argv)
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
