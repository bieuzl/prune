"""Exercise the CLI with real subprocesses and the reducers with exact byte comparisons."""

import json
import os
from pathlib import Path
from stat import S_IMODE
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "prune-engine"
sys.path.insert(0, str(PLUGIN))
from engine.formats import (
    GO_PASS_LINE,
    GO_RUN_LINE,
    PYTEST_PASS,
    VITE_MARKER,
    compact_build_output,
    compact_cargo_test,
    compact_cr_progress,
    compact_git_diff,
    compact_git_status,
    compact_go_test,
    compact_interleaved_logs,
    compact_jest_vitest,
    compact_linter,
    compact_node_spec,
    compact_pytest,
)
from engine.reduce import compact_auto, compact_progress, compact_tap
import prune as prune_cli

FOOTER = (
    b"1..3\n# tests 3\n# suites 0\n# pass 1\n# fail 1\n"
    b"# cancelled 0\n# skipped 1\n# todo 0\n# duration_ms 54.1\n"
)
TIMING = b"  ---\n  duration_ms: 2.5\n  type: 'test'\n  ...\n"
FAILURE = b"not ok 2 - payment\n  ---\n  message: 'wrong total'\n  stack: |\n    charge.js:42\n  ...\n"
TAP = b"TAP version 13\nok 1 - cash\n" + TIMING + FAILURE + b"ok 3 - card # SKIP\n" + TIMING + FOOTER
PROGRESS = b"".join(f"process {index}\n".encode() for index in range(10))
CLI = [sys.executable, "-B", str(PLUGIN / "prune.py")]


def passing_tap(first, last):
    return b"".join(
        f"# Subtest: case {n}\nok {n} - case {n}\n".encode() + TIMING
        for n in range(first, last + 1)
    )


def tap_totals(tests, *, passed, failed=0, skipped=0, todo=0):
    return (
        f"1..{tests}\n# tests {tests}\n# suites 0\n# pass {passed}\n# fail {failed}\n"
        f"# cancelled 0\n# skipped {skipped}\n# todo {todo}\n# duration_ms 54.1\n"
    ).encode()


def numbered_progress(prefix, first, count, ending=b"\n"):
    return b"".join(prefix + str(n).encode() + ending for n in range(first, first + count))


