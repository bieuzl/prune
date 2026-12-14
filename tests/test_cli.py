"""End-to-end tests for prune.py (--audit, --proxy), unified cli.py subcommands, and pyproject.toml."""

import http.client
import json
import os
from pathlib import Path
import re
import shutil
import signal
from stat import S_IMODE
import subprocess
import sys
import tempfile
import tomllib
import unittest

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "prune-engine"
PRUNE_PY = [sys.executable, "-B", str(PLUGIN / "prune.py")]
CLI_PY = [sys.executable, "-B", str(PLUGIN / "cli.py")]

BANNER_RE = re.compile(
    r"^\[prune\] cache-safe proxy listening on http://([^:\s]+):(\d+) -> (.+)$"
)


def _http_get_health(host: str, port: int) -> tuple[int, dict]:
    conn = http.client.HTTPConnection(host, port, timeout=5)
    try:
        conn.request("GET", "/health")
        resp = conn.getresponse()
        body = resp.read().decode("utf-8")
        return resp.status, json.loads(body)
    finally:
        conn.close()


def _start_and_check_proxy(cmd: list[str], upstream: str) -> tuple[int, dict, str]:
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stderr is not None
        banner = proc.stderr.readline().strip()
        match = BANNER_RE.match(banner)
        if not match:
            rest = proc.stderr.read()
            raise AssertionError(f"Unexpected proxy banner: {banner!r} (rest={rest!r})")
        host, port_str, reported_upstream = match.groups()
        assert reported_upstream == upstream
        status, payload = _http_get_health(host, int(port_str))
        proc.send_signal(signal.SIGINT)
        exit_code = proc.wait(timeout=5)
        assert exit_code == 0, f"Expected clean SIGINT exit 0, got {exit_code}"
        return status, payload, banner
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()


