"""Multi-agent hook (PreToolUse / BeforeTool) for a curated whitelist of standalone and safe compound test, git, and linter commands."""

import json
from pathlib import Path
import re
import shlex
import sys

ENGINE = Path(__file__).resolve().parents[1] / "prune.py"

# Bare words only. Shell operators, quotes, globs, expansions, comments,
# control characters, and unknown syntax stay with the original command.
WORDS = re.compile(r"[A-Za-z0-9._/=^~:,-]+(?:[ \t]+[A-Za-z0-9._/=^~:,-]+)*")
COMPOUND_CHARS = re.compile(r"[A-Za-z0-9._/=^~:,\t &;-]+")

POSITIVE_INT = re.compile(r"[1-9][0-9]*")
DASH_COUNT = re.compile(r"-[1-9][0-9]*")
WC_FLAGS = frozenset({"-l", "-c", "-w"})
LS_FLAGS = frozenset({"-la", "-al", "-l", "-a", "-1"})

SCRIPT = re.compile(r"(?:\./)?(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:cjs|mjs|js)")
TEST_NAME = re.compile(r"(?:test(?:s|[-_.][A-Za-z0-9_.-]+)?|[A-Za-z0-9_.-]+\.(?:test|spec))\.(?:cjs|mjs|js)")

PATH_SEG = re.compile(r"(?:\.[A-Za-z0-9_-]|[A-Za-z0-9_])[A-Za-z0-9_.-]*")
SAFE_WORD = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")

PYTEST_FLAGS = frozenset({
    "-v", "-vv", "-q", "-x",
    "--no-header", "--color=no", "--disable-warnings",
    "--tb=short", "--tb=line", "--tb=no", "--tb=auto", "--tb=native",
})
PYTEST_MAXFAIL = re.compile(r"--maxfail=[1-9][0-9]*")

JS_TEST_FLAGS = frozenset({
    "--run", "--no-color", "--verbose", "--silent", "--bail",
    "--reporter=verbose", "--reporter=default",
})

CARGO_FLAGS = frozenset({
    "--lib", "--bins", "--tests", "--workspace", "--all-targets",
    "--no-fail-fast", "--color=never",
})
CARGO_PKG = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*")
CARGO_FILTER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]*")

GO_FLAGS = frozenset({"-v", "-race", "-count=1", "-short", "-failfast"})
GO_RUN_PATTERN = re.compile(r"\^?[A-Za-z0-9_][A-Za-z0-9_./^-]*")

GIT_STATUS_FLAGS = frozenset({
    "-s", "--short", "-b", "--branch",
    "--porcelain", "--porcelain=v1", "--porcelain=v2",
    "-u", "-uall", "-unormal", "-uno",
    "--untracked-files", "--untracked-files=all", "--untracked-files=normal", "--untracked-files=no",
    "--ignored", "--no-ahead-behind",
})

GIT_DIFF_FLAGS = frozenset({
    "--staged", "--cached", "--stat", "--numstat", "--shortstat",
    "--name-only", "--name-status", "--check", "--no-color",
})
GIT_DIFF_UNIFIED = re.compile(r"(?:-U|--unified=)[0-9]+")
GIT_REF_SEG = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._^~-]*")

ESLINT_FLAGS = frozenset({"--quiet", "--no-color"})
ESLINT_MAX_WARNINGS = re.compile(r"(?:0|[1-9][0-9]*)")
ESLINT_FORMATS = frozenset({"stylish", "compact"})

RUFF_CHECK_FLAGS = frozenset({"--no-fix", "--no-cache"})
RUFF_OUTPUT_FORMATS = frozenset({"full", "concise"})
RUFF_SELECT_RULES = re.compile(r"[A-Za-z0-9]+(?:,[A-Za-z0-9]+)*")


def _is_safe_rel_path(token, *, allow_dot=False, allow_trailing_slash=True, allow_dotfiles=True):
    if not token or token[0] in "-/~":
        return False
    if token == ".":
        return allow_dot
    body = token[2:] if token.startswith("./") else token
    if allow_trailing_slash and body.endswith("/") and len(body) > 1:
        body = body[:-1]
    if not body or body.startswith("/") or body.endswith("/"):
        return False
    parts = body.split("/")
    for part in parts:
        if part in ("", ".", "..") or not PATH_SEG.fullmatch(part):
            return False
        if not allow_dotfiles and part.startswith("."):
            return False
    return True


def _is_safe_pytest_target(token):
    if "::" not in token:
        return _is_safe_rel_path(token, allow_dot=True)
    parts = token.split("::")
    if not _is_safe_rel_path(parts[0], allow_dot=False, allow_trailing_slash=False):
        return False
    return all(SAFE_WORD.fullmatch(part) and ".." not in part for part in parts[1:])


