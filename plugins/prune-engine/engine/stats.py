"""Opt-in 100%-offline local compression statistics."""

import errno
import json
import os
from pathlib import Path
import re
import stat
import time

from .formats import git_subcommand

BYTES_PER_TOKEN = 4
SAFE_TOOL_NAME = re.compile(r"^[a-z0-9._-]{1,32}$")


def recording_enabled(env=None):
    """Return True only when local stats recording is explicitly opted in."""
    env = os.environ if env is None else env
    return env.get("PRUNE_STATS") == "1" or bool(env.get("PRUNE_STATS_PATH"))


def resolve_stats_path(env=None):
    """Resolve the offline stats JSONL path without falling back to cwd or TMPDIR."""
    env = os.environ if env is None else env
    explicit = env.get("PRUNE_STATS_PATH")
    if explicit:
        return Path(explicit)
    xdg = env.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "prune" / "stats.jsonl"
    home = env.get("HOME")
    if home:
        return Path(home) / ".local" / "share" / "prune" / "stats.jsonl"
    try:
        resolved_home = Path.home()
    except RuntimeError:
        return None
    return resolved_home / ".local" / "share" / "prune" / "stats.jsonl"


def detect_tool(command):
    """Extract a coarse, path-free tool label from a command argv list."""
    if not command:
        return "unknown"
    exe = os.path.basename(str(command[0])).lower()
    if exe.endswith(".exe"):
        exe = exe[:-4]
    if exe == "git":
        sub = git_subcommand(command)
        return f"git {sub}" if sub in ("status", "diff") else "git"
    if exe == "node":
        if len(command) >= 2 and str(command[1]) == "--test":
            return "node --test"
        return "node"
    if exe in ("python", "python3") or exe.startswith("python3."):
        if len(command) >= 3 and str(command[1]) == "-m":
            mod = str(command[2]).lower()
            if mod in ("pytest", "unittest"):
                return mod
        return "python"
    if exe == "pytest":
        return "pytest"
    if exe == "npx" and len(command) >= 2:
        sub = os.path.basename(str(command[1])).lower()
        if sub in ("vitest", "jest", "tsc", "eslint"):
            return sub
        return "npx"
    if exe in ("vitest", "jest", "tsc", "eslint"):
        return exe
    if exe == "ruff" and len(command) >= 2 and str(command[1]) == "check":
        return "ruff check"
    if exe in ("cargo", "go") and len(command) >= 2 and str(command[1]) == "test":
        return f"{exe} test"
    return exe if SAFE_TOOL_NAME.match(exe) else "other"