class PruneAuditAndProxyFlags(unittest.TestCase):
    def test_audit_human_and_json_and_error_handling(self):
        skill = REPO / "SKILL.md"
        human = subprocess.run(PRUNE_PY + ["--audit", str(skill)], capture_output=True, text=True)
        self.assertEqual(human.returncode, 0)
        self.assertEqual(human.stderr, "")
        self.assertIn("PRUNE context audit", human.stdout)
        self.assertIn(str(skill), human.stdout)

        as_json = subprocess.run(
            PRUNE_PY + ["--audit", str(skill), "--audit-json"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(as_json.returncode, 0)
        self.assertEqual(as_json.stderr, "")
        report = json.loads(as_json.stdout)
        self.assertEqual(len(report["files"]), 1)
        self.assertEqual(report["files"][0]["path"], str(skill))
        self.assertGreater(report["total_tokens"], 0)
        self.assertEqual(report["cost_10_turns"], report["total_tokens"] * 10)
        self.assertEqual(report["cost_30_turns"], report["total_tokens"] * 30)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = root / "AGENTS.md"
            b = root / "CLAUDE.md"
            a.write_text("# Rules\nKeep output concise.\n", encoding="utf-8")
            b.write_text("# Notes\nAlways verify before stopping.\n", encoding="utf-8")

            multi = subprocess.run(
                PRUNE_PY + ["--audit", str(a), str(b), "--audit-json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(multi.returncode, 0)
            self.assertEqual(multi.stderr, "")
            multi_data = json.loads(multi.stdout)
            self.assertEqual(len(multi_data["files"]), 2)
            self.assertEqual(
                multi_data["total_tokens"],
                sum(item["tokens"] for item in multi_data["files"]),
            )

            missing = subprocess.run(
                PRUNE_PY + ["--audit", str(root / "missing.md")],
                capture_output=True,
                text=True,
            )
            self.assertEqual(missing.returncode, 127)
            self.assertEqual(missing.stdout, "")
            self.assertIn("prune:", missing.stderr)

            directory = subprocess.run(
                PRUNE_PY + ["--audit", str(root)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(directory.returncode, 126)
            self.assertEqual(directory.stdout, "")
            self.assertIn("prune:", directory.stderr)

            if hasattr(os, "symlink"):
                link = root / "link.md"
                os.symlink(a, link)
                sym = subprocess.run(
                    PRUNE_PY + ["--audit", str(link)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(sym.returncode, 126)
                self.assertEqual(sym.stdout, "")
                self.assertIn("prune:", sym.stderr)

    def test_audit_mutual_exclusion(self):
        skill = str(REPO / "SKILL.md")
        bad_cases = (
            ["--audit-json"],
            ["--audit", skill, "--stats"],
            ["--audit", skill, "--stats-json"],
            ["--audit", skill, "--inspect", skill],
            ["--audit", skill, "--proxy", "--proxy-upstream", "http://127.0.0.1:9"],
            ["--audit", skill, "--", sys.executable, "-c", "pass"],
            ["--audit", skill, "--capture", "/tmp/unused.log"],
            ["--audit", skill, "--keep-failure-log"],
            ["--audit", skill, "--progress-prefix", "step "],
            ["--audit", skill, "--summarize-passes"],
            ["--audit", skill, "--format", "auto"],
        )
        for args in bad_cases:
            with self.subTest(args=args):
                res = subprocess.run(PRUNE_PY + args, capture_output=True, text=True)
                self.assertEqual(res.returncode, 2)
                self.assertEqual(res.stdout, "")
                self.assertTrue(res.stderr.strip())

    def test_proxy_argument_validation_and_mutual_exclusion(self):
        skill = str(REPO / "SKILL.md")
        bad_cases = (
            ["--proxy"],
            ["--proxy-upstream", "http://127.0.0.1:9"],
            ["--proxy-host", "127.0.0.1"],
            ["--proxy-port", "8787"],
            ["--proxy-save-captures"],
            ["--proxy-allow-non-loopback"],
            ["--proxy", "--proxy-upstream", "ftp://example.com"],
            ["--proxy", "--proxy-upstream", "https://api.openai.com", "--proxy-host", "0.0.0.0"],
            ["--proxy", "--proxy-upstream", "https://api.openai.com", "--proxy-port", "70000"],
            ["--proxy", "--proxy-upstream", "http://127.0.0.1:9", "--stats"],
            ["--proxy", "--proxy-upstream", "http://127.0.0.1:9", "--inspect", skill],
            ["--proxy", "--proxy-upstream", "http://127.0.0.1:9", "--audit", skill],
            ["--proxy", "--proxy-upstream", "http://127.0.0.1:9", "--", sys.executable, "-c", "pass"],
            ["--proxy", "--proxy-upstream", "http://127.0.0.1:9", "--keep-failure-log"],
            ["--proxy", "--proxy-upstream", "http://127.0.0.1:9", "--format", "auto"],
        )
        for args in bad_cases:
            with self.subTest(args=args):
                res = subprocess.run(PRUNE_PY + args, capture_output=True, text=True)
                self.assertEqual(res.returncode, 2)
                self.assertEqual(res.stdout, "")
                self.assertTrue(res.stderr.strip())

    def test_proxy_live_startup_health_and_clean_shutdown(self):
        upstream = "http://127.0.0.1:1"
        status, payload, banner = _start_and_check_proxy(
            PRUNE_PY
            + [
                "--proxy",
                "--proxy-upstream",
                upstream,
                "--proxy-host",
                "127.0.0.1",
                "--proxy-port",
                "0",
            ],
            upstream,
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"status": "ok", "proxy": "prune"})
        self.assertIn("[prune] cache-safe proxy listening on http://127.0.0.1:", banner)


class UnifiedCliSubcommands(unittest.TestCase):
    def test_version_matches_plugin_manifest(self):
        manifest = json.loads((PLUGIN / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
        res = subprocess.run(CLI_PY + ["version"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stderr, "")
        self.assertEqual(res.stdout.strip(), f"prune-engine {manifest['version']}")

    def test_audit_subcommand_human_and_json(self):
        skill = str(REPO / "SKILL.md")
        human = subprocess.run(CLI_PY + ["audit", skill], capture_output=True, text=True)
        self.assertEqual(human.returncode, 0)
        self.assertEqual(human.stderr, "")
        self.assertIn("PRUNE context audit", human.stdout)

        as_json = subprocess.run(CLI_PY + ["audit", skill, "--json"], capture_output=True, text=True)
        self.assertEqual(as_json.returncode, 0)
        self.assertEqual(as_json.stderr, "")
        data = json.loads(as_json.stdout)
        self.assertEqual(data["files"][0]["path"], skill)

    def test_run_defaults_to_auto_and_keep_failure_log(self):
        payload = (
            b"".join(f"INFO processing {i}\n".encode() for i in range(30))
            + b"FAIL checkout.test.js:18 expected 10 got 9\n"
        )
        script_fail = f"import os; os.write(1, {payload!r}); raise SystemExit(7)"
        script_pass = f"import os; os.write(1, {payload!r}); raise SystemExit(0)"

        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ | {"TMPDIR": tmp, "TEMP": tmp, "TMP": tmp}
            fail_run = subprocess.run(
                CLI_PY + ["run", "--", sys.executable, "-c", script_fail],
                env=env,
                capture_output=True,
            )
            self.assertEqual(fail_run.returncode, 7)
            self.assertIn(b"28 progress lines omitted (1-28)", fail_run.stdout)
            self.assertIn(b"FAIL checkout.test.js:18", fail_run.stdout)
            self.assertIn(b"[prune] Original failure log: ", fail_run.stderr)
            logs = list(Path(tmp).glob("prune-*.log"))
            self.assertEqual(len(logs), 1)
            self.assertEqual(S_IMODE(logs[0].stat().st_mode), 0o600)
            self.assertEqual(logs[0].read_bytes(), payload)

            # Inspect the retained log via `cli.py inspect`
            insp = subprocess.run(
                CLI_PY + ["inspect", str(logs[0]), "--match", "checkout", "--context", "1"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(insp.returncode, 0)
            self.assertEqual(insp.stderr, "")
            self.assertIn("31: FAIL checkout.test.js:18", insp.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ | {"TMPDIR": tmp, "TEMP": tmp, "TMP": tmp}
            pass_run = subprocess.run(
                CLI_PY + ["run", "--", sys.executable, "-c", script_pass],
                env=env,
                capture_output=True,
            )
            self.assertEqual(pass_run.returncode, 0)
            self.assertEqual(pass_run.stderr, b"")
            self.assertIn(b"28 progress lines omitted (1-28)", pass_run.stdout)
            self.assertEqual(list(Path(tmp).glob("prune-*.log")), [])

        with tempfile.TemporaryDirectory() as tmp:
            cap = Path(tmp) / "raw.log"
            cap_run = subprocess.run(
                CLI_PY + ["run", "--capture", str(cap), "--", sys.executable, "-c", script_fail],
                capture_output=True,
            )
            self.assertEqual(cap_run.returncode, 7)
            self.assertEqual(cap_run.stderr, b"")
            self.assertEqual(cap.read_bytes(), payload)

            plain_run = subprocess.run(
                CLI_PY + ["run", "--format", "plain", "--", sys.executable, "-c", script_pass],
                capture_output=True,
            )
            self.assertEqual(plain_run.returncode, 0)
            self.assertEqual(plain_run.stdout, payload)

            missing_cmd = subprocess.run(CLI_PY + ["run", "--"], capture_output=True, text=True)
            self.assertEqual(missing_cmd.returncode, 2)

    def test_stats_subcommand_human_json_and_reset(self):
        payload = b"".join(f"INFO processing {i}\n".encode() for i in range(25))
        script = f"import os; os.write(1, {payload!r})"
        base_env = {k: v for k, v in os.environ.items() if k not in ("PRUNE_STATS", "PRUNE_STATS_PATH")}

        with tempfile.TemporaryDirectory() as tmp:
            xdg = Path(tmp) / "xdg"
            env = base_env | {"PRUNE_STATS": "1", "XDG_DATA_HOME": str(xdg)}
            run = subprocess.run(
                CLI_PY + ["run", "--", sys.executable, "-c", script],
                env=env,
                capture_output=True,
            )
            self.assertEqual(run.returncode, 0)

            human = subprocess.run(CLI_PY + ["stats"], env=env, capture_output=True, text=True)
            self.assertEqual(human.returncode, 0)
            self.assertEqual(human.stderr, "")
            self.assertIn("PRUNE local stats (offline)", human.stdout)
            self.assertIn("1 (1 compacted)", human.stdout)

            as_json = subprocess.run(CLI_PY + ["stats", "--json"], env=env, capture_output=True, text=True)
            self.assertEqual(as_json.returncode, 0)
            self.assertEqual(as_json.stderr, "")
            summary = json.loads(as_json.stdout)
            self.assertEqual(summary["runs"], 1)
            self.assertEqual(summary["compacted_runs"], 1)

            reset = subprocess.run(CLI_PY + ["stats", "--reset"], env=env, capture_output=True, text=True)
            self.assertEqual(reset.returncode, 0)
            self.assertEqual(reset.stderr, "")

            after = subprocess.run(CLI_PY + ["stats", "--json"], env=env, capture_output=True, text=True)
            self.assertEqual(json.loads(after.stdout)["runs"], 0)

    def test_proxy_subcommand_live_health(self):
        upstream = "http://127.0.0.1:1"
        status, payload, banner = _start_and_check_proxy(
            CLI_PY + ["proxy", "--upstream", upstream, "--host", "127.0.0.1", "--port", "0"],
            upstream,
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"status": "ok", "proxy": "prune"})
        self.assertIn("-> http://127.0.0.1:1", banner)

    def test_init_and_uninstall_subcommands_in_temp_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "sample-proj"
            project.mkdir()

            dry = subprocess.run(
                CLI_PY + ["init", str(project), "--agent", "codex", "--dry-run"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(dry.returncode, 0)
            self.assertIn("would install:", dry.stdout)
            self.assertFalse((project / ".codex" / "hooks.json").exists())

            inst = subprocess.run(
                CLI_PY + ["init", str(project), "--agent", "codex"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(inst.returncode, 0)
            self.assertTrue((project / ".agents" / "skills" / "prune" / "SKILL.md").is_file())
            self.assertTrue((project / ".codex" / "hooks.json").is_file())

            uninst = subprocess.run(
                CLI_PY + ["uninstall", str(project), "--agent", "codex"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(uninst.returncode, 0)
            self.assertFalse((project / ".agents" / "skills" / "prune" / "SKILL.md").exists())
            self.assertFalse((project / ".codex" / "hooks.json").exists())

    def test_standalone_layout_without_scripts_reports_actionable_init_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            standalone = Path(tmp) / "site-packages"
            standalone.mkdir()
            shutil.copy2(PLUGIN / "cli.py", standalone / "cli.py")
            shutil.copy2(PLUGIN / "prune.py", standalone / "prune.py")
            shutil.copytree(PLUGIN / "engine", standalone / "engine")
            shutil.copytree(PLUGIN / "hooks", standalone / "hooks")

            res = subprocess.run(
                [sys.executable, "-B", str(standalone / "cli.py"), "init", tmp],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 1)
            self.assertIn("scripts/install.py", res.stderr)

            aud = subprocess.run(
                [sys.executable, "-B", str(standalone / "cli.py"), "audit", str(REPO / "SKILL.md")],
                capture_output=True,
                text=True,
            )
            self.assertEqual(aud.returncode, 0)
            self.assertIn("PRUNE context audit", aud.stdout)

    def test_dash_prefixed_filenames_and_patterns_not_injected_as_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. File literally named "--audit-json" audited via `cli.py audit -- --audit-json`
            dash_md = root / "--audit-json"
            dash_md.write_text("# Dash File\n\nConcise rule.\n", encoding="utf-8")
            aud = subprocess.run(
                CLI_PY + ["audit", "--", "--audit-json"],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(aud.returncode, 0, aud.stderr)
            self.assertIn("PRUNE context audit", aud.stdout)
            self.assertIn("--audit-json", aud.stdout)
            self.assertNotIn('"files": [', aud.stdout)

            # 2. `--match=-v` passed to `cli.py inspect` treated as literal pattern, not a flag
            log = root / "sample.log"
            log.write_text("line one\nrunning pytest -v now\nline three\n", encoding="utf-8")
            insp = subprocess.run(
                CLI_PY + ["inspect", str(log), "--match=-v", "--context", "0"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(insp.returncode, 0, insp.stderr)
            self.assertEqual(insp.stdout.strip(), "2: running pytest -v now")

            # 3. Project dir starting with `-` handled cleanly via `--` in `_run_installer`
            dash_proj = root / "-proj"
            dash_proj.mkdir()
            init_dry = subprocess.run(
                CLI_PY + ["init", "--agent", "codex", "--dry-run", "--", "-proj"],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(init_dry.returncode, 0, init_dry.stderr)
            self.assertIn("would install:", init_dry.stdout)


def _semver_to_pep440(version: str) -> str:
    match = re.fullmatch(r"(\d+\.\d+\.\d+)-(alpha|beta|rc)\.(\d+)", version)
    if match:
        base, pre, num = match.groups()
        suffix = {"alpha": "a", "beta": "b", "rc": "rc"}[pre]
        return f"{base}{suffix}{num}"
    return version


class PyprojectValidation(unittest.TestCase):
    def test_pyproject_toml_structure_and_zero_runtime_deps(self):
        pyproject_path = REPO / "pyproject.toml"
        self.assertTrue(pyproject_path.is_file())
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))

        manifest = json.loads((PLUGIN / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
        project = data["project"]
        self.assertEqual(project["name"], "prune-engine")
        self.assertEqual(project["version"], _semver_to_pep440(manifest["version"]))
        self.assertEqual(project["requires-python"], ">=3.10")
        self.assertEqual(project["dependencies"], [])
        self.assertEqual(project["scripts"]["prune"], "cli:main")

        setuptools_cfg = data["tool"]["setuptools"]
        self.assertEqual(setuptools_cfg["package-dir"], {"": "plugins/prune-engine"})
        self.assertEqual(setuptools_cfg["py-modules"], ["cli", "prune"])
        self.assertEqual(setuptools_cfg["packages"], ["engine", "hooks"])

        src_root = REPO / setuptools_cfg["package-dir"][""]
        for mod in setuptools_cfg["py-modules"]:
            self.assertTrue((src_root / f"{mod}.py").is_file())
        for pkg in setuptools_cfg["packages"]:
            self.assertTrue((src_root / pkg).is_dir())


if __name__ == "__main__":
    unittest.main()