def _is_safe_go_pkg(token):
    if token in (".", "./..."):
        return True
    if token.endswith("/..."):
        prefix = token[:-4]
        return _is_safe_rel_path(prefix, allow_dot=False, allow_trailing_slash=False)
    return _is_safe_rel_path(token, allow_dot=False, allow_trailing_slash=False)


def _is_safe_git_ref_atom(atom):
    if not atom or atom[0] in "-/.~^" or ".." in atom or atom.endswith("/"):
        return False
    return all(GIT_REF_SEG.fullmatch(seg) for seg in atom.split("/"))


def _is_safe_git_ref(token):
    for sep in ("...", ".."):
        if sep in token:
            parts = token.split(sep)
            return len(parts) == 2 and all(_is_safe_git_ref_atom(part) for part in parts)
    return _is_safe_git_ref_atom(token)


def _match_node(argv):
    if argv[1:2] == ["--test"]:
        seen_reporter = False
        for arg in argv[2:]:
            if arg in ("--test-reporter=tap", "--test-reporter=spec"):
                if seen_reporter:
                    return False
                seen_reporter = True
            elif not SCRIPT.fullmatch(arg):
                return False
        return True
    return len(argv) == 2 and bool(SCRIPT.fullmatch(argv[1])) and bool(TEST_NAME.fullmatch(Path(argv[1]).name))


def _match_pytest(args):
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in PYTEST_FLAGS or PYTEST_MAXFAIL.fullmatch(arg):
            index += 1
        elif arg == "-k":
            if index + 1 >= len(args):
                return False
            word = args[index + 1]
            if not SAFE_WORD.fullmatch(word) or ".." in word:
                return False
            index += 2
        elif arg.startswith("-"):
            return False
        elif _is_safe_pytest_target(arg):
            index += 1
        else:
            return False
    return True


def _match_js_runner(runner, args):
    has_run = runner == "jest"
    if runner == "vitest" and args[:1] == ["run"]:
        has_run = True
        args = args[1:]
    for arg in args:
        if arg in JS_TEST_FLAGS:
            if arg == "--run":
                has_run = True
        elif arg.startswith("-"):
            return False
        elif not _is_safe_rel_path(arg, allow_dot=True):
            return False
    return has_run


def _match_cargo_test(args):
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in CARGO_FLAGS:
            index += 1
        elif arg in ("-p", "--package"):
            if index + 1 >= len(args) or not CARGO_PKG.fullmatch(args[index + 1]):
                return False
            index += 2
        elif arg.startswith("--package="):
            if not CARGO_PKG.fullmatch(arg[len("--package="):]):
                return False
            index += 1
        elif arg.startswith("-"):
            return False
        elif CARGO_FILTER.fullmatch(arg) and ".." not in arg:
            index += 1
        else:
            return False
    return True


def _match_go_test(args):
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in GO_FLAGS:
            index += 1
        elif arg == "-run":
            if index + 1 >= len(args):
                return False
            pattern = args[index + 1]
            if not GO_RUN_PATTERN.fullmatch(pattern) or ".." in pattern:
                return False
            index += 2
        elif arg.startswith("-run="):
            pattern = arg[len("-run="):]
            if not GO_RUN_PATTERN.fullmatch(pattern) or ".." in pattern:
                return False
            index += 1
        elif arg.startswith("-"):
            return False
        elif _is_safe_go_pkg(arg):
            index += 1
        else:
            return False
    return True


def _match_git_status(args):
    after_sep = False
    for arg in args:
        if not after_sep and arg == "--":
            after_sep = True
            continue
        if after_sep:
            if not _is_safe_rel_path(arg, allow_dot=True):
                return False
        elif arg in GIT_STATUS_FLAGS:
            continue
        elif arg.startswith("-"):
            return False
        elif not _is_safe_rel_path(arg, allow_dot=True):
            return False
    return True


def _match_git_diff(args):
    after_sep = False
    for arg in args:
        if not after_sep and arg == "--":
            after_sep = True
            continue
        if after_sep:
            if not _is_safe_rel_path(arg, allow_dot=True):
                return False
        elif arg in GIT_DIFF_FLAGS or GIT_DIFF_UNIFIED.fullmatch(arg):
            continue
        elif arg.startswith("-"):
            return False
        elif not (_is_safe_rel_path(arg, allow_dot=True) or _is_safe_git_ref(arg)):
            return False
    return True


