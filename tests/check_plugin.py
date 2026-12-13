"""Install into a temporary Codex profile and run the installed entry point."""

import argparse
import json
import os
from pathlib import Path
from queue import Queue
import subprocess
import sys
import tempfile
from threading import Thread
from zipfile import ZipFile

REPO = Path(__file__).resolve().parents[1]


def codex_plugin(env, *arguments):
    result = subprocess.run(
        ["codex", "plugin", *arguments, "--json"], capture_output=True, text=True, env=env,
        timeout=20,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)


def list_skills(env, cwd):
    """Read skills through the runtime in the same isolated profile."""
    with subprocess.Popen(
        ["codex", "app-server"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True,
    ) as server:
        responses = Queue()

        def read_responses():
            for line in server.stdout:
                response = json.loads(line)
                if "id" in response:
                    responses.put(response)

        def send(request):
            print(json.dumps(request), file=server.stdin, flush=True)

        reader = Thread(target=read_responses, daemon=True)
        reader.start()
        try:
            send({"id": 1, "method": "initialize", "params": {
                "clientInfo": {"name": "prune-plugin-test", "version": "1"},
            }})
            response = responses.get(timeout=10)
            assert response["id"] == 1 and "result" in response, response
            send({"method": "initialized"})
            send({"id": 2, "method": "skills/list", "params": {"cwds": [cwd]}})
            response = responses.get(timeout=10)
            assert response["id"] == 2 and "result" in response, response
            return response["result"]["data"][0]["skills"]
        finally:
            server.terminate()
            server.wait(timeout=5)
            reader.join(timeout=5)


def check_installed_cli(plugin, workspace):
    cli = [sys.executable, "-B", plugin / "prune.py"]
    command = cli + ["--progress-prefix", "item ", "--",
                     sys.executable, "-c", "for n in range(1000): print(f'item {n}')"]
    output = subprocess.check_output(command, cwd=workspace, text=True, timeout=15)
    assert output.splitlines() == ["item 0", "[prune] 998 progress lines omitted", "item 999"]

    records = "".join(f"# Subtest: example {n}\nok {n} - example {n}\n"
                      "  ---\n  duration_ms: 1\n  type: 'test'\n  ...\n" for n in range(1, 7))
    failure = "not ok 7 - payment\n  ---\n  message: wrong total\n  ...\n"
    totals = ("1..7\n# tests 7\n# suites 0\n# pass 6\n# fail 1\n"
              "# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 7\n")
    original = ("TAP version 13\n" + records + failure + totals).encode()

    def run_auto(original_output, filename):
        capture = workspace / filename
        command = cli + ["--format", "auto", "--capture", capture, "--",
                         sys.executable, "-c", f"import os; os.write(1, {original_output!r}); raise SystemExit(1)"]
        result = subprocess.run(command, cwd=workspace, capture_output=True, timeout=15)
        assert result.returncode == 1 and not result.stderr
        assert capture.read_bytes() == original_output
        return result.stdout

    reduced_tap = run_auto(original, "tap.log")
    assert b"[prune] 4 passing tests omitted (2-5)" in reduced_tap
    assert (failure + totals).encode() in reduced_tap

    counters = b"".join(f"INFO processing {n}\n".encode() for n in range(100))
    noteworthy = b"INFO processing 100: delivery pending\nFAIL cart.js:4\n"
    reduced_counters = run_auto(counters + noteworthy, "counters.log")
    assert reduced_counters.splitlines() == [
        b"INFO processing 0", b"[prune] 98 progress lines omitted (1-98)",
        b"INFO processing 99", *noteworthy.splitlines(),
    ]


    for status in (1, 0):
        with tempfile.TemporaryDirectory(dir=workspace) as log_dir:
            command = cli + ["--format", "auto", "--keep-failure-log", "--", sys.executable, "-c",
                             f"import os; os.write(1, {counters!r}); raise SystemExit({status})"]
            child_env = os.environ | {"TMPDIR": log_dir, "TEMP": log_dir, "TMP": log_dir}
            result = subprocess.run(command, cwd=workspace, env=child_env, capture_output=True, timeout=15)
            assert result.returncode == status and b"98 progress lines omitted" in result.stdout
            logs = list(Path(log_dir).glob("prune-*.log"))
            if status:
                assert len(logs) == 1 and os.fsencode(logs[0].name) in result.stderr
                assert logs[0].read_bytes() == counters
            else:
                assert not logs and not result.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, help="test a packaged release instead of the checkout")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="prune-plugin-test-") as tmp:
        workspace = Path(tmp)
        source = REPO
        if args.zip:
            source = workspace / "extracted"
            with ZipFile(args.zip) as archive:
                assert archive.testzip() is None
                archive.extractall(source)
        profile = workspace / "profile"
        profile.mkdir()
        # The child sees an empty Codex profile. The active profile is untouched.
        isolated = os.environ | {"CODEX_HOME": str(profile)}
        market = codex_plugin(isolated, "marketplace", "add", str(source))
        assert market["marketplaceName"] == "prune"
        listing = codex_plugin(isolated, "list", "--available", "--marketplace", "prune")
        assert any(item["pluginId"] == "prune-engine@prune" for item in listing["available"])
        installed = codex_plugin(isolated, "add", "prune-engine@prune")
        plugin = Path(installed["installedPath"])
        assert plugin.is_relative_to(profile.resolve())
        skill = plugin / "skills" / "prune-engine" / "SKILL.md"
        discovered = list_skills(isolated, tmp)
        assert any(entry["name"] == "prune-engine:prune-engine" and
                   Path(entry["path"]).resolve() == skill.resolve() for entry in discovered)
        check_installed_cli(plugin, workspace)
        print("Codex marketplace, skill discovery and installed CLI passed")


if __name__ == "__main__":
    main()
