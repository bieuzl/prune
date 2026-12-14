"""Configure automatic PRUNE compression hooks for Codex, Claude Code, Gemini CLI, OpenCode, or Antigravity."""

import argparse
import json
import os
from pathlib import Path
import shlex
import stat
import sys

HOOK = Path(__file__).resolve().parents[1] / "plugins" / "prune-engine" / "hooks" / "auto_test.py"

AGENTS = ("codex", "claude", "gemini", "opencode", "antigravity")
TARGETS = {
    "codex": Path(".codex") / "hooks.json",
    "claude": Path(".claude") / "settings.json",
    "gemini": Path(".gemini") / "settings.json",
    "opencode": Path(".opencode") / "plugins" / "prune.js",
    "antigravity": Path(".agents") / "hooks.json",
}


def hook_command():
    return shlex.join([sys.executable, "-B", str(HOOK)])


def specification(agent="codex"):
    command = hook_command()
    if agent == "codex":
        return {
            "hooks": {
                "PreToolUse": [{
                    "matcher": "^Bash$",
                    "hooks": [{
                        "type": "command",
                        "command": command,
                        "timeout": 5,
                        "statusMessage": "PRUNE",
                    }],
                }],
            },
        }
    if agent == "claude":
        return {
            "hooks": {
                "PreToolUse": [{
                    "matcher": "Bash",
                    "hooks": [{
                        "type": "command",
                        "command": command,
                    }],
                }],
            },
        }
    if agent == "gemini":
        return {
            "hooks": {
                "BeforeTool": [{
                    "matcher": "run_shell_command",
                    "hooks": [{
                        "name": "prune",
                        "type": "command",
                        "command": command,
                    }],
                }],
            },
        }
    if agent == "antigravity":
        return {
            "prune-auto": {
                "PreToolUse": [{
                    "matcher": "run_command",
                    "hooks": [{
                        "type": "command",
                        "command": command,
                        "timeout": 10,
                    }],
                }],
            },
        }
    raise ValueError(f"No JSON specification for agent: {agent}")


def opencode_plugin():
    python_lit = json.dumps(sys.executable)
    hook_lit = json.dumps(str(HOOK))
    return (
        'import { execFileSync } from "node:child_process";\n'
        "\n"
        f"const PYTHON = {python_lit};\n"
        f"const HOOK = {hook_lit};\n"
        "\n"
        "export const PrunePlugin = async () => ({\n"
        '  "tool.execute.before": async (input, output) => {\n'
        '    if (input?.tool !== "bash" || typeof output?.args?.command !== "string") {\n'
        "      return;\n"
        "    }\n"
        "    try {\n"
        '      const stdout = execFileSync(PYTHON, ["-B", HOOK], {\n'
        "        input: JSON.stringify({\n"
        '          hook_event_name: "PreToolUse",\n'
        '          tool_name: "Bash",\n'
        "          tool_input: { command: output.args.command },\n"
        "        }),\n"
        '        encoding: "utf8",\n'
        "        timeout: 5000,\n"
        "      });\n"
        "      if (!stdout) {\n"
        "        return;\n"
        "      }\n"
        "      const parsed = JSON.parse(stdout);\n"
        "      const updated = parsed?.hookSpecificOutput?.updatedInput?.command;\n"
        '      if (typeof updated === "string") {\n'
        "        output.args.command = updated;\n"
        "      }\n"
        "    } catch {\n"
        "      // Never block shell execution if the hook fails or times out.\n"
        "    }\n"
        "  },\n"
        "});\n"
    )


def render(agent="codex"):
    if agent == "opencode":
        return opencode_plugin()
    return json.dumps(specification(agent), indent=2) + "\n"


def session_override():
    handler = specification("codex")["hooks"]["PreToolUse"][0]["hooks"][0]
    command = json.dumps(handler["command"])
    return (
        'hooks={PreToolUse=[{matcher="^Bash$",hooks=['
        f'{{type="command",command={command},timeout=5,statusMessage="PRUNE"}}'
        ']}]}'
    )


def configure(project, agent="codex"):
    target = project / TARGETS[agent]
    for parent in reversed(target.parents):
        if parent == project or project not in parent.parents:
            continue
        if parent.is_symlink():
            raise FileExistsError(f"{parent} is a symlink. Merge the definition from --print.")
    target.parent.mkdir(parents=True, exist_ok=True)
    contents = render(agent)
    contents_bytes = contents.encode("utf-8")
    try:
        with target.open("xb") as stream:
            stream.write(contents_bytes)
    except FileExistsError:
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        if nofollow == 0:
            try:
                if stat.S_ISLNK(os.lstat(target).st_mode):
                    raise FileExistsError(f"{target} already exists. Merge the definition from --print.")
            except OSError as error:
                raise FileExistsError(f"{target} already exists. Merge the definition from --print.") from error
        flags = os.O_RDONLY | nofollow | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(target, flags)
        except OSError as error:
            raise FileExistsError(f"{target} already exists. Merge the definition from --print.") from error
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size != len(contents_bytes):
                raise FileExistsError(f"{target} already exists. Merge the definition from --print.")
            with os.fdopen(fd, "rb") as stream:
                fd = None
                existing = stream.read(len(contents_bytes) + 1)
        finally:
            if fd is not None:
                os.close(fd)
        if existing != contents_bytes:
            raise FileExistsError(f"{target} already exists. Merge the definition from --print.")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", nargs="?", type=Path, default=Path.cwd())
    parser.add_argument(
        "--agent",
        choices=AGENTS,
        default="codex",
        help="target coding agent configuration (default: codex)",
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--print", action="store_true", dest="show", help="print a definition for manual merging")
    output.add_argument("--session-config", action="store_true", help="print a Codex -c value for this session")
    args = parser.parse_args()
    if args.session_config and args.agent != "codex":
        parser.error("--session-config is only supported with --agent codex")
    if args.session_config:
        print(session_override())
    elif args.show:
        print(render(args.agent), end="")
    else:
        if args.project.is_symlink():
            parser.exit(1, f"Refusing symlink project directory: {args.project}\n")
        try:
            print(configure(args.project.resolve(strict=True), agent=args.agent))
        except OSError as error:
            parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