class Reducers(unittest.TestCase):
    def test_tap_preserves_failure_details_and_totals(self):
        expected = TAP.replace(TIMING, b"", 1)
        self.assertEqual(compact_tap(TAP), expected)
        self.assertEqual(compact_tap(TAP.replace(b"\n", b"\r\n")), expected.replace(b"\n", b"\r\n"))

    def test_incomplete_or_unknown_output_is_unchanged(self):
        for data in (TAP.removesuffix(FOOTER), b"some output\n" + TAP, b"\xff arbitrary bytes\x00"):
            self.assertEqual(compact_tap(data), data)

    def test_tap_leaves_unknown_success_diagnostics(self):
        data = TAP.replace(b"  type: 'test'", b"  detail: 'check this'")
        self.assertEqual(compact_tap(data), data)

    def test_pass_summary_keeps_diagnostics_status_and_test_boundaries(self):
        diagnostic = b"# WARNING stderr payload\n# detail: balance mismatch\n"
        failure = FAILURE.replace(b"not ok 2", b"not ok 41")
        skip = b"ok 82 - excluded card # SKIP\n" + TIMING
        todo = b"not ok 83 - refund # TODO verify\n  ---\n  detail: unexpected receipt\n  ...\n"
        totals = tap_totals(83, passed=80, failed=1, skipped=1, todo=1)
        original = b"TAP version 13\n" + passing_tap(1, 40) + diagnostic + failure + passing_tap(42, 81)
        original += skip + todo + totals
        compacted = compact_tap(original, summarize_passes=True)
        self.assertLess(len(compacted), len(original) // 5)
        for preserved in (
            diagnostic, failure, skip, todo, totals, b"ok 1 -", b"ok 40 -", b"ok 42 -", b"ok 81 -",
            b"# [prune] 38 passing tests omitted (2-39)", b"# [prune] 38 passing tests omitted (43-80)",
        ):
            self.assertIn(preserved, compacted)
        self.assertNotIn(b"case 17\n", compacted)
        self.assertNotIn(b"passing tests omitted", compact_tap(original))

    def test_ambiguous_pass_records_split_runs(self):
        data = b"TAP version 13\n" + passing_tap(1, 3)
        data += b"# Subtest: keep this separate\nok 4 - mismatching name\n" + TIMING
        data += passing_tap(5, 7)
        data += b"# Subtest: unique diagnostic\nok 8 - unique diagnostic\n  ---\n  detail: unusual\n  ...\n"
        data += passing_tap(9, 11) + passing_tap(14, 16)
        data += b"# Subtest: counter warning\nok 17 - counter warning\n" + TIMING
        data += passing_tap(18, 20) + tap_totals(20, passed=18)
        compacted = compact_tap(data, summarize_passes=True)
        self.assertNotIn(b"passing tests omitted", compacted)
        self.assertIn(b"# Subtest: keep this separate\n", compacted)
        self.assertIn(b"detail: unusual\n", compacted)
        self.assertIn(b"# Subtest: counter warning\n", compacted)
        self.assertIn(b"ok 7 - case 7\n", compacted)
        self.assertIn(b"ok 15 - case 15\n", compacted)

    def test_progress_exposes_diagnostics_between_runs(self):
        diagnostic = b"process WARNING at thing.js:1\n"
        data = PROGRESS + diagnostic + PROGRESS + b"Total 2 failed 1\n"
        reduced = compact_progress(data, b"process ")
        self.assertIn(diagnostic, reduced)
        self.assertTrue(reduced.endswith(b"Total 2 failed 1\n"))
        self.assertEqual(reduced.count(b"8 progress lines omitted"), 2)
        self.assertLess(len(reduced), len(data))

    def test_short_run_and_non_matching_binary_output(self):
        data = b"process 1\r\nprocess 2\r\n\xff\x00\nprocess 3"
        self.assertEqual(compact_progress(data, b"process "), data)

    def test_auto_summarizes_recognized_tap_and_leaves_incomplete_tap_whole(self):
        original = b"TAP version 13\n" + passing_tap(1, 16)
        incomplete = original + numbered_progress(b"INFO processing ", 0, 20)
        self.assertEqual(compact_auto(incomplete), incomplete)
        with_footer = original + tap_totals(16, passed=16)
        self.assertIn(b"# [prune] 14 passing tests omitted (2-15)\n", compact_auto(with_footer))
        self.assertEqual(compact_auto(with_footer), compact_tap(with_footer, summarize_passes=True))

    def test_auto_preserves_progress_boundaries_and_diagnostics_byte_for_byte(self):
        progress_a = numbered_progress(b"INFO processing ", 0, 16)
        progress_b = numbered_progress(b"INFO prepared fixture ", 42, 18, b"\r\n")
        warning = b"INFO processing 16 WARNING at thing.js:1\n\x00\xff\n"
        diagnostic = b"FAIL assay.cjs:42\nTotal 2 failed 1\n"
        data = progress_a + warning + progress_b + diagnostic
        expected = (
            b"INFO processing 0\n[prune] 14 progress lines omitted (1-14)\nINFO processing 15\n"
            + warning + b"INFO prepared fixture 42\r\n[prune] 16 progress lines omitted (43-58)\r\n"
            + b"INFO prepared fixture 59\r\n" + diagnostic
        )
        self.assertEqual(compact_auto(data), expected)

    def test_auto_refuses_ambiguous_progress(self):
        ordinary = b"INFO processing "
        short_run = numbered_progress(ordinary, 0, 15)
        candidates = (
            short_run,
            short_run + b"INFO processing 015\n",
            short_run + b"INFO processing 15 warning\n",
            short_run + b"INFO processing 15\r\n",
            short_run + b"INFO processing 15",
            short_run + numbered_progress(b"INFO prepared fixture ", 15, 15),
            short_run + numbered_progress(ordinary, 16, 15),
            short_run + numbered_progress(ordinary, 3, 15),
            numbered_progress(b"INFO completed order ", 0, 100),
            b"INFO processing 10\n" * 25,
        )
        for original in candidates:
            with self.subTest(original=original[:50]):
                self.assertEqual(compact_auto(original), original)


class Command(unittest.TestCase):
    def test_auto_mode_requires_capture_and_preserves_failure_status(self):
        original = numbered_progress(b"INFO processing ", 0, 20) + b"FAIL invoice.js:42\n"
        command = [sys.executable, "-c", f"import os; os.write(1, {original!r}); raise SystemExit(9)"]
        refused = subprocess.run(CLI + ["--format", "auto", "--", *command], capture_output=True)
        self.assertEqual(refused.returncode, 2)
        self.assertIn(b"--format auto requires --capture", refused.stderr)
        self.assertFalse(refused.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "auto.log"
            options = ["--format", "auto", "--capture", raw]
            run = subprocess.run(CLI + options + ["--", *command], capture_output=True)
            self.assertEqual(run.returncode, 9)
            self.assertIn(b"18 progress lines omitted (1-18)", run.stdout)
            self.assertTrue(run.stdout.endswith(b"FAIL invoice.js:42\n"))
            self.assertEqual(raw.read_bytes(), original)
            mixed = subprocess.run(CLI + options + ["--progress-prefix", "INFO ", "--", *command], capture_output=True)
            self.assertEqual(mixed.returncode, 2)
            self.assertIn(b"cannot be combined with explicit reductions", mixed.stderr)

    def test_tap_pass_summary_requires_recoverable_log(self):
        original = b"TAP version 13\n" + passing_tap(1, 10) + tap_totals(10, passed=10)
        command = [sys.executable, "-c", f"import os; os.write(1, {original!r}); raise SystemExit(9)"]
        options = ["--format", "node-tap", "--summarize-passes"]
        refused = subprocess.run(CLI + options + ["--", *command], capture_output=True)
        self.assertEqual(refused.returncode, 2)
        self.assertIn(b"requires --format node-tap with --capture or --keep-failure-log", refused.stderr)
        self.assertFalse(refused.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "tap.log"
            run = subprocess.run(CLI + options + ["--capture", raw, "--", *command], capture_output=True)
            self.assertEqual(run.returncode, 9)
            self.assertIn(b"8 passing tests omitted (2-9)", run.stdout)
            self.assertEqual(raw.read_bytes(), original)

    def test_status_and_original_combined_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "verbatim.bin"
            script = f"import os; os.write(1, {PROGRESS!r}); os.write(2, b'error at app.js:1\\n'); raise SystemExit(17)"
            run = subprocess.run(
                CLI + ["--progress-prefix", "process ", "--capture", raw, "--", sys.executable, "-c", script],
                capture_output=True,
            )
            self.assertEqual(run.returncode, 17)
            self.assertIn(b"8 progress lines omitted", run.stdout)
            self.assertIn(b"error at app.js:1", run.stdout)
            self.assertEqual(raw.read_bytes(), PROGRESS + b"error at app.js:1\n")
            self.assertEqual(S_IMODE(raw.stat().st_mode), 0o600)

    def test_never_overwrites_a_capture_or_runs_the_child_in_that_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "exists"
            raw.write_bytes(b"preserved")
            run = subprocess.run(
                CLI + ["--capture", raw, "--", sys.executable, "-c", "print('child ran')"], capture_output=True
            )
            self.assertNotEqual(run.returncode, 0)
            self.assertEqual(run.stdout, b"")
            self.assertEqual(raw.read_bytes(), b"preserved")

    @unittest.skipUnless(os.name == "posix", "POSIX exit status")
    def test_signal_propagates_as_shell_exit_code(self):
        command = "import os,signal; os.kill(os.getpid(), signal.SIGTERM)"
        run = subprocess.run(CLI + ["--", sys.executable, "-c", command], capture_output=True)
        self.assertEqual(run.returncode, 143)

    def test_pass_through_for_large_results(self):
        program = (
            "import prune,sys; prune.MAX_REDUCTION_BYTES=1; "
            "raise SystemExit(prune.main(sys.argv[1:]))"
        )
        run = subprocess.run(
            [sys.executable, "-B", "-c", program, "--progress-prefix", "process ", "--",
             sys.executable, "-c", f"import os; os.write(1, {PROGRESS!r})"],
            cwd=PLUGIN,
            capture_output=True,
        )
        self.assertEqual(run.returncode, 0)
        self.assertEqual(run.stdout, PROGRESS)

    def test_managed_failure_log_lifecycle(self):
        data = b"".join(f"INFO processing {index}\n".encode() for index in range(30))
        for payload, status, should_retain in [(data, 5, True), (data, 0, False), (b"unknown\n", 5, False)]:
            with self.subTest(status=status, keep=should_retain), tempfile.TemporaryDirectory() as tmp:
                script = f"import os; os.write(1,{payload!r}); raise SystemExit({status})"
                run = subprocess.run(
                    CLI + ["--format", "auto", "--keep-failure-log", "--", sys.executable, "-c", script],
                    env=os.environ | {"TMPDIR": tmp, "TEMP": tmp, "TMP": tmp},
                    capture_output=True,
                )
                self.assertEqual(run.returncode, status)
                logs = list(Path(tmp).glob("prune-*.log"))
                self.assertEqual(len(logs), int(should_retain))
                if should_retain:
                    self.assertIn(b"28 progress lines omitted", run.stdout)
                    self.assertIn(os.fsencode(logs[0].name), run.stderr)
                    self.assertEqual(logs[0].read_bytes(), payload)
                    self.assertEqual(S_IMODE(logs[0].stat().st_mode), 0o600)
                else:
                    self.assertEqual(run.stderr, b"")

    def test_missing_command(self):
        run = subprocess.run(CLI + ["--", "/missing/prune-example"], capture_output=True)
        self.assertEqual(run.returncode, 127)

    def test_stale_log_cleanup_removes_old_logs_and_keeps_fresh_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stale = root / "prune-stale.log"
            fresh = root / "prune-fresh.log"
            other = root / "other-old.log"
            target = root / "victim.txt"
            link = root / "prune-link.log"
            stale.write_bytes(b"old failure\n")
            fresh.write_bytes(b"recent failure\n")
            other.write_bytes(b"unrelated\n")
            target.write_bytes(b"keep me\n")
            old_time = time.time() - 100_000
            os.utime(stale, (old_time, old_time))
            os.utime(other, (old_time, old_time))
            os.utime(target, (old_time, old_time))
            if hasattr(os, "symlink"):
                os.symlink(target, link)
                try:
                    os.utime(link, (old_time, old_time), follow_symlinks=False)
                except (NotImplementedError, OSError):
                    pass

            data = b"".join(f"INFO processing {index}\n".encode() for index in range(20))
            script = f"import os; os.write(1, {data!r})"
            run = subprocess.run(
                CLI + ["--format", "auto", "--keep-failure-log", "--", sys.executable, "-c", script],
                env=os.environ | {"TMPDIR": tmp, "TEMP": tmp, "TMP": tmp},
                capture_output=True,
            )
            self.assertEqual(run.returncode, 0)
            self.assertEqual(run.stderr, b"")
            self.assertFalse(stale.exists())
            self.assertTrue(fresh.exists())
            self.assertTrue(other.exists())
            self.assertTrue(target.exists())
            self.assertEqual(target.read_bytes(), b"keep me\n")
            if hasattr(os, "symlink"):
                self.assertTrue(link.is_symlink())

    @unittest.skipUnless(shutil.which("git"), "git required for CLI integration")
    def test_cli_passes_command_context_for_git_status_short(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            for idx in range(20):
                folder = repo / ("src" if idx < 12 else "docs")
                folder.mkdir(exist_ok=True)
                (folder / f"item_{idx:02d}.txt").write_text("x\n")
            capture = Path(tmp) / "status.log"
            run = subprocess.run(
                CLI + ["--format", "auto", "--capture", capture, "--", "git", "-C", str(repo), "status", "--short", "-uall"],
                capture_output=True,
            )
            self.assertEqual(run.returncode, 0)
            self.assertEqual(run.stderr, b"")
            self.assertIn(b"[prune] 13 lines omitted (top dirs:", run.stdout)
            self.assertEqual(len(capture.read_bytes().splitlines()), 20)

    @unittest.skipUnless(shutil.which("node"), "node required for spec reporter integration")
    def test_cli_compacts_real_node_spec_output_and_keeps_failure_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_file = root / "sample.test.cjs"
            test_file.write_text(
                "const { test } = require('node:test');\n"
                "const assert = require('node:assert/strict');\n"
                "for (let i = 1; i <= 10; i++) test(`pass ${i}`, () => assert.equal(i, i));\n"
                "test('broken case', () => assert.equal(1, 2));\n"
            )
            run = subprocess.run(
                CLI + ["--format", "auto", "--keep-failure-log", "--", "node", "--test", str(test_file)],
                env=os.environ | {"TMPDIR": tmp, "TEMP": tmp, "TMP": tmp},
                capture_output=True,
            )
            self.assertEqual(run.returncode, 1)
            self.assertIn(b"[prune] 8 passing tests omitted", run.stdout)
            self.assertIn(b"broken case", run.stdout)
            self.assertIn(b"1 !== 2", run.stdout)
            logs = list(root.glob("prune-*.log"))
            self.assertEqual(len(logs), 1)
            self.assertIn(b"[prune] Original failure log: ", run.stderr)
            self.assertIn(b"pass 5", logs[0].read_bytes())


class FormatReducers(unittest.TestCase):
    def test_node_spec_happy_ansi_crlf_failures_and_incomplete(self):
        footer = (
            "ℹ tests 11\nℹ suites 1\nℹ pass 8\nℹ fail 1\n"
            "ℹ cancelled 0\nℹ skipped 1\nℹ todo 1\nℹ duration_ms 42.5\n"
        ).encode()
        failure_block = (
            "\n✖ failing tests:\n\ntest at price.test.cjs:12:3\n"
            "✖ discount calc (0.9ms)\n  AssertionError: 1 !== 2\n"
        ).encode()
        passes = b"".join(f"  \x1b[32m✔ case {i}\x1b[39m (0.{i}ms)\n".encode() for i in range(1, 7))
        diagnostic_pass = "  ✔ check warning handler (0.2ms)\n".encode()
        skip_line = "  ﹣ skipped case (0.1ms) # SKIP\n".encode()
        todo_line = "  ✔ pending case (0.1ms) # TODO\n".encode()
        fail_line = "  ✖ discount calc (0.9ms)\n".encode()
        header = "▶ pricing suite\n".encode()
        suite_close = "✖ pricing suite (5.2ms)\n".encode()
        data = header + passes + diagnostic_pass + fail_line + skip_line + todo_line + suite_close + footer + failure_block

        reduced = compact_node_spec(data)
        self.assertEqual(compact_auto(data), reduced)
        self.assertIn(b"[prune] 4 passing tests omitted\n", reduced)
        self.assertIn("  \x1b[32m✔ case 1\x1b[39m (0.1ms)\n".encode(), reduced)
        self.assertIn("  \x1b[32m✔ case 6\x1b[39m (0.6ms)\n".encode(), reduced)
        self.assertNotIn(b"case 3", reduced)
        for preserved in (header, diagnostic_pass, fail_line, skip_line, todo_line, suite_close, footer, failure_block):
            self.assertIn(preserved, reduced)

        crlf = data.replace(b"\n", b"\r\n")
        self.assertEqual(compact_node_spec(crlf), reduced.replace(b"\n", b"\r\n"))

        incomplete = header + passes + fail_line
        self.assertEqual(compact_node_spec(incomplete), incomplete)
        self.assertEqual(compact_auto(incomplete), incomplete)

    def test_pytest_happy_ansi_crlf_failures_and_incomplete(self):
        header = b"============================= test session starts ==============================\ncollected 12 items\n\n"
        passes_a = b"".join(
            f"tests/test_math.py::test_case_{i} \x1b[32mPASSED\x1b[0m [ {i*5:2d}%]\n".encode()
            for i in range(1, 7)
        )
        middle = (
            b"tests/test_math.py::test_case[warning] PASSED [ 35%]\n"
            b"tests/test_math.py::test_div FAILED [ 40%]\n"
            b"tests/test_math.py::test_skip SKIPPED (win32) [ 45%]\n"
            b"tests/test_math.py::test_xf XFAIL [ 50%]\n"
            b"tests/test_math.py::test_xp XPASS [ 55%]\n"
            b"tests/test_math.py::test_setup ERROR [ 60%]\n"
        )
        failures = (
            b"\n=================================== FAILURES ===================================\n"
            b"___________________________________ test_div ___________________________________\n"
            b"    def test_div():\n>       assert 1 == 2\nE       assert 1 == 2\n"
            b"=========================== warnings summary ===========================\n"
            b"deprecation note\n"
            b"========================= 1 failed, 7 passed, 1 skipped in 0.25s =========================\n"
        )
        data = header + passes_a + middle + failures

        reduced = compact_pytest(data)
        self.assertEqual(compact_auto(data), reduced)
        self.assertIn(b"[prune] 4 passing tests omitted\n", reduced)
        self.assertIn(b"test_case_1 \x1b[32mPASSED\x1b[0m", reduced)
        self.assertIn(b"test_case_6 \x1b[32mPASSED\x1b[0m", reduced)
        self.assertNotIn(b"test_case_3", reduced)
        for preserved in (header, middle, failures):
            self.assertIn(preserved, reduced)

        crlf = data.replace(b"\n", b"\r\n")
        self.assertEqual(compact_pytest(crlf), reduced.replace(b"\n", b"\r\n"))

        no_summary = header + passes_a
        self.assertEqual(compact_pytest(no_summary), no_summary)
        self.assertEqual(compact_auto(no_summary), no_summary)

    def test_jest_and_vitest_happy_ansi_crlf_and_incomplete(self):
        jest_passes = b"".join(
            f"\x1b[42m PASS \x1b[49m src/mod_{i}.test.ts\n".encode() for i in range(1, 7)
        )
        jest_fail = (
            b"FAIL src/checkout.test.ts\n"
            b"  \xe2\x97\x8f checkout > totals\n"
            b"    Expected: 100\n    Received: 99\n"
        )
        jest_footer = (
            b"\nTest Suites: 1 failed, 6 passed, 7 total\n"
            b"Tests:       1 failed, 18 passed, 19 total\n"
            b"Time:        1.23 s\n"
        )
        jest_data = jest_passes + jest_fail + jest_footer
        jest_reduced = compact_jest_vitest(jest_data)
        self.assertEqual(compact_auto(jest_data), jest_reduced)
        self.assertIn(b"[prune] 4 passing tests omitted\n", jest_reduced)
        self.assertIn(b"\x1b[42m PASS \x1b[49m src/mod_1.test.ts\n", jest_reduced)
        self.assertIn(b"\x1b[42m PASS \x1b[49m src/mod_6.test.ts\n", jest_reduced)
        self.assertNotIn(b"src/mod_3.test.ts", jest_reduced)
        self.assertIn(jest_fail, jest_reduced)
        self.assertIn(jest_footer, jest_reduced)
        self.assertEqual(compact_jest_vitest(jest_data.replace(b"\n", b"\r\n")), jest_reduced.replace(b"\n", b"\r\n"))
        self.assertEqual(compact_jest_vitest(jest_passes + jest_fail), jest_passes + jest_fail)

        vitest_passes = b"".join(
            f" \x1b[32m✓\x1b[39m src/unit_{i}.test.ts (3 tests) 4ms\n".encode() for i in range(1, 7)
        )
        vitest_fail = (
            " ❯ src/cart.test.ts (2 tests | 1 failed) 9ms\n"
            "   × calculates tax 3ms\n"
            "     → expected 9 to be 10\n"
        ).encode()
        vitest_footer = (
            b"\n Test Files  1 failed | 6 passed (7)\n"
            b"      Tests  1 failed | 19 passed (20)\n"
        )
        vitest_data = vitest_passes + vitest_fail + vitest_footer
        vitest_reduced = compact_jest_vitest(vitest_data)
        self.assertEqual(compact_auto(vitest_data), vitest_reduced)
        self.assertIn(b"[prune] 4 passing tests omitted\n", vitest_reduced)
        self.assertIn(b"unit_1.test.ts", vitest_reduced)
        self.assertIn(b"unit_6.test.ts", vitest_reduced)
        self.assertNotIn(b"unit_3.test.ts", vitest_reduced)
        self.assertIn(vitest_fail, vitest_reduced)
        self.assertIn(vitest_footer, vitest_reduced)

    def test_cargo_test_happy_ansi_crlf_failures_and_incomplete(self):
        header = b"running 9 tests\n"
        passes = b"".join(f"test math::case_{i} ... \x1b[32mok\x1b[0m\n".encode() for i in range(1, 7))
        middle = (
            b"test math::error ... ok\n"
            b"test math::slow ... ignored\n"
            b"test math::div ... FAILED\n"
        )
        footer = (
            b"\nfailures:\n\n---- math::div stdout ----\n"
            b"thread 'math::div' panicked at src/lib.rs:10:5:\nassertion failed\n"
            b"\nfailures:\n    math::div\n\n"
            b"test result: FAILED. 7 passed; 1 failed; 1 ignored; 0 measured; 0 filtered out; finished in 0.01s\n"
        )
        data = header + passes + middle + footer
        reduced = compact_cargo_test(data)
        self.assertEqual(compact_auto(data), reduced)
        self.assertIn(b"[prune] 4 passing tests omitted\n", reduced)
        self.assertIn(b"test math::case_1 ... \x1b[32mok\x1b[0m\n", reduced)
        self.assertIn(b"test math::case_6 ... \x1b[32mok\x1b[0m\n", reduced)
        self.assertNotIn(b"math::case_4", reduced)
        for preserved in (header, middle, footer):
            self.assertIn(preserved, reduced)
        self.assertEqual(compact_cargo_test(data.replace(b"\n", b"\r\n")), reduced.replace(b"\n", b"\r\n"))
        self.assertEqual(compact_cargo_test(header + passes), header + passes)

    def test_go_test_happy_logs_failures_ansi_crlf_and_incomplete(self):
        passes = b"".join(
            f"=== RUN   TestCase{i}\n\x1b[32m--- PASS: TestCase{i} (0.00s)\x1b[0m\n".encode()
            for i in range(1, 7)
        )
        logged = (
            b"=== RUN   TestWithLog\n"
            b"    math_test.go:18: computed 42\n"
            b"--- PASS: TestWithLog (0.00s)\n"
        )
        failed = (
            b"=== RUN   TestBroken\n"
            b"    math_test.go:25: got 1, want 2\n"
            b"--- FAIL: TestBroken (0.00s)\n"
            b"FAIL\n"
            b"FAIL\texample.com/math\t0.012s\n"
        )
        data = passes + logged + failed
        reduced = compact_go_test(data)
        self.assertEqual(compact_auto(data), reduced)
        self.assertIn(b"[prune] 4 passing tests omitted\n", reduced)
        self.assertIn(b"=== RUN   TestCase1\n\x1b[32m--- PASS: TestCase1 (0.00s)\x1b[0m\n", reduced)
        self.assertIn(b"=== RUN   TestCase6\n\x1b[32m--- PASS: TestCase6 (0.00s)\x1b[0m\n", reduced)
        self.assertNotIn(b"TestCase3", reduced)
        self.assertIn(logged, reduced)
        self.assertIn(failed, reduced)
        self.assertEqual(compact_go_test(data.replace(b"\n", b"\r\n")), reduced.replace(b"\n", b"\r\n"))

        panic_only = b"=== RUN   TestCrash\npanic: boom\ngoroutine 1 [running]:\n"
        self.assertEqual(compact_go_test(panic_only), panic_only)
        self.assertEqual(compact_auto(panic_only), panic_only)

    def test_git_status_long_and_short_and_conflict_preservation(self):
        header = (
            b"On branch main\n\n"
            b"Changes not staged for commit:\n"
            b'  (use "git add <file>..." to update what will be committed)\n'
        )
        modified = b"".join(
            f"\t\x1b[31mmodified:   {'src' if i < 12 else 'tests'}/file_{i:02d}.py\x1b[m\n".encode()
            for i in range(20)
        )
        unmerged = (
            b"\nUnmerged paths:\n"
            b'  (use "git add <file>..." to mark resolution)\n'
            + b"".join(f"\tboth modified:   src/conflict_{i:02d}.py\n".encode() for i in range(20))
        )
        long_data = header + modified + unmerged
        reduced = compact_git_status(long_data)
        self.assertEqual(compact_auto(long_data), reduced)
        self.assertIn(b"[prune] 13 lines omitted (top dirs: src: 7, tests: 6)\n", reduced)
        self.assertIn(b"file_00.py", reduced)
        self.assertIn(b"file_04.py", reduced)
        self.assertNotIn(b"file_05.py", reduced)
        self.assertNotIn(b"file_17.py", reduced)
        self.assertIn(b"file_18.py", reduced)
        self.assertIn(b"file_19.py", reduced)
        self.assertIn(unmerged, reduced)
        self.assertEqual(compact_git_status(long_data.replace(b"\n", b"\r\n")), reduced.replace(b"\n", b"\r\n"))

        short_15 = header + b"".join(f"\tmodified:   src/f_{i}.py\n".encode() for i in range(15))
        self.assertEqual(compact_git_status(short_15), short_15)

        porcelain = (
            b"## main...origin/main\n"
            + b"".join(f" M {'app' if i < 10 else 'lib'}/f_{i:02d}.py\n".encode() for i in range(18))
            + b"".join(f"{code} src/c_{idx}.py\n".encode() for idx, code in enumerate(
                ("UU", "AA", "DD", "AU", "UA", "DU", "UD") * 3
            ))
        )
        self.assertEqual(compact_git_status(porcelain), porcelain)
        self.assertEqual(compact_auto(porcelain), porcelain)
        short_reduced = compact_git_status(porcelain, is_git_status=True)
        self.assertEqual(compact_auto(porcelain, command=["git", "status", "--short"]), short_reduced)
        self.assertIn(b"[prune] 11 lines omitted (top dirs: lib: 6, app: 5)\n", short_reduced)
        for code in (b"UU ", b"AA ", b"DD ", b"AU ", b"UA ", b"DU ", b"UD "):
            self.assertEqual(short_reduced.count(code), 3)

    def test_git_diff_only_collapses_oversized_lockfiles_and_generated_bundles(self):
        source_a = (
            b"diff --git a/src/app.py b/src/app.py\n"
            b"index 1111111..2222222 100644\n"
            b"--- a/src/app.py\n+++ b/src/app.py\n@@ -1,5 +1,60 @@\n"
            + b"".join(f"+INFO processing {i}\n".encode() for i in range(55))
        )
        small_lock = (
            b"diff --git a/Cargo.lock b/Cargo.lock\n"
            + b"".join(f"+line {i}\n".encode() for i in range(40))
        )
        big_lock_header = b"\x1b[1mdiff --git a/web/package-lock.json b/web/package-lock.json\x1b[m\n"
        big_lock_body = b"".join(f"+  \"pkg_{i}\": \"1.0.{i}\",\n".encode() for i in range(45))
        big_bundle_header = b"diff --git a/dist/app.min.js b/dist/app.min.js\n"
        big_bundle_body = b"".join(f"+var x{i}={i};\n".encode() for i in range(50))
        source_b = (
            b"diff --git a/src/util.py b/src/util.py\n"
            b"--- a/src/util.py\n+++ b/src/util.py\n@@ -1 +1,2 @@\n x = 1\n+y = 2\n"
        )

        # Normal source-code diff (even with > 40 lines and INFO processing) is 100% verbatim.
        self.assertEqual(compact_git_diff(source_a), source_a)
        self.assertEqual(compact_auto(source_a), source_a)

        # Lockfile with <= 40 body lines stays verbatim.
        self.assertEqual(compact_git_diff(small_lock), small_lock)

        mixed = source_a + small_lock + big_lock_header + big_lock_body + big_bundle_header + big_bundle_body + source_b
        expected = (
            source_a
            + small_lock
            + big_lock_header
            + b"[prune] 45 diff lines omitted for generated/lock file\n"
            + big_bundle_header
            + b"[prune] 50 diff lines omitted for generated/lock file\n"
            + source_b
        )
        self.assertEqual(compact_git_diff(mixed), expected)
        self.assertEqual(compact_auto(mixed), expected)
        self.assertEqual(compact_git_diff(mixed.replace(b"\n", b"\r\n")), expected.replace(b"\n", b"\r\n"))

        # Check remaining lockfile/generated patterns.
        for name in (
            "pnpm-lock.yaml", "yarn.lock", "poetry.lock", "uv.lock",
            "composer.lock", "Gemfile.lock", "assets/site.min.css", "dist/app.js.map",
        ):
            with self.subTest(name=name):
                diff = f"diff --git a/{name} b/{name}\n".encode() + b"+line\n" * 41
                self.assertIn(b"[prune] 41 diff lines omitted for generated/lock file\n", compact_git_diff(diff))

    def test_interleaved_progress_and_auto_logs_mixed(self):
        lines = []
        for i in range(3200):
            lines.append(f"INFO checking shard {i + 1}\n".encode())
            if i % 241 == 10:
                lines.append(f"DEBUG cache miss invocation={i}\n".encode())
            if i == 300:
                lines.append(b"WARN storage/index.js:97 retry after invalid block\n")
            if i == 2750:
                lines.append(b"FAIL app/report.js:42 expected USD got BRL\n")
        lines.append(b"Total 4 failed 1\n")
        mixed = b"".join(lines)
        markers = (
            b"WARN storage/index.js:97 retry after invalid block\n",
            b"FAIL app/report.js:42 expected USD got BRL\n",
            b"Total 4 failed 1\n",
        )

        # Explicit prefix mode folds interleaved DEBUG lines into the progress run
        reduced_prefix = compact_progress(mixed, b"INFO checking ")
        self.assertEqual(len(reduced_prefix.splitlines()), 12)
        self.assertLess(len(reduced_prefix), 600)
        for marker in markers:
            self.assertIn(marker, reduced_prefix)
        self.assertIn(b"[prune] 299 progress lines and 2 debug lines omitted\n", reduced_prefix)
        self.assertIn(b"[prune] 2448 progress lines and 10 debug lines omitted\n", reduced_prefix)
        self.assertIn(b"[prune] 447 progress lines and 2 debug lines omitted\n", reduced_prefix)
        self.assertEqual(
            compact_progress(mixed.replace(b"\n", b"\r\n"), b"INFO checking "),
            reduced_prefix.replace(b"\n", b"\r\n"),
        )

        # Short prefix run (< 4) flushes buffered lines verbatim including interleaved DEBUG
        short_interleaved = (
            b"INFO checking shard 1\n"
            b"\x1b[2mDEBUG cache miss 1\x1b[0m\n"
            b"INFO checking shard 2\n"
            b"TRACE step 2\n"
            b"INFO checking shard 3\n"
            b"WARN stop\n"
        )
        self.assertEqual(compact_progress(short_interleaved, b"INFO checking "), short_interleaved)

        # Diagnostic DEBUG line breaks the run and stays verbatim
        diag_debug = (
            b"".join(f"INFO checking shard {i}\n".encode() for i in range(6))
            + b"DEBUG error reading cache\n"
            + b"".join(f"INFO checking shard {i}\n".encode() for i in range(6, 12))
        )
        reduced_diag = compact_progress(diag_debug, b"INFO checking ")
        self.assertIn(b"DEBUG error reading cache\n", reduced_diag)
        self.assertEqual(reduced_diag.count(b"[prune] 4 progress lines omitted\n"), 2)

        # Auto mode reduces explicit multi-level INFO + DEBUG/TRACE streams
        reduced_auto = compact_auto(mixed)
        self.assertEqual(reduced_auto, compact_interleaved_logs(mixed))
        self.assertEqual(len(reduced_auto.splitlines()), 12)
        self.assertLess(len(reduced_auto), 600)
        for marker in markers:
            self.assertIn(marker, reduced_auto)
        self.assertIn(b"[prune] 301 log lines omitted\n", reduced_auto)
        self.assertIn(b"[prune] 2458 log lines omitted\n", reduced_auto)
        self.assertIn(b"[prune] 449 log lines omitted\n", reduced_auto)
        self.assertEqual(
            compact_interleaved_logs(mixed.replace(b"\n", b"\r\n")),
            reduced_auto.replace(b"\n", b"\r\n"),
        )

        # Guardrails: < 40 lines or single-level INFO logs stay untouched
        too_short = b"".join(f"INFO step {i}\n".encode() for i in range(30)) + b"DEBUG detail\n"
        self.assertEqual(compact_interleaved_logs(too_short), too_short)
        self.assertEqual(compact_auto(too_short), too_short)

    def test_cr_progress_collapses_bare_cr_and_preserves_crlf(self):
        bar = b"Downloading 10%\rDownloading 40%\rDownloading 70%\rDownloading 100%\nDone\n"
        reduced = compact_cr_progress(bar)
        self.assertEqual(reduced, b"Downloading 100%\nDone\n")
        self.assertEqual(compact_auto(bar), reduced)

        # CRLF endings on normal lines remain untouched byte-for-byte
        crlf_normal = b"line one\r\nline two\r\nline three\r\nline four\r\n"
        self.assertIs(compact_cr_progress(crlf_normal), crlf_normal)
        self.assertEqual(compact_auto(crlf_normal), crlf_normal)

        # Bare CR line ending in CRLF preserves the trailing CRLF
        bar_crlf = b"\x1b[2K25%\r\x1b[2K50%\r\x1b[2K75%\r\x1b[2K100%\r\n"
        self.assertEqual(compact_cr_progress(bar_crlf), b"\x1b[2K100%\r\n")

        # Fewer than 4 segments or diagnostic segment stays untouched
        short_bar = b"33%\r66%\r100%\n"
        self.assertIs(compact_cr_progress(short_bar), short_bar)
        warn_bar = b"10%\rWARN slow mirror\r70%\r100%\n"
        self.assertIs(compact_cr_progress(warn_bar), warn_bar)

    def test_build_output_vite_webpack_and_docker(self):
        # Vite asset table
        vite_header = b"vite v5.4.10 building for production...\n\xe2\x9c\x93 412 modules transformed.\n"
        vite_assets = b"".join(
            f"dist/assets/chunk-{i:03d}.js   12.{i:02d} kB │ gzip:  4.{i:02d} kB\n".encode()
            for i in range(20)
        )
        vite_warn = b"(!) Some chunks are larger than 500 kB after minification. WARNING\n"
        vite_footer = "\x1b[32m✓ built in 2.41s\x1b[39m\n".encode()
        vite = vite_header + vite_assets + vite_warn + vite_footer
        vite_reduced = compact_build_output(vite)
        self.assertEqual(compact_auto(vite), vite_reduced)
        self.assertIn(b"[prune] 14 build lines omitted\n", vite_reduced)
        self.assertIn(b"chunk-000.js", vite_reduced)
        self.assertIn(b"chunk-003.js", vite_reduced)
        self.assertNotIn(b"chunk-010.js", vite_reduced)
        self.assertIn(b"chunk-018.js", vite_reduced)
        self.assertIn(b"chunk-019.js", vite_reduced)
        self.assertIn(vite_warn, vite_reduced)
        self.assertIn(vite_footer, vite_reduced)
        self.assertEqual(compact_build_output(vite.replace(b"\n", b"\r\n")), vite_reduced.replace(b"\n", b"\r\n"))

        short_vite = vite_header + b"".join(
            f"dist/assets/chunk-{i:03d}.js   12.00 kB │ gzip: 4.00 kB\n".encode() for i in range(15)
        )
        self.assertEqual(compact_build_output(short_vite), short_vite)

        # Webpack asset table
        webpack = (
            b"".join(f"asset chunk-{i:03d}.js 14.2 KiB [emitted] [immutable]\n".encode() for i in range(18))
            + b"webpack 5.95.0 compiled successfully in 1200 ms\n"
        )
        wp_reduced = compact_build_output(webpack)
        self.assertEqual(compact_auto(webpack), wp_reduced)
        self.assertIn(b"[prune] 12 build lines omitted\n", wp_reduced)
        self.assertIn(b"webpack 5.95.0 compiled successfully", wp_reduced)

        # Docker BuildKit cached steps + failure preserved verbatim
        bk_cached = b"".join(
            f"#{i} [{i}/12] COPY step_{i}.txt .\n#{i} CACHED\n".encode() for i in range(1, 10)
        )
        bk_fail = (
            b"#10 [10/12] RUN npm ci\n"
            b"#10 1.42 npm ERR! code E404\n"
            b"#10 ERROR: process \"/bin/sh -c npm ci\" did not complete successfully: exit code: 1\n"
            b"------\n"
            b"ERROR: failed to solve: exit code: 1\n"
        )
        bk_data = bk_cached + bk_fail
        bk_reduced = compact_build_output(bk_data)
        self.assertEqual(compact_auto(bk_data), bk_reduced)
        self.assertIn(b"[prune] 15 build lines omitted\n", bk_reduced)
        self.assertIn(b"#1 [1/12] COPY step_1.txt .\n", bk_reduced)
        self.assertIn(b"#9 CACHED\n", bk_reduced)
        self.assertNotIn(b"step_5.txt", bk_reduced)
        self.assertIn(bk_fail, bk_reduced)
        self.assertEqual(compact_build_output(bk_data.replace(b"\n", b"\r\n")), bk_reduced.replace(b"\n", b"\r\n"))

        # Classic Docker build with cached steps + failure preserved
        classic = (
            b"".join(
                f"Step {i}/8 : RUN echo {i}\n ---> Using cache\n ---> {i:012x}\n".encode()
                for i in range(1, 6)
            )
            + b"Step 6/8 : RUN npm test\n ---> Running in abcdef123456\nFAIL tests/app.test.js\n"
        )
        classic_reduced = compact_build_output(classic)
        self.assertEqual(compact_auto(classic), classic_reduced)
        self.assertIn(b"[prune] 12 build lines omitted\n", classic_reduced)
        self.assertIn(b"Step 6/8 : RUN npm test\n ---> Running in abcdef123456\nFAIL tests/app.test.js\n", classic_reduced)

    def test_linter_tsc_and_eslint(self):
        # TypeScript: repeated TS2322 (>= 12) deduplicated, rare TS2304 & summary preserved verbatim
        tsc_lines = []
        for i in range(1, 19):
            if i == 9:
                tsc_lines.append(b"src/auth.ts(14,5): error TS2304: Cannot find name 'verifyToken'.\n")
            tsc_lines.append(
                f"src/mod_{i:02d}.ts({i},10): error TS2322: Type 'string' is not assignable to type 'number'.\n".encode()
            )
        tsc_lines.append(b"\nFound 19 errors in 19 files.\n")
        tsc_data = b"".join(tsc_lines)

        tsc_reduced = compact_linter(tsc_data)
        self.assertEqual(compact_auto(tsc_data), tsc_reduced)
        self.assertIn(b"[prune] 11 additional TS2322 errors omitted\n", tsc_reduced)
        self.assertEqual(tsc_reduced.count(b"additional TS2322 errors omitted"), 1)
        for kept in (b"mod_01.ts", b"mod_05.ts", b"mod_17.ts", b"mod_18.ts", b"TS2304", b"Found 19 errors in 19 files."):
            self.assertIn(kept, tsc_reduced)
        self.assertNotIn(b"mod_10.ts", tsc_reduced)
        self.assertEqual(compact_linter(tsc_data.replace(b"\n", b"\r\n")), tsc_reduced.replace(b"\n", b"\r\n"))

        # ANSI pretty tsc format also supported; < 12 occurrences stay untouched
        tsc_pretty = b"".join(
            f"\x1b[96msrc/f_{i}.ts\x1b[0m:\x1b[93m{i}\x1b[0m:2 - \x1b[91merror\x1b[0m \x1b[90mTS7006:\x1b[0m Parameter implicitly has 'any'.\n".encode()
            for i in range(1, 14)
        )
        self.assertIn(b"[prune] 6 additional TS7006 errors omitted\n", compact_linter(tsc_pretty))
        tsc_small = b"".join(
            f"src/f_{i}.ts({i},1): error TS2322: bad type.\n".encode() for i in range(1, 12)
        )
        self.assertEqual(compact_linter(tsc_small), tsc_small)

        # ESLint: contiguous >= 8 warnings collapsed; errors, file headers, and summary stay verbatim
        eslint_a = (
            b"/repo/src/utils.ts\n"
            + b"".join(
                f"  {i}:10  \x1b[33mwarning\x1b[39m  'v{i}' is unused  no-unused-vars\n".encode()
                for i in range(1, 13)
            )
            + b"\n"
        )
        eslint_b = (
            b"/repo/src/billing.ts\n"
            b"   4:2   \x1b[31merror\x1b[39m    'total' is not defined  no-undef\n"
            b"   9:5   \x1b[31merror\x1b[39m    Unsafe return  no-unsafe-return\n"
            + b"".join(
                f"  {20 + i}:3  warning  Unexpected console  no-console\n".encode() for i in range(1, 10)
            )
            + b"\n\xe2\x9c\x96 23 problems (2 errors, 21 warnings)\n"
        )
        eslint_data = eslint_a + eslint_b
        eslint_reduced = compact_linter(eslint_data)
        self.assertEqual(compact_auto(eslint_data), eslint_reduced)
        self.assertIn(b"[prune] 8 lint warning lines omitted\n", eslint_reduced)
        self.assertIn(b"[prune] 5 lint warning lines omitted\n", eslint_reduced)
        for preserved in (
            b"/repo/src/utils.ts\n",
            b"/repo/src/billing.ts\n",
            b"   4:2   \x1b[31merror\x1b[39m    'total' is not defined  no-undef\n",
            b"   9:5   \x1b[31merror\x1b[39m    Unsafe return  no-unsafe-return\n",
            b"\xe2\x9c\x96 23 problems (2 errors, 21 warnings)\n",
        ):
            self.assertIn(preserved, eslint_reduced)
        self.assertNotIn(b"'v7' is unused", eslint_reduced)
        self.assertEqual(compact_linter(eslint_data.replace(b"\n", b"\r\n")), eslint_reduced.replace(b"\n", b"\r\n"))

        # ESLint without summary footer stays untouched (fail-closed)
        self.assertEqual(compact_linter(eslint_a), eslint_a)

    def test_cleanup_stale_logs_swallows_errors_silently(self):
        with tempfile.TemporaryDirectory() as tmp:
            stale = Path(tmp) / "prune-old.log"
            stale.write_bytes(b"old")
            old_time = time.time() - 90_000
            os.utime(stale, (old_time, old_time))
            prev = tempfile.tempdir
            try:
                tempfile.tempdir = tmp
                prune_cli.cleanup_stale_logs(max_age_seconds=86400)
                self.assertFalse(stale.exists())
                tempfile.tempdir = str(Path(tmp) / "nonexistent-dir")
                prune_cli.cleanup_stale_logs(max_age_seconds=86400)
            finally:
                tempfile.tempdir = prev


class InspectAndStats(unittest.TestCase):
    def test_inspect_summary_short_and_long_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            short_log = root / "short.log"
            short_log.write_bytes(b"".join(f"row {i}\n".encode() for i in range(1, 26)))
            run_short = subprocess.run(CLI + ["--inspect", short_log], capture_output=True, text=True)
            self.assertEqual(run_short.returncode, 0)
            self.assertEqual(run_short.stderr, "")
            self.assertIn("short.log: 25 lines,", run_short.stdout)
            self.assertIn("1: row 1\n", run_short.stdout)
            self.assertIn("25: row 25\n", run_short.stdout)
            self.assertNotIn("lines omitted", run_short.stdout)

            long_log = root / "long.log"
            long_log.write_bytes(b"".join(f"line-{i}\n".encode() for i in range(1, 61)))
            run_long = subprocess.run(CLI + ["--inspect", long_log], capture_output=True, text=True)
            self.assertEqual(run_long.returncode, 0)
            self.assertEqual(run_long.stderr, "")
            self.assertIn("long.log: 60 lines,", run_long.stdout)
            self.assertIn("20: line-20\n", run_long.stdout)
            self.assertNotIn("21: line-21\n", run_long.stdout)
            self.assertIn("[prune] ... (20 lines omitted) ...", run_long.stdout)
            self.assertIn("41: line-41\n", run_long.stdout)
            self.assertIn("60: line-60\n", run_long.stdout)

    def test_inspect_lines_match_context_regex_cap_and_binary_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "run.log"
            lines = [f"INFO step {i}\n".encode() for i in range(1, 31)]
            lines[9] = b"ERROR payment timeout \xff\xfe code=504\n"
            lines[11] = b"error retry failed code=503\n"
            lines[24] = b"FATAL crash at worker 7\n"
            log.write_bytes(b"".join(lines))

            # Explicit inclusive range, open start, open end
            r1 = subprocess.run(CLI + ["--inspect", log, "--lines", "10:12"], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0)
            self.assertEqual(r1.stderr, "")
            self.assertEqual(len(r1.stdout.splitlines()), 3)
            self.assertTrue(r1.stdout.splitlines()[0].startswith("10: ERROR payment timeout "))
            self.assertIn("\ufffd", r1.stdout.splitlines()[0])
            self.assertEqual(r1.stdout.splitlines()[2], "12: error retry failed code=503")

            r2 = subprocess.run(CLI + ["--inspect", log, "--lines", ":3"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0)
            self.assertEqual(r2.stdout.splitlines(), ["1: INFO step 1", "2: INFO step 2", "3: INFO step 3"])

            r3 = subprocess.run(CLI + ["--inspect", log, "--lines", "29:"], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0)
            self.assertEqual(r3.stdout.splitlines(), ["29: INFO step 29", "30: INFO step 30"])

            # Case-insensitive match + context with deduplicated overlap
            m1 = subprocess.run(
                CLI + ["--inspect", log, "--match", "error", "--context", "2"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(m1.returncode, 0)
            self.assertEqual(m1.stderr, "")
            out_lines = m1.stdout.splitlines()
            self.assertEqual([line.split(":", 1)[0] for line in out_lines], ["8", "9", "10", "11", "12", "13", "14"])

            # Regex search with context 0
            m2 = subprocess.run(
                CLI + ["--inspect", log, "--match", r"code=50\d|worker \d+", "--regex", "--context", "0"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(m2.returncode, 0)
            self.assertEqual([line.split(":", 1)[0] for line in m2.stdout.splitlines()], ["10", "12", "25"])

            # Output cap + truncation footer
            capped = subprocess.run(
                CLI + ["--inspect", log, "--lines", "1:30", "--max-lines", "5"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(capped.returncode, 0)
            self.assertEqual(capped.stderr, "")
            cap_lines = capped.stdout.splitlines()
            self.assertEqual(len(cap_lines), 6)
            self.assertEqual(cap_lines[-1], "[prune] output capped at 5 lines (total lines: 30)")

    def test_inspect_rejects_symlinks_directories_missing_and_bad_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / "real.log"
            real.write_text("hello\n")
            link = root / "link.log"
            if hasattr(os, "symlink"):
                os.symlink(real, link)
                sym = subprocess.run(CLI + ["--inspect", link], capture_output=True)
                self.assertEqual(sym.returncode, 126)
                self.assertEqual(sym.stdout, b"")

            directory = subprocess.run(CLI + ["--inspect", root], capture_output=True)
            self.assertEqual(directory.returncode, 126)

            if hasattr(os, "mkfifo"):
                fifo = root / "pipe.log"
                os.mkfifo(fifo)
                fifo_run = subprocess.run(CLI + ["--inspect", fifo], capture_output=True, timeout=5)
                self.assertEqual(fifo_run.returncode, 126)

            missing = subprocess.run(CLI + ["--inspect", root / "missing.log"], capture_output=True)
            self.assertEqual(missing.returncode, 127)

            bad_cases = (
                ["--match", "err", "--", sys.executable, "-c", "pass"],
                ["--lines", "1:5"],
                ["--context", "2"],
                ["--inspect", real, "--regex"],
                ["--inspect", real, "--match", "[invalid", "--regex"],
                ["--inspect", real, "--lines", "0:5"],
                ["--inspect", real, "--lines", "10:5"],
                ["--inspect", real, "--lines", "bad"],
                ["--inspect", real, "--", sys.executable, "-c", "pass"],
                ["--inspect", real, "--capture", root / "cap.log"],
                ["--inspect", real, "--keep-failure-log"],
                ["--inspect", real, "--format", "auto"],
                ["--inspect", real, "--stats"],
            )
            for args in bad_cases:
                with self.subTest(args=args):
                    bad = subprocess.run(CLI + args, capture_output=True)
                    self.assertEqual(bad.returncode, 2)
                    self.assertEqual(bad.stdout, b"")

    def test_stats_opt_in_recording_reporting_reset_and_silent_errors(self):
        payload = numbered_progress(b"INFO processing ", 0, 30)
        script = f"import os; os.write(1, {payload!r})"
        base_env = {k: v for k, v in os.environ.items() if k not in ("PRUNE_STATS", "PRUNE_STATS_PATH")}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            xdg = root / "xdg"
            default_stats = xdg / "prune" / "stats.jsonl"

            # Disabled by default: zero writes anywhere
            disabled_run = subprocess.run(
                CLI + ["--progress-prefix", "INFO processing ", "--", sys.executable, "-c", script],
                env=base_env | {"XDG_DATA_HOME": str(xdg)},
                capture_output=True,
            )
            self.assertEqual(disabled_run.returncode, 0)
            self.assertEqual(disabled_run.stderr, b"")
            self.assertFalse(default_stats.exists())

            # Opt-in via PRUNE_STATS=1 + XDG_DATA_HOME
            enabled_env = base_env | {"PRUNE_STATS": "1", "XDG_DATA_HOME": str(xdg)}
            run1 = subprocess.run(
                CLI + ["--progress-prefix", "INFO processing ", "--", sys.executable, "-c", script],
                env=enabled_env,
                capture_output=True,
            )
            self.assertEqual(run1.returncode, 0)
            self.assertEqual(run1.stderr, b"")
            self.assertTrue(default_stats.is_file())
            self.assertEqual(S_IMODE(default_stats.stat().st_mode), 0o600)
            self.assertEqual(S_IMODE(default_stats.parent.stat().st_mode), 0o700)

            # Second run with no compaction
            run2 = subprocess.run(
                CLI + ["--", sys.executable, "-c", "print('plain output')"],
                env=enabled_env,
                capture_output=True,
            )
            self.assertEqual(run2.returncode, 0)
            self.assertEqual(run2.stderr, b"")

            # Verify JSONL stores only metadata (no raw output, no file paths, no args)
            raw_lines = default_stats.read_text().splitlines()
            self.assertEqual(len(raw_lines), 2)
            for raw_line in raw_lines:
                entry = json.loads(raw_line)
                self.assertEqual(set(entry.keys()), {"ts", "tool", "raw_bytes", "out_bytes", "shortened", "status"})
                self.assertNotIn("INFO processing", raw_line)
                self.assertNotIn("plain output", raw_line)

            # --stats-json and --stats
            stats_json = subprocess.run(CLI + ["--stats-json"], env=enabled_env, capture_output=True, text=True)
            self.assertEqual(stats_json.returncode, 0)
            self.assertEqual(stats_json.stderr, "")
            summary = json.loads(stats_json.stdout)
            self.assertEqual(summary["runs"], 2)
            self.assertEqual(summary["compacted_runs"], 1)
            self.assertGreater(summary["saved_bytes"], 0)
            self.assertEqual(summary["estimated_tokens_saved"], summary["saved_bytes"] // 4)
            self.assertIn("python", summary["tools"])

            stats_text = subprocess.run(CLI + ["--stats"], env=enabled_env, capture_output=True, text=True)
            self.assertEqual(stats_text.returncode, 0)
            self.assertEqual(stats_text.stderr, "")
            self.assertIn("PRUNE local stats (offline)", stats_text.stdout)
            self.assertIn("2 (1 compacted)", stats_text.stdout)
            self.assertIn("python", stats_text.stdout)

            # --stats-reset removes the file
            reset = subprocess.run(CLI + ["--stats-reset"], env=enabled_env, capture_output=True, text=True)
            self.assertEqual(reset.returncode, 0)
            self.assertEqual(reset.stderr, "")
            self.assertFalse(default_stats.exists())

            empty_json = subprocess.run(CLI + ["--stats-json"], env=enabled_env, capture_output=True, text=True)
            self.assertEqual(empty_json.returncode, 0)
            self.assertEqual(json.loads(empty_json.stdout)["runs"], 0)

            # Silent failure on unwritable stats path (e.g. parent is a regular file)
            blocker = root / "not-a-dir"
            blocker.write_text("file\n")
            broken_stats_path = blocker / "stats.jsonl"
            silent_run = subprocess.run(
                CLI + ["--progress-prefix", "INFO processing ", "--", sys.executable, "-c", script],
                env=base_env | {"PRUNE_STATS_PATH": str(broken_stats_path)},
                capture_output=True,
            )
            self.assertEqual(silent_run.returncode, 0)
            self.assertEqual(silent_run.stderr, b"")
            self.assertIn(b"28 progress lines omitted", silent_run.stdout)

            # Symlink safety for stats recording, reading, and reset
            if hasattr(os, "symlink"):
                victim = root / "victim.txt"
                victim.write_text("untouched\n")
                sym_stats = root / "stats-link.jsonl"
                os.symlink(victim, sym_stats)
                sym_env = base_env | {"PRUNE_STATS_PATH": str(sym_stats)}
                sym_run = subprocess.run(
                    CLI + ["--progress-prefix", "INFO processing ", "--", sys.executable, "-c", script],
                    env=sym_env,
                    capture_output=True,
                )
                self.assertEqual(sym_run.returncode, 0)
                self.assertEqual(sym_run.stderr, b"")
                self.assertEqual(victim.read_text(), "untouched\n")

                sym_read = subprocess.run(CLI + ["--stats"], env=sym_env, capture_output=True)
                self.assertEqual(sym_read.returncode, 126)

                sym_reset = subprocess.run(CLI + ["--stats-reset"], env=sym_env, capture_output=True)
                self.assertEqual(sym_reset.returncode, 126)
                self.assertTrue(sym_stats.is_symlink())
                self.assertEqual(victim.read_text(), "untouched\n")

    def test_security_redos_linear_time_formats(self):
        n = 8000
        cases = (
            ("PYTEST_PASS_colons", PYTEST_PASS.match, b"a::" * (n // 2) + b"!"),
            ("PYTEST_PASS_spaces", PYTEST_PASS.match, b"a::" + b"a " * (n // 2) + b"!"),
            ("GO_RUN_LINE", GO_RUN_LINE.match, b"=== RUN   " + b"a" + b" " * n + b"!"),
            ("GO_PASS_LINE", GO_PASS_LINE.match, b"--- PASS: " + b"a " * (n // 2) + b"!"),
            ("VITE_MARKER", VITE_MARKER.search, b"9" * n + b"!"),
        )
        for label, fn, payload in cases:
            with self.subTest(case=label):
                t0 = time.monotonic()
                fn(payload)
                elapsed = time.monotonic() - t0
                self.assertLess(elapsed, 0.1, f"{label} took {elapsed:.3f}s (expected < 0.1s)")

    def test_security_inspect_regex_length_cap_and_bounded_line_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "huge.log"
            # Write a 1.5 MiB single line without newline followed by a second line
            log.write_bytes(b"A" * (1536 * 1024) + b"\nsecond-line\n")

            # Oversized regex (>512 chars) rejected cleanly with exit code 2
            too_long = "a" * 513
            res = subprocess.run(
                CLI + ["--inspect", log, "--match", too_long, "--regex"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 2)
            self.assertIn("512", res.stderr)

            # Bounded line reader preserves exact line count and finds line 2 cleanly
            found = subprocess.run(
                CLI + ["--inspect", log, "--match", "second-line", "--context", "0"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(found.returncode, 0)
            self.assertEqual(found.stdout.strip(), "2: second-line")


if __name__ == "__main__":
    unittest.main()
