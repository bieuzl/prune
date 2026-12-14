"""Unified subcommand CLI for PRUNE Engine (run, inspect, stats, audit, proxy, init, uninstall, version)."""

from __future__ import annotations

import argparse
from importlib import metadata as importlib_metadata
from importlib import util as importlib_util
import json
from pathlib import Path
import sys

_PLUGIN_DIR = Path(__file__).resolve().parent
if str(_PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_DIR))

from engine.audit import audit_paths, format_audit_json, format_audit_report
from engine.proxy import DEFAULT_HOST, DEFAULT_PORT
import prune as prune_engine

AGENT_CHOICES = ("codex", "claude", "gemini", "opencode", "all")


def _read_version() -> str:
    """Read the PRUNE version from .codex-plugin/plugin.json or package metadata."""
    manifest = _PLUGIN_DIR / ".codex-plugin" / "plugin.json"
    if manifest.is_file() and not manifest.is_symlink():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            version = data.get("version")
            if isinstance(version, str) and version.strip():
                return version.strip()
        except (OSError, ValueError):
            pass
    try:
        return importlib_metadata.version("prune-engine")
    except importlib_metadata.PackageNotFoundError:
        return "unknown"


def _locate_installer() -> Path | None:
    """Locate scripts/install.py when running from a PRUNE checkout or extracted release ZIP."""
    here = Path(__file__).resolve()
    parents = here.parents
    if len(parents) < 3:
        return None
    repo_root = parents[2]
    expected_cli = repo_root / "plugins" / "prune-engine" / "cli.py"
    if not expected_cli.is_file() or expected_cli.resolve() != here:
        return None
    scripts_dir = repo_root / "scripts"
    if scripts_dir.is_symlink() or not scripts_dir.is_dir():
        return None
    installer = scripts_dir / "install.py"
    if installer.is_symlink() or not installer.is_file():
        return None
    if not installer.resolve().is_relative_to(repo_root):
        return None
    return installer


def _run_installer(args: argparse.Namespace, *, uninstall: bool) -> int:
    installer = _locate_installer()
    action = "uninstall" if uninstall else "init"
    if installer is None:
        print(
            f"prune: '{action}' requires a PRUNE repository checkout or extracted release ZIP "
            "containing scripts/install.py (not bundled in standalone wheel installs). "
            "Clone the repository or extract the release ZIP and run ./scripts/install.sh.",
            file=sys.stderr,
        )
        return 1

    spec = importlib_util.spec_from_file_location("_prune_installer", installer)
    if spec is None or spec.loader is None:
        print(f"prune: failed to load installer from {installer}", file=sys.stderr)
        return 1
    module = importlib_util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)

    project = Path.cwd() if args.project is None else args.project
    argv = ["--agent", args.agent]
    if args.skill_only:
        argv.append("--skill-only")
    elif args.hook_only:
        argv.append("--hook-only")
    if args.dry_run:
        argv.append("--dry-run")
    if uninstall:
        argv.append("--uninstall")
    argv.extend(["--", str(project)])
    return int(module.main(argv))


def _cmd_run(args: argparse.Namespace, run_parser: argparse.ArgumentParser) -> int:
    command = list(args.command)
    if not command:
        run_parser.error("expected -- followed by a program and its arguments")
    if command[0] == "--":
        if len(command) < 2:
            run_parser.error("expected -- followed by a program and its arguments")
        forwarded_cmd = command
    else:
        forwarded_cmd = ["--", *command]

    fmt = args.format
    if fmt is None:
        if args.progress_prefix is not None:
            fmt = "plain"
        elif args.summarize_passes:
            fmt = "node-tap"
        else:
            fmt = "auto"

    keep_failure_log = args.keep_failure_log
    if (
        args.capture is None
        and not keep_failure_log
        and (fmt == "auto" or args.summarize_passes)
    ):
        keep_failure_log = True

    prune_argv = ["--format", fmt]
    if args.progress_prefix is not None:
        prune_argv.append(f"--progress-prefix={args.progress_prefix}")
    if args.summarize_passes:
        prune_argv.append("--summarize-passes")
    if args.capture is not None:
        prune_argv.append(f"--capture={args.capture}")
    elif keep_failure_log:
        prune_argv.append("--keep-failure-log")
    prune_argv.extend(forwarded_cmd)
    return prune_engine.main(prune_argv)


def _cmd_inspect(args: argparse.Namespace) -> int:
    prune_argv = [f"--inspect={args.path}"]
    if args.match is not None:
        prune_argv.append(f"--match={args.match}")
    if args.regex:
        prune_argv.append("--regex")
    if args.lines is not None:
        prune_argv.append(f"--lines={args.lines}")
    if args.context is not None:
        prune_argv.append(f"--context={args.context}")
    if args.max_lines is not None:
        prune_argv.append(f"--max-lines={args.max_lines}")
    return prune_engine.main(prune_argv)


def _cmd_stats(args: argparse.Namespace) -> int:
    if args.reset:
        return prune_engine.main(["--stats-reset"])
    if args.json:
        return prune_engine.main(["--stats-json"])
    return prune_engine.main(["--stats"])


def _cmd_audit(args: argparse.Namespace) -> int:
    try:
        report = audit_paths(args.paths)
        if args.json:
            sys.stdout.write(format_audit_json(report))
        else:
            sys.stdout.write(format_audit_report(report))
        return 0
    except FileNotFoundError as error:
        print(f"prune: {error}", file=sys.stderr)
        return 127
    except (OSError, ValueError) as error:
        print(f"prune: {error}", file=sys.stderr)
        return 126