def _match_tsc(args):
    has_no_emit = False
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--noEmit":
            has_no_emit = True
            index += 1
        elif arg in ("--skipLibCheck", "--pretty=false", "--incremental=false"):
            index += 1
        elif arg in ("-p", "--project"):
            if index + 1 >= len(args) or not _is_safe_rel_path(args[index + 1], allow_dot=True):
                return False
            index += 2
        elif arg.startswith("--project="):
            if not _is_safe_rel_path(arg[len("--project="):], allow_dot=True):
                return False
            index += 1
        elif arg in ("--pretty", "--incremental"):
            if index + 1 >= len(args) or args[index + 1] != "false":
                return False
            index += 2
        else:
            return False
    return has_no_emit


def _match_eslint(args):
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in ESLINT_FLAGS:
            index += 1
        elif arg == "--max-warnings":
            if index + 1 >= len(args) or not ESLINT_MAX_WARNINGS.fullmatch(args[index + 1]):
                return False
            index += 2
        elif arg.startswith("--max-warnings="):
            if not ESLINT_MAX_WARNINGS.fullmatch(arg[len("--max-warnings="):]):
                return False
            index += 1
        elif arg == "--format":
            if index + 1 >= len(args) or args[index + 1] not in ESLINT_FORMATS:
                return False
            index += 2
        elif arg.startswith("--format="):
            if arg[len("--format="):] not in ESLINT_FORMATS:
                return False
            index += 1
        elif arg.startswith("-"):
            return False
        elif _is_safe_rel_path(arg, allow_dot=True):
            index += 1
        else:
            return False
    return True


def _match_ruff_check(args):
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in RUFF_CHECK_FLAGS:
            index += 1
        elif arg == "--output-format":
            if index + 1 >= len(args) or args[index + 1] not in RUFF_OUTPUT_FORMATS:
                return False
            index += 2
        elif arg.startswith("--output-format="):
            if arg[len("--output-format="):] not in RUFF_OUTPUT_FORMATS:
                return False
            index += 1
        elif arg == "--select":
            if index + 1 >= len(args) or not RUFF_SELECT_RULES.fullmatch(args[index + 1]):
                return False
            index += 2
        elif arg.startswith("--select="):
            if not RUFF_SELECT_RULES.fullmatch(arg[len("--select="):]):
                return False
            index += 1
        elif arg.startswith("-"):
            return False
        elif _is_safe_rel_path(arg, allow_dot=True):
            index += 1
        else:
            return False
    return True


def test_arguments(command):
    command = command.strip(" \t")
    if not WORDS.fullmatch(command):
        return None
    argv = command.split()
    head = argv[0]
    if head == "node":
        return argv if _match_node(argv) else None
    if head == "pytest":
        return argv if _match_pytest(argv[1:]) else None
    if head in ("python", "python3") and argv[1:3] == ["-m", "pytest"]:
        return argv if _match_pytest(argv[3:]) else None
    if head in ("vitest", "jest"):
        return argv if _match_js_runner(head, argv[1:]) else None
    if head == "npx" and len(argv) >= 2:
        if argv[1] in ("vitest", "jest"):
            return argv if _match_js_runner(argv[1], argv[2:]) else None
        if argv[1] == "tsc":
            return argv if _match_tsc(argv[2:]) else None
        if argv[1] == "eslint":
            return argv if _match_eslint(argv[2:]) else None
        return None
    if head == "tsc":
        return argv if _match_tsc(argv[1:]) else None
    if head == "eslint":
        return argv if _match_eslint(argv[1:]) else None
    if head == "ruff" and argv[1:2] == ["check"]:
        return argv if _match_ruff_check(argv[2:]) else None
    if head == "cargo" and argv[1:2] == ["test"]:
        return argv if _match_cargo_test(argv[2:]) else None
    if head == "go" and argv[1:2] == ["test"]:
        return argv if _match_go_test(argv[2:]) else None
    if head == "git" and argv[1:2] == ["status"]:
        return argv if _match_git_status(argv[2:]) else None
    if head == "git" and argv[1:2] == ["diff"]:
        return argv if _match_git_diff(argv[2:]) else None
    return None


def _match_head_tail(args):
    index = 0
    if args and args[0] == "-n":
        if len(args) < 2 or not POSITIVE_INT.fullmatch(args[1]):
            return False
        index = 2
    elif args and DASH_COUNT.fullmatch(args[0]):
        index = 1
    files = args[index:]
    return bool(files) and all(
        _is_safe_rel_path(arg, allow_dot=False, allow_trailing_slash=False, allow_dotfiles=False)
        for arg in files
    )


