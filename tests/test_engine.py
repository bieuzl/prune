"""Exercise the CLI with real subprocesses and the reducers with exact byte comparisons."""

import os
from pathlib import Path
from stat import S_IMODE
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "prune-engine"
sys.path.insert(0, str(PLUGIN))
from engine.reduce import compact_auto, compact_progress, compact_tap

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


if __name__ == "__main__":
    unittest.main()