def record_run(*, command, raw_bytes, out_bytes, shortened, status, env=None):
    """Append one metadata-only JSONL entry when opted in. Never raises or prints."""
    if not recording_enabled(env):
        return
    try:
        path = resolve_stats_path(env)
        if path is None:
            return
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        if nofollow == 0:
            try:
                if stat.S_ISLNK(os.lstat(path).st_mode):
                    return
            except FileNotFoundError:
                pass
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | nofollow | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(path, flags, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                return
            try:
                os.fchmod(fd, 0o600)
            except (AttributeError, OSError):
                pass
            entry = {
                "ts": int(time.time()),
                "tool": detect_tool(command),
                "raw_bytes": max(0, int(raw_bytes)),
                "out_bytes": max(0, int(out_bytes)),
                "shortened": bool(shortened),
                "status": int(status),
            }
            payload = (json.dumps(entry, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
            os.write(fd, payload)
        finally:
            os.close(fd)
    except OSError:
        return


def _summarize_bucket(runs, compacted, raw_bytes, out_bytes):
    saved_bytes = max(0, raw_bytes - out_bytes)
    saved_pct = round((saved_bytes / raw_bytes) * 100.0, 1) if raw_bytes > 0 else 0.0
    return {
        "runs": runs,
        "compacted_runs": compacted,
        "raw_bytes": raw_bytes,
        "out_bytes": out_bytes,
        "saved_bytes": saved_bytes,
        "saved_pct": saved_pct,
        "estimated_tokens_saved": saved_bytes // BYTES_PER_TOKEN,
    }


def load_stats(env=None):
    """Read and aggregate offline local stats from the JSONL log."""
    path = resolve_stats_path(env)
    totals = [0, 0, 0, 0]  # runs, compacted, raw_bytes, out_bytes
    per_tool = {}
    if path is not None:
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        if nofollow == 0:
            try:
                if stat.S_ISLNK(os.lstat(path).st_mode):
                    raise OSError(errno.ELOOP, "refusing to follow symlink", str(path))
            except FileNotFoundError:
                pass
        flags = os.O_RDONLY | nofollow | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(path, flags)
        except FileNotFoundError:
            fd = None
        if fd is not None:
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode):
                    raise OSError(errno.EINVAL, "refusing to read non-regular stats file", str(path))
            except BaseException:
                os.close(fd)
                raise
            with os.fdopen(fd, "rb") as stream:
                for raw_line in stream:
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line.decode("utf-8", errors="replace"))
                    except ValueError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    tool = record.get("tool")
                    raw_b = record.get("raw_bytes")
                    out_b = record.get("out_bytes")
                    shortened = record.get("shortened")
                    if (
                        not isinstance(tool, str)
                        or not isinstance(raw_b, int)
                        or isinstance(raw_b, bool)
                        or not isinstance(out_b, int)
                        or isinstance(out_b, bool)
                        or not isinstance(shortened, bool)
                    ):
                        continue
                    raw_b = max(0, raw_b)
                    out_b = max(0, out_b)
                    comp = 1 if shortened else 0
                    totals[0] += 1
                    totals[1] += comp
                    totals[2] += raw_b
                    totals[3] += out_b
                    bucket = per_tool.get(tool)
                    if bucket is None:
                        per_tool[tool] = [1, comp, raw_b, out_b]
                    else:
                        bucket[0] += 1
                        bucket[1] += comp
                        bucket[2] += raw_b
                        bucket[3] += out_b

    summary = _summarize_bucket(*totals)
    summary["tools"] = {
        tool: _summarize_bucket(*counts)
        for tool, counts in sorted(
            per_tool.items(),
            key=lambda item: (-max(0, item[1][2] - item[1][3]), -item[1][0], item[0]),
        )
    }
    return summary


def format_stats(summary):
    """Format aggregated stats as a crisp human-readable summary."""
    lines = [
        "PRUNE local stats (offline)",
        f"  Runs:           {summary['runs']:,} ({summary['compacted_runs']:,} compacted)",
        f"  Raw output:     {summary['raw_bytes']:,} bytes",
        f"  Compacted out:  {summary['out_bytes']:,} bytes",
        (
            f"  Saved:          {summary['saved_bytes']:,} bytes "
            f"({summary['saved_pct']:.1f}%, ~{summary['estimated_tokens_saved']:,} tokens)"
        ),
    ]
    tools = summary.get("tools") or {}
    if tools:
        lines.append("")
        lines.append("By tool:")
        width = max(len(name) for name in tools)
        for name, item in tools.items():
            lines.append(
                f"  {name:<{width}}  {item['runs']:,} runs ({item['compacted_runs']:,} compacted)  "
                f"{item['raw_bytes']:,} -> {item['out_bytes']:,} bytes  "
                f"saved {item['saved_bytes']:,} ({item['saved_pct']:.1f}%, ~{item['estimated_tokens_saved']:,} tokens)"
            )
    return "\n".join(lines) + "\n"


def reset_stats(env=None):
    """Safely remove the local stats file, refusing symlinks or non-regular files."""
    path = resolve_stats_path(env)
    if path is None:
        return False
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise OSError(errno.EINVAL, "refusing to remove non-regular stats file", str(path))
    os.unlink(path)
    return True