def _match_companion(command):
    command = command.strip(" \t")
    if not WORDS.fullmatch(command):
        return None
    argv = command.split()
    head = argv[0]
    args = argv[1:]
    if head == "pwd":
        return argv if not args else None
    if head == "cat":
        ok = bool(args) and all(
            _is_safe_rel_path(arg, allow_dot=False, allow_trailing_slash=False, allow_dotfiles=False)
            for arg in args
        )
        return argv if ok else None
    if head in ("head", "tail"):
        return argv if _match_head_tail(args) else None
    if head == "wc":
        index = 0
        while index < len(args) and args[index] in WC_FLAGS:
            index += 1
        files = args[index:]
        ok = bool(files) and all(
            _is_safe_rel_path(arg, allow_dot=False, allow_trailing_slash=False, allow_dotfiles=False)
            for arg in files
        )
        return argv if ok else None
    if head == "ls":
        index = 0
        while index < len(args) and args[index] in LS_FLAGS:
            index += 1
        paths = args[index:]
        ok = all(
            _is_safe_rel_path(arg, allow_dot=True, allow_trailing_slash=True, allow_dotfiles=False)
            for arg in paths
        )
        return argv if ok else None
    return None


def _wrap_argv(argv):
    return shlex.join([sys.executable, "-B", str(ENGINE), "--format", "auto", "--keep-failure-log", "--", *argv])


def _split_compound(command):
    if not command or not COMPOUND_CHARS.fullmatch(command):
        return None
    text = command.strip(" \t")
    if not text:
        return None
    segments = []
    separators = []
    buf = []
    index = 0
    length = len(text)
    while index < length:
        ch = text[index]
        if ch == ";":
            seg = "".join(buf).strip(" \t")
            if not seg:
                return None
            segments.append(seg)
            separators.append(";")
            buf = []
            index += 1
        elif ch == "&":
            if index + 1 >= length or text[index + 1] != "&":
                return None
            if index + 2 < length and text[index + 2] == "&":
                return None
            seg = "".join(buf).strip(" \t")
            if not seg:
                return None
            segments.append(seg)
            separators.append("&&")
            buf = []
            index += 2
        else:
            buf.append(ch)
            index += 1
    seg = "".join(buf).strip(" \t")
    if not seg:
        return None
    segments.append(seg)
    return segments, separators


def rewrite_command(command):
    if "&" not in command and ";" not in command:
        argv = test_arguments(command)
        return _wrap_argv(argv) if argv else None
    parsed = _split_compound(command)
    if parsed is None:
        return None
    segments, separators = parsed
    rebuilt = []
    wrapped_count = 0
    for seg in segments:
        argv = test_arguments(seg)
        if argv is not None:
            rebuilt.append(_wrap_argv(argv))
            wrapped_count += 1
            continue
        companion = _match_companion(seg)
        if companion is not None:
            rebuilt.append(shlex.join(companion))
            continue
        return None
    if wrapped_count == 0:
        return None
    parts = [rebuilt[0]]
    for sep, item in zip(separators, rebuilt[1:]):
        parts.append("; " if sep == ";" else " && ")
        parts.append(item)
    return "".join(parts)


def replacement(event):
    if not isinstance(event, dict):
        return None
    if not ENGINE.is_file():
        return None
    # Antigravity (agy) camelCase PreToolUse contract: toolCall.name == "run_command"
    if event.get("hookEventName") == "PreToolUse":
        tool_call = event.get("toolCall")
        if not isinstance(tool_call, dict) or tool_call.get("name") != "run_command":
            return None
        args = tool_call.get("args")
        if not isinstance(args, dict) or not isinstance(args.get("CommandLine"), str):
            return None
        if args.get("IsDaemon") is True:
            return None
        wrapped = rewrite_command(args["CommandLine"])
        if not wrapped:
            return None
        return {
            "decision": "allow",
            "overwrite": {
                "CommandLine": wrapped,
            },
        }
    event_name = event.get("hook_event_name")
    tool_name = event.get("tool_name")
    is_pre_tool_use = event_name == "PreToolUse" and tool_name == "Bash"
    is_gemini_before = event_name == "BeforeTool" and tool_name == "run_shell_command"
    if not (is_pre_tool_use or is_gemini_before):
        return None
    arguments = event.get("tool_input")
    if not isinstance(arguments, dict) or not isinstance(arguments.get("command"), str):
        return None
    if arguments.get("tty") is True or arguments.get("run_in_background") is True:
        return None
    if is_pre_tool_use and arguments.get("sandbox_permissions") not in (None, "use_default"):
        return None
    wrapped = rewrite_command(arguments["command"])
    if not wrapped:
        return None
    if is_gemini_before:
        return {
            "decision": "allow",
            "hookSpecificOutput": {
                "tool_input": {**arguments, "command": wrapped},
            },
        }
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "updatedInput": {**arguments, "command": wrapped},
        },
    }


def main():
    try:
        event = json.load(sys.stdin)
    except (ValueError, UnicodeError):
        return
    response = replacement(event)
    if response is not None:
        print(json.dumps(response))


if __name__ == "__main__":
    main()
