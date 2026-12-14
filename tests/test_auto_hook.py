"""Verify automatic compression and unchanged behavior outside supported commands."""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "plugins" / "prune-engine" / "hooks" / "auto_test.py"
CONFIG = ROOT / "scripts" / "configure_auto.py"
sys.path.insert(0, str(HOOK.parent))
from auto_test import replacement


def event(command, **extra):
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command, **extra},
    }


def gemini_event(command, **extra):
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "run_shell_command",
        "tool_input": {"command": command, **extra},
    }


class AutoHook(unittest.TestCase):
    def test_wrap_eligible_commands_and_preserve_tool_options(self):
        eligible = (
            # Node tests
            "node test.cjs",
            "node ./tests/price.test.cjs",
            "node --test",
            "node --test --test-reporter=tap price.test.cjs test/fees.mjs",
            "node --test --test-reporter=spec test/price.js",
            "node --test test/price.js",
            # Pytest
            "pytest",
            "pytest -vv -x --maxfail=3 --tb=short --no-header --color=no --disable-warnings tests/test_a.py",
            "pytest -q -k billing tests/test_a.py::TestCart::test_total",
            "python -m pytest -v tests/",
            "python3 -m pytest --tb=line .",
            # Vitest / Jest
            "vitest run",
            "vitest run --no-color --reporter=verbose src/cart.test.ts",
            "npx vitest run --bail --reporter=default tests/unit.test.ts",
            "jest",
            "jest --verbose --no-color --bail src/price.test.js",
            "npx jest --silent tests/fees.test.ts",
            # Cargo test
            "cargo test",
            "cargo test --workspace --all-targets --no-fail-fast --color=never",
            "cargo test --lib -p core-lib math::case_1",
            "cargo test --bins --tests --package core-lib",
            "cargo test --package=core-lib test_add",
            # Go test
            "go test ./...",
            "go test -v -race -count=1 -short -failfast ./pkg/...",
            "go test -v -run TestInvoice .",
            "go test -run ^TestCart/Tax ./pkg/cart",
            # Git status
            "git status",
            "git status -s -b --no-ahead-behind",
            "git status --short --branch --untracked-files=all --ignored",
            "git status --porcelain=v1 -u -- src tests",
            "git status --porcelain=v2 --untracked-files=no .",
            # Git diff
            "git diff",
            "git diff --staged --stat --no-color",
            "git diff --cached --numstat --shortstat",
            "git diff --name-only --name-status --check -U3 --unified=5",
            "git diff HEAD~1..HEAD",
            "git diff main...HEAD -- src/app.py .gitignore",
            "git diff HEAD^ -- .",
            # TypeScript (read-only --noEmit)
            "tsc --noEmit",
            "npx tsc --noEmit",
            "tsc --noEmit -p tsconfig.json",
            "tsc --noEmit --project packages/web/tsconfig.json --pretty false --incremental false --skipLibCheck",
            "npx tsc --noEmit --project=tsconfig.app.json --pretty=false --incremental=false --skipLibCheck",
            # ESLint (read-only)
            "eslint",
            "eslint src",
            "eslint --quiet --no-color --max-warnings=0 --format stylish src/app.ts",
            "npx eslint --format=compact --max-warnings 5 .",
            # Ruff check (read-only)
            "ruff check",
            "ruff check .",
            "ruff check --no-fix --no-cache --output-format concise --select E,F,W src tests",
            "ruff check --output-format=full --select=E4,E7,E9,F .",
        )
        for command in eligible:
            with self.subTest(command=command):
                original = event(command, workdir="/project", timeout_ms=2500)
                response = replacement(original)["hookSpecificOutput"]
                self.assertEqual(response["permissionDecision"], "allow")
                updated = response["updatedInput"]
                self.assertEqual(updated["workdir"], "/project")
                self.assertEqual(updated["timeout_ms"], 2500)
                self.assertEqual(original["tool_input"]["command"], command)
                argv = shlex.split(updated["command"])
                self.assertEqual(argv[3:7], ["--format", "auto", "--keep-failure-log", "--"])
                self.assertEqual(argv[7:], command.split())
                self.assertIsNone(replacement(event(updated["command"])))

    def test_skip_commands_with_shell_semantics_or_unrecognized_arguments(self):
        rejected = (
            # Shell metacharacters, operators, quotes, expansions, env vars
            "node --test | head",
            "node --test || git status",
            "node test.cjs > out",
            "node test.cjs < in",
            "node --test && echo ok",
            "node --test; rm -rf tmp",
            "node --test && mv a b",
            "node --test; cp a b",
            "find . -exec rm {} + && git status",
            "sed -i s/a/b/ f && git status",
            "node --test &",
            "node --test & git status",
            "node --test &&& git status",
            "node --test;; git status",
            "node --test;",
            "; git status",
            "node --test && ",
            "&& git status",
            "node --test ; && git status",
            "node --test\ngit status",
            "node --test\necho ok",
            "node --test\recho ok",
            "cat TAREFA.md && pwd",
            "ls -la; pwd",
            "cat TAREFA.md",
            "cat ../secret && git status",
            "cat /etc/passwd; git status",
            "cat ~/secret && git status",
            "cat a=b && git status",
            "FOO=1 cat a.txt && git status",
            "cat && git status",
            "head -n 10 && git status",
            "head -n 0 a.txt && git status",
            "head -0 a.txt && git status",
            "head -n 10 /etc/passwd; git status",
            "tail -f app.log && git status",
            "tail -n +1 app.log && git status",
            "wc -l && git status",
            "wc -L a.txt && git status",
            "ls -R && git status",
            "ls .. && git status",
            "ls /tmp && git status",
            "pwd -P && git status",
            "cat *.js && git status",
            "cat a?.js && git status",
            "cat 'a.txt' && git status",
            'cat "a.txt" && git status',
            "cat $(pwd) && git status",
            "cat `pwd` && git status",
            "cat a.txt # comment; git status",
            "node 'some test.cjs'",
            'node "some test.cjs"',
            "FOO=1 node test.js",
            "RUST_BACKTRACE=1 cargo test",
            "node --test test/*.js",
            "pytest tests/test_?.py",
            "node --test $FILE",
            "node test.cjs # comment",
            "pytest `echo tests`",
            "pytest $(echo tests)",
            "pytest {a,b}",
            r"pytest tests\test_a.py",
            # Path traversal and absolute paths
            "node --test ../test.js",
            "node --test /tmp/test.js",
            "pytest ../tests/test_a.py",
            "pytest /tmp/test_a.py",
            "pytest tests/../test_a.py::test_fn",
            "pytest ~/test_a.py",
            "jest ../src/a.test.js",
            "go test ../...",
            "go test /tmp/...",
            "go test ./pkg/../other",
            "git status ../other",
            "git status -- /etc/passwd",
            "git diff ../secret.txt",
            "git diff a/../b",
            "git diff /etc/passwd",
            "git diff -- ../secret.txt",
            "git diff -- HEAD~1..HEAD",
            # Unsupported commands and unsafe/interactive flags
            "node --test --test-reporter=dot",
            "node --test --test-reporter=tap --test-reporter=spec",
            "node -e 0",
            "node app.js",
            "npm test",
            "git push",
            "ls -la",
            "pytest -k",
            "pytest -k -v",
            "pytest --maxfail=0",
            "pytest --tb=long",
            "pytest -o addopts=-s",
            "vitest",
            "vitest src/cart.test.ts",
            "npx vitest",
            "vitest run --watch",
            "vitest run -w",
            "vitest run -u",
            "vitest run --updateSnapshot",
            "jest --watch",
            "jest -w",
            "jest -u",
            "jest --updateSnapshot",
            "npx jest --watchAll",
            "cargo test -p",
            "cargo test --package",
            "cargo test --package=..",
            "cargo test --manifest-path=/tmp/Cargo.toml",
            "go test -run",
            "go test -run -v",
            "go test -count=2 ./...",
            "git -C /tmp status",
            "git -c core.pager=cat diff",
            "git diff --output=dump.patch",
            "git diff --output dump.patch",
            "git diff --ext-diff",
            "git diff --exec-path=/tmp",
            "git diff --no-index a b",
            # TypeScript / ESLint / Ruff unsafe or write-capable flags
            "tsc",
            "npx tsc",
            "tsc -p tsconfig.json",
            "tsc --noEmit -p ../tsconfig.json",
            "tsc --noEmit -p /etc/tsconfig.json",
            "tsc --noEmit --watch",
            "tsc --noEmit --pretty true",
            "tsc --noEmit --outDir dist",
            "eslint --fix src",
            "npx eslint --fix .",
            "eslint --fix-dry-run src",
            "eslint -o out.txt src",
            "eslint --output-file out.txt src",
            "eslint --output-file=out.txt src",
            "eslint --format json src",
            "eslint ../src",
            "eslint /tmp/a.js",
            "ruff format .",
            "ruff check --fix .",
            "ruff check --unsafe-fixes .",
            "ruff check -o out.txt .",
            "ruff check --output-file out.txt .",
            "ruff check --output-file=out.txt .",
            "ruff check --output-format json .",
            "ruff check ../src",
            "ruff check /tmp/a.py",
            # Dotfile reads in companion commands must never be auto-approved
            "cat .env && git status",
            "cat ./.env && git status",
            "cat config/.env && git status",
            "cat .ssh/id_rsa && git status",
            "head -n 5 .npmrc && node --test",
            "tail -n 5 .env.local && git status",
            "wc -l .env && git status",
            "ls .git && git status",
            "ls -la .env && pytest",
        )
        for command in rejected:
            with self.subTest(command=command):
                self.assertIsNone(replacement(event(command)))
        self.assertIsNone(replacement(event("node --test", sandbox_permissions="require_escalated")))
        self.assertIsNone(replacement(event("node --test", tty=True)))
        self.assertIsNone(replacement(event("pytest", run_in_background=True)))
        self.assertIsNone(replacement({**event("node --test"), "tool_name": "Web"}))
        self.assertIsNone(replacement({"tool_input": ["node test.cjs"]}))

    def test_safe_compound_command_rewriting_and_idempotency(self):
        prefix = shlex.join([
            sys.executable, "-B", str(HOOK.parents[1] / "prune.py"),
            "--format", "auto", "--keep-failure-log", "--",
        ])
        cases = (
            (
                "node --test; git status",
                f"{prefix} node --test; {prefix} git status",
            ),
            (
                "git status --short && node --test price.test.cjs",
                f"{prefix} git status --short && {prefix} node --test price.test.cjs",
            ),
            (
                "cat TAREFA.md; git status --short",
                f"cat TAREFA.md; {prefix} git status --short",
            ),
            (
                "head -n 120 integration/summary.cjs && git diff --stat",
                f"head -n 120 integration/summary.cjs && {prefix} git diff --stat",
            ),
            (
                "head -40 TAREFA.md && tail -n 20 integration/test.cjs; git status --short",
                f"head -40 TAREFA.md && tail -n 20 integration/test.cjs; {prefix} git status --short",
            ),
            (
                "tail -15 integration/summary.cjs && wc -l -w integration/summary.cjs && git diff --check",
                f"tail -15 integration/summary.cjs && wc -l -w integration/summary.cjs && {prefix} git diff --check",
            ),
            (
                "ls -la integration/ && pwd; git status --short",
                f"ls -la integration/ && pwd; {prefix} git status --short",
            ),
            (
                "ls && pytest -q tests/",
                f"ls && {prefix} pytest -q tests/",
            ),
            (
                "ls . && git status",
                f"ls . && {prefix} git status",
            ),
            (
                "git diff -- integration/summary.cjs; git status --short -- integration/summary.cjs",
                f"{prefix} git diff -- integration/summary.cjs; {prefix} git status --short -- integration/summary.cjs",
            ),
        )
        for command, expected in cases:
            with self.subTest(command=command):
                original = event(command, workdir="/project")
                response = replacement(original)["hookSpecificOutput"]
                self.assertEqual(response["permissionDecision"], "allow")
                updated = response["updatedInput"]
                self.assertEqual(updated["workdir"], "/project")
                self.assertEqual(updated["command"], expected)
                self.assertIsNone(replacement(event(updated["command"])))

                g_response = replacement(gemini_event(command, directory="/project"))
                self.assertEqual(g_response["decision"], "allow")
                g_updated = g_response["hookSpecificOutput"]["tool_input"]
                self.assertEqual(g_updated["command"], expected)
                self.assertIsNone(replacement(gemini_event(g_updated["command"])))

    @unittest.skipUnless(shutil.which("node"), "Node required for integration")
    def test_rewritten_compound_command_preserves_short_circuit_and_compaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            (cwd / "note.txt").write_text("hello-note\n", encoding="utf-8")
            (cwd / "test.cjs").write_text(
                "for (let n = 0; n < 40; n++) console.log('INFO processing', n);\n"
                "console.error('FAIL boom'); process.exitCode = 2;\n",
                encoding="utf-8",
            )
            env = os.environ | {"TMPDIR": tmp, "TEMP": tmp, "TMP": tmp}
            # '&&' stops after failing first segment and never prints note.txt
            and_cmd = replacement(event("node test.cjs && cat note.txt"))["hookSpecificOutput"]["updatedInput"]["command"]
            and_run = sp.run(["/bin/sh", "-c", and_cmd], cwd=cwd, capture_output=True, text=True, env=env)
            self.assertEqual(and_run.returncode, 2)
            self.assertIn("38 progress lines omitted", and_run.stdout)
            self.assertNotIn("hello-note", and_run.stdout)

            # ';' runs second segment even after failing first segment
            semi_cmd = replacement(event("node test.cjs; cat note.txt"))["hookSpecificOutput"]["updatedInput"]["command"]
            semi_run = sp.run(["/bin/sh", "-c", semi_cmd], cwd=cwd, capture_output=True, text=True, env=env)
            self.assertEqual(semi_run.returncode, 0)
            self.assertIn("38 progress lines omitted", semi_run.stdout)
            self.assertIn("hello-note", semi_run.stdout)

    def test_hook_process_stdout_is_reserved_for_valid_rewrites(self):
        for data in (b"{}", b"{bad", json.dumps(event("git push")).encode(), json.dumps(event("ls -la")).encode()):
            run = sp.run([sys.executable, "-B", HOOK], input=data, capture_output=True, check=True)
            self.assertEqual(run.stdout, b"")
            self.assertEqual(run.stderr, b"")

    @unittest.skipUnless(shutil.which("node"), "Node required for integration")
    def test_rewritten_command_runs_once_preserves_failure_status_and_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            source = cwd / "test.cjs"
            source.write_text(
                "const fs = require('node:fs'); fs.appendFileSync('runs', 'r');\n"
                "for (let n = 0; n < 40; n++) console.log('INFO processing', n);\n"
                "console.error('FAIL something at test.cjs:4'); process.exitCode = 3;\n"
            )
            updated = replacement(event("node test.cjs"))["hookSpecificOutput"]["updatedInput"]
            run = sp.run(shlex.split(updated["command"]), cwd=cwd, capture_output=True, text=True,
                         env=os.environ | {"TMPDIR": tmp, "TEMP": tmp, "TMP": tmp})
            self.assertEqual(run.returncode, 3)
            self.assertEqual((cwd / "runs").read_text(), "r")
            self.assertIn("38 progress lines omitted", run.stdout)
            self.assertIn("FAIL something at test.cjs:4", run.stdout)
            raw = list(cwd.glob("prune-*.log"))
            self.assertEqual(len(raw), 1)
            self.assertIn(raw[0].name, run.stderr)
            self.assertIn("INFO processing 20", raw[0].read_text())

    def test_session_configuration_contains_the_same_handler(self):
        command = [sys.executable, "-B", CONFIG]
        settings = json.loads(sp.check_output(command + ["--print"], text=True))
        override = sp.check_output(command + ["--session-config"], text=True)
        handler = settings["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertIn(json.dumps(handler["command"]), override)
        self.assertIn('matcher="^Bash$"', override)

    def test_configuration_leaves_existing_hooks_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            command = [sys.executable, "-B", CONFIG, project]
            sp.run(command, capture_output=True, check=True)
            sp.run(command, capture_output=True, check=True)
            target = project / ".codex" / "hooks.json"
            hook = json.loads(target.read_text())["hooks"]["PreToolUse"][0]["hooks"][0]
            self.assertEqual(shlex.split(hook["command"])[-1], str(HOOK))
            target.write_text('{"hooks": {"SessionStart": []}}')
            refused = sp.run(command, capture_output=True)
            self.assertEqual(refused.returncode, 1)
            self.assertEqual(target.read_text(), '{"hooks": {"SessionStart": []}}')

    def test_gemini_before_tool_rewrite_and_guards(self):
        for command in ("node test.cjs", "pytest -v tests/", "git diff --staged"):
            with self.subTest(command=command):
                original = gemini_event(command, directory="/project", description="run")
                response = replacement(original)
                self.assertEqual(response["decision"], "allow")
                updated = response["hookSpecificOutput"]["tool_input"]
                self.assertNotIn("updatedInput", response["hookSpecificOutput"])
                self.assertEqual(updated["directory"], "/project")
                self.assertEqual(updated["description"], "run")
                self.assertEqual(original["tool_input"]["command"], command)
                argv = shlex.split(updated["command"])
                self.assertEqual(argv[3:7], ["--format", "auto", "--keep-failure-log", "--"])
                self.assertEqual(argv[7:], command.split())
                self.assertIsNone(replacement(gemini_event(updated["command"])))

        # Rejected commands, flags, and mismatched event/tool names
        for bad in ("ls -la", "git push", "node --test | head", "pytest ../tests/a.py"):
            self.assertIsNone(replacement(gemini_event(bad)))
        self.assertIsNone(replacement(gemini_event("node test.cjs", tty=True)))
        self.assertIsNone(replacement(gemini_event("pytest", run_in_background=True)))
        self.assertIsNone(replacement({**gemini_event("node test.cjs"), "tool_name": "Web"}))
        self.assertIsNone(replacement({**gemini_event("node test.cjs"), "tool_name": "Bash"}))
        self.assertIsNone(replacement({**event("node test.cjs"), "tool_name": "run_shell_command"}))

        # End-to-end stdin/stdout check on the hook script
        run = sp.run(
            [sys.executable, "-B", HOOK],
            input=json.dumps(gemini_event("pytest -q")).encode(),
            capture_output=True,
            check=True,
        )
        parsed = json.loads(run.stdout.decode())
        self.assertEqual(parsed["decision"], "allow")
        self.assertEqual(shlex.split(parsed["hookSpecificOutput"]["tool_input"]["command"])[7:], ["pytest", "-q"])

    def test_multi_agent_configuration_print_write_idempotency_and_refusal(self):
        # Claude Code
        claude_cfg = json.loads(sp.check_output([sys.executable, "-B", CONFIG, "--agent", "claude", "--print"], text=True))
        claude_entry = claude_cfg["hooks"]["PreToolUse"][0]
        self.assertEqual(claude_entry["matcher"], "Bash")
        self.assertEqual(shlex.split(claude_entry["hooks"][0]["command"])[-1], str(HOOK))

        # Gemini CLI
        gemini_cfg = json.loads(sp.check_output([sys.executable, "-B", CONFIG, "--agent", "gemini", "--print"], text=True))
        gemini_entry = gemini_cfg["hooks"]["BeforeTool"][0]
        self.assertEqual(gemini_entry["matcher"], "run_shell_command")
        self.assertEqual(gemini_entry["hooks"][0]["name"], "prune")
        self.assertEqual(shlex.split(gemini_entry["hooks"][0]["command"])[-1], str(HOOK))

        # OpenCode
        opencode_src = sp.check_output([sys.executable, "-B", CONFIG, "--agent", "opencode", "--print"], text=True)
        self.assertIn('from "node:child_process"', opencode_src)
        self.assertIn("export const PrunePlugin", opencode_src)
        self.assertIn('"tool.execute.before"', opencode_src)
        self.assertIn(json.dumps(str(HOOK)), opencode_src)

        # Antigravity
        agy_cfg = json.loads(sp.check_output([sys.executable, "-B", CONFIG, "--agent", "antigravity", "--print"], text=True))
        agy_entry = agy_cfg["prune-auto"]["PreToolUse"][0]
        self.assertEqual(agy_entry["matcher"], "run_command")
        self.assertEqual(shlex.split(agy_entry["hooks"][0]["command"])[-1], str(HOOK))

        # --session-config rejected for non-codex agents
        for agent in ("claude", "gemini", "opencode", "antigravity"):
            with self.subTest(session_config_agent=agent):
                bad = sp.run(
                    [sys.executable, "-B", CONFIG, "--agent", agent, "--session-config"],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(bad.returncode, 2)
                self.assertIn("--session-config", bad.stderr)

        # Write, idempotency, refusal on differing file, and symlink refusal for each agent
        cases = (
            ("claude", Path(".claude") / "settings.json", '{"hooks": {}}\n'),
            ("gemini", Path(".gemini") / "settings.json", '{"hooks": {}}\n'),
            ("opencode", Path(".opencode") / "plugins" / "prune.js", "export const Other = () => ({});\n"),
            ("antigravity", Path(".agents") / "hooks.json", '{"other": {}}\n'),
        )
        for agent, rel_path, differing in cases:
            with self.subTest(agent=agent), tempfile.TemporaryDirectory() as tmp:
                project = Path(tmp)
                cmd = [sys.executable, "-B", CONFIG, "--agent", agent, str(project)]
                first = sp.run(cmd, capture_output=True, text=True, check=True)
                target = project / rel_path
                self.assertTrue(target.is_file())
                self.assertEqual(Path(first.stdout.strip()), target.resolve())
                # Second run is idempotent
                sp.run(cmd, capture_output=True, text=True, check=True)
                # Differing file is refused without modifying it
                target.write_text(differing, encoding="utf-8")
                refused = sp.run(cmd, capture_output=True, text=True)
                self.assertEqual(refused.returncode, 1)
                self.assertEqual(target.read_text(encoding="utf-8"), differing)
                # Symlink target is refused without overwriting link target
                target.unlink()
                outside = project / "outside.txt"
                outside.write_text("keep", encoding="utf-8")
                target.symlink_to(outside)
                sym_refused = sp.run(cmd, capture_output=True, text=True)
                self.assertEqual(sym_refused.returncode, 1)
                self.assertEqual(outside.read_text(encoding="utf-8"), "keep")

    @unittest.skipUnless(shutil.which("node"), "Node required for OpenCode plugin integration")
    def test_opencode_generated_plugin_executes_in_node(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            sp.run([sys.executable, "-B", CONFIG, "--agent", "opencode", str(project)], check=True, capture_output=True)
            plugin_path = project / ".opencode" / "plugins" / "prune.js"
            driver = (
                'import { pathToFileURL } from "node:url";\n'
                "const mod = await import(pathToFileURL(process.argv[1]).href);\n"
                "const hooks = await mod.PrunePlugin();\n"
                "const before = hooks['tool.execute.before'];\n"
                "const outRewrite = { args: { command: 'node test.cjs' } };\n"
                "await before({ tool: 'bash' }, outRewrite);\n"
                "const outIdem = { args: { command: outRewrite.args.command } };\n"
                "await before({ tool: 'bash' }, outIdem);\n"
                "const outSkip = { args: { command: 'ls -la' } };\n"
                "await before({ tool: 'bash' }, outSkip);\n"
                "const outOtherTool = { args: { command: 'node test.cjs' } };\n"
                "await before({ tool: 'read' }, outOtherTool);\n"
                "console.log(JSON.stringify({\n"
                "  rewritten: outRewrite.args.command,\n"
                "  idempotent: outIdem.args.command,\n"
                "  skipped: outSkip.args.command,\n"
                "  otherTool: outOtherTool.args.command,\n"
                "}));\n"
            )
            run = sp.run(
                ["node", "--input-type=module", "-e", driver, str(plugin_path)],
                capture_output=True,
                text=True,
                check=True,
            )
            result = json.loads(run.stdout)
            argv = shlex.split(result["rewritten"])
            self.assertEqual(argv[3:7], ["--format", "auto", "--keep-failure-log", "--"])
            self.assertEqual(argv[7:], ["node", "test.cjs"])
            self.assertEqual(result["idempotent"], result["rewritten"])
            self.assertEqual(result["skipped"], "ls -la")
            self.assertEqual(result["otherTool"], "node test.cjs")

    def test_antigravity_pre_tool_use_rewrite_and_guards(self):
        event = {
            "hookEventName": "PreToolUse",
            "toolCall": {
                "id": "call_1",
                "name": "run_command",
                "args": {"CommandLine": "git status --short"},
            },
        }
        run = sp.run(
            [sys.executable, "-B", HOOK],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            check=True,
        )
        reply = json.loads(run.stdout)
        self.assertEqual(reply["decision"], "allow")
        argv = shlex.split(reply["overwrite"]["CommandLine"])
        self.assertEqual(argv[3:7], ["--format", "auto", "--keep-failure-log", "--"])
        self.assertEqual(argv[7:], ["git", "status", "--short"])

        # Daemon commands, non-run_command tools, and non-eligible commands stay untouched
        skipped_events = [
            {
                "hookEventName": "PreToolUse",
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "git status --short", "IsDaemon": True},
                },
            },
            {
                "hookEventName": "PreToolUse",
                "toolCall": {
                    "name": "read_file",
                    "args": {"CommandLine": "git status --short"},
                },
            },
            {
                "hookEventName": "PreToolUse",
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "echo hello"},
                },
            },
        ]
        for skipped in skipped_events:
            res = sp.run(
                [sys.executable, "-B", HOOK],
                input=json.dumps(skipped),
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(res.stdout, "")


if __name__ == "__main__":
    unittest.main()