def _cmd_proxy(args: argparse.Namespace) -> int:
    prune_argv = [
        "--proxy",
        f"--proxy-upstream={args.upstream}",
        f"--proxy-host={args.host}",
        f"--proxy-port={args.port}",
    ]
    if args.save_captures:
        prune_argv.append("--proxy-save-captures")
    if args.allow_non_loopback:
        prune_argv.append("--proxy-allow-non-loopback")
    return prune_engine.main(prune_argv)


def _cmd_version(_args: argparse.Namespace) -> int:
    print(f"prune-engine {_read_version()}")
    return 0


def build_parser() -> tuple[argparse.ArgumentParser, argparse.ArgumentParser]:
    parser = argparse.ArgumentParser(
        prog="prune",
        description="Deterministic CLI output compactor, log inspector, context auditor, and cache-safe LLM proxy.",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    run_parser = subparsers.add_parser(
        "run",
        help="run a command with compacted output (defaults to --format auto --keep-failure-log)",
    )
    run_parser.add_argument(
        "--format",
        choices=("auto", "node-tap", "plain"),
        default=None,
        help="output reduction mode (default: auto)",
    )
    reduction = run_parser.add_mutually_exclusive_group()
    reduction.add_argument("--progress-prefix", help="literal prefix for repetitive progress only")
    reduction.add_argument(
        "--summarize-passes",
        action="store_true",
        help="group consecutive passing Node TAP tests with recoverable failure output",
    )
    storage = run_parser.add_mutually_exclusive_group()
    storage.add_argument("--capture", type=Path, help="save the original output to a new private file")
    storage.add_argument(
        "--keep-failure-log",
        action="store_true",
        help="save a private temporary log only when a failing command's output is compacted",
    )
    run_parser.add_argument("command", nargs=argparse.REMAINDER, help="program and arguments after --")

    inspect_parser = subparsers.add_parser("inspect", help="surgically stream and query a saved log file")
    inspect_parser.add_argument("path", type=Path, metavar="PATH", help="saved log file to inspect")
    inspect_parser.add_argument("--match", metavar="PATTERN", help="search lines (case-insensitive)")
    inspect_parser.add_argument("--regex", action="store_true", help="treat --match as a regular expression")
    inspect_parser.add_argument("--lines", metavar="START:END", help="1-based inclusive line range")
    inspect_parser.add_argument("--context", type=int, metavar="N", help="context lines around --match (0..50)")
    inspect_parser.add_argument("--max-lines", type=int, metavar="N", help="cap output lines (1..1000)")

    stats_parser = subparsers.add_parser("stats", help="show or reset local offline compression stats")
    stats_mode = stats_parser.add_mutually_exclusive_group()
    stats_mode.add_argument("--json", action="store_true", help="output stats as JSON")
    stats_mode.add_argument("--reset", action="store_true", help="remove the local offline stats file")

    audit_parser = subparsers.add_parser("audit", help="audit Markdown context files (AGENTS.md, CLAUDE.md, SKILL.md)")
    audit_parser.add_argument("paths", nargs="+", type=Path, metavar="PATH", help="one or more files to audit")
    audit_parser.add_argument("--json", action="store_true", help="output audit report as JSON")

    proxy_parser = subparsers.add_parser("proxy", help="run the cache-safe local HTTP/SSE LLM proxy")
    proxy_parser.add_argument(
        "--upstream",
        required=True,
        metavar="URL",
        help="upstream API base URL (e.g., https://api.anthropic.com or https://api.openai.com)",
    )
    proxy_parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        metavar="HOST",
        help=f"bind host (default: {DEFAULT_HOST})",
    )
    proxy_parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        metavar="PORT",
        help=f"bind port, 0..65535 (default: {DEFAULT_PORT})",
    )
    proxy_parser.add_argument(
        "--save-captures",
        action="store_true",
        help="save private 0600 captures for compacted proxy tool outputs",
    )
    proxy_parser.add_argument(
        "--allow-non-loopback",
        action="store_true",
        help="explicitly allow binding to a non-loopback address",
    )

    for cmd_name, cmd_help in (
        ("init", "install PRUNE skill and automatic hooks into a project"),
        ("uninstall", "safely remove unmodified PRUNE-managed files from a project"),
    ):
        inst_parser = subparsers.add_parser(cmd_name, help=cmd_help)
        inst_parser.add_argument(
            "project",
            nargs="?",
            type=Path,
            default=None,
            metavar="PROJECT",
            help="target project directory (default: current working directory)",
        )
        inst_parser.add_argument(
            "--agent",
            choices=AGENT_CHOICES,
            default="codex",
            help="target coding agent or 'all' (default: codex)",
        )
        scope = inst_parser.add_mutually_exclusive_group()
        scope.add_argument("--skill-only", action="store_true", help="only manage SKILL.md files")
        scope.add_argument("--hook-only", action="store_true", help="only manage hook/plugin files")
        inst_parser.add_argument(
            "--dry-run",
            action="store_true",
            help="show planned actions without touching the filesystem",
        )

    subparsers.add_parser("version", help="print the PRUNE Engine version")
    return parser, run_parser


def main(argv: list[str] | None = None) -> int:
    parser, run_parser = build_parser()
    args = parser.parse_args(argv)
    if args.subcommand == "run":
        return _cmd_run(args, run_parser)
    if args.subcommand == "inspect":
        return _cmd_inspect(args)
    if args.subcommand == "stats":
        return _cmd_stats(args)
    if args.subcommand == "audit":
        return _cmd_audit(args)
    if args.subcommand == "proxy":
        return _cmd_proxy(args)
    if args.subcommand == "init":
        return _run_installer(args, uninstall=False)
    if args.subcommand == "uninstall":
        return _run_installer(args, uninstall=True)
    if args.subcommand == "version":
        return _cmd_version(args)
    parser.error(f"unknown subcommand: {args.subcommand}")


if __name__ == "__main__":
    raise SystemExit(main())
