"""Verify multi-agent installer (scripts/install.py and scripts/install.sh) and packaged ZIP install."""

import json
import os
from pathlib import Path
import shlex
import stat
import subprocess as sp
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
INSTALL_PY = SCRIPTS / "install.py"
INSTALL_SH = SCRIPTS / "install.sh"
PACKAGE_PY = SCRIPTS / "package_engine.py"
ROOT_SKILL = ROOT / "SKILL.md"
PLUGIN_SKILL = ROOT / "plugins" / "prune-engine" / "skills" / "prune-engine" / "SKILL.md"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import configure_auto
import install as install_mod
import package_engine


def run_install(*args, cwd=None):
    return sp.run(
        [sys.executable, "-B", str(INSTALL_PY), *map(str, args)],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def extract_zip_with_modes(zip_path: Path, dest: Path) -> None:
    with ZipFile(zip_path) as archive:
        assert archive.testzip() is None
        for info in archive.infolist():
            target = dest / info.filename
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(info))
            mode = (info.external_attr >> 16) & 0o777
            if mode:
                os.chmod(target, mode)


class InstallerTests(unittest.TestCase):
    def test_single_agent_installs_and_idempotency(self):
        expected_skill = ROOT_SKILL.read_bytes()
        cases = (
            ("codex", Path(".agents/skills/prune/SKILL.md"), Path(".codex/hooks.json")),
            ("claude", Path(".claude/skills/prune/SKILL.md"), Path(".claude/settings.json")),
            ("gemini", Path(".gemini/skills/prune/SKILL.md"), Path(".gemini/settings.json")),
            ("opencode", Path(".agents/skills/prune/SKILL.md"), Path(".opencode/plugins/prune.js")),
            ("antigravity", Path(".agents/skills/prune/SKILL.md"), Path(".agents/hooks.json")),
        )
        for agent, skill_rel, hook_rel in cases:
            with self.subTest(agent=agent), tempfile.TemporaryDirectory() as tmp:
                project = Path(tmp)
                first = run_install(project, "--agent", agent)
                self.assertEqual(first.returncode, 0, first.stderr)
                skill_path = project / skill_rel
                hook_path = project / hook_rel
                self.assertTrue(skill_path.is_file())
                self.assertTrue(hook_path.is_file())
                self.assertEqual(skill_path.read_bytes(), expected_skill)
                self.assertEqual(hook_path.read_text(encoding="utf-8"), configure_auto.render(agent))
                self.assertIn("installed:", first.stdout)
                self.assertIn("PRUNE_STATS=1", first.stdout)

                # Idempotent re-run
                second = run_install(project, "--agent", agent)
                self.assertEqual(second.returncode, 0, second.stderr)
                self.assertEqual(second.stdout.count("unchanged:"), 2)
                self.assertNotIn("installed:", second.stdout)

    def test_default_cwd_and_default_codex_agent(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            result = run_install(cwd=project)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((project / ".agents/skills/prune/SKILL.md").is_file())
            self.assertTrue((project / ".codex/hooks.json").is_file())
            self.assertIn("/hooks", result.stdout)

    def test_agent_all_deduplicates_shared_agents_skill(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            result = run_install(project, "--agent", "all")
            self.assertEqual(result.returncode, 0, result.stderr)

            expected_files = [
                Path(".agents/skills/prune/SKILL.md"),
                Path(".claude/skills/prune/SKILL.md"),
                Path(".gemini/skills/prune/SKILL.md"),
                Path(".codex/hooks.json"),
                Path(".claude/settings.json"),
                Path(".gemini/settings.json"),
                Path(".opencode/plugins/prune.js"),
                Path(".agents/hooks.json"),
            ]
            for rel in expected_files:
                self.assertTrue((project / rel).is_file(), f"Missing {rel}")

            # .agents/skills/prune/SKILL.md must be installed only once (8 total, not 10)
            installed_lines = [line for line in result.stdout.splitlines() if line.startswith("installed: ")]
            self.assertEqual(len(installed_lines), 8)
            shared_lines = [line for line in installed_lines if line.endswith(".agents/skills/prune/SKILL.md")]
            self.assertEqual(len(shared_lines), 1)

            # Re-run is completely idempotent
            rerun = run_install(project, "--agent", "all")
            self.assertEqual(rerun.returncode, 0, rerun.stderr)
            unchanged_lines = [line for line in rerun.stdout.splitlines() if line.startswith("unchanged: ")]
            self.assertEqual(len(unchanged_lines), 8)

    def test_skill_only_and_hook_only_and_mutual_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            both = run_install(project, "--skill-only", "--hook-only")
            self.assertEqual(both.returncode, 2)

            skill_res = run_install(project, "--agent", "claude", "--skill-only")
            self.assertEqual(skill_res.returncode, 0, skill_res.stderr)
            self.assertTrue((project / ".claude/skills/prune/SKILL.md").is_file())
            self.assertFalse((project / ".claude/settings.json").exists())

            hook_res = run_install(project, "--agent", "claude", "--hook-only")
            self.assertEqual(hook_res.returncode, 0, hook_res.stderr)
            self.assertTrue((project / ".claude/settings.json").is_file())

    def test_dry_run_makes_zero_writes_for_install_and_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            dry_install = run_install(project, "--agent", "all", "--dry-run")
            self.assertEqual(dry_install.returncode, 0, dry_install.stderr)
            self.assertEqual(dry_install.stdout.count("would install:"), 8)
            self.assertEqual(list(project.iterdir()), [])

            # Real install
            self.assertEqual(run_install(project, "--agent", "codex").returncode, 0)
            # Dry-run re-run shows unchanged
            dry_unchanged = run_install(project, "--agent", "codex", "--dry-run")
            self.assertEqual(dry_unchanged.returncode, 0, dry_unchanged.stderr)
            self.assertEqual(dry_unchanged.stdout.count("unchanged:"), 2)

            # Customize hook, leave skill unmodified, check dry-run uninstall
            hook_path = project / ".codex/hooks.json"
            hook_path.write_text('{"custom": true}\n', encoding="utf-8")
            dry_uninstall = run_install(project, "--agent", "all", "--uninstall", "--dry-run")
            self.assertEqual(dry_uninstall.returncode, 0, dry_uninstall.stderr)
            self.assertIn("would remove:", dry_uninstall.stdout)
            self.assertIn("customized (skip):", dry_uninstall.stdout)
            self.assertIn("missing:", dry_uninstall.stdout)
            # Verify nothing was removed during dry-run
            self.assertTrue((project / ".agents/skills/prune/SKILL.md").is_file())
            self.assertEqual(hook_path.read_text(encoding="utf-8"), '{"custom": true}\n')

    def test_refuses_differing_existing_file_atomically_without_partial_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            gemini_settings = project / ".gemini/settings.json"
            gemini_settings.parent.mkdir(parents=True)
            original_user_cfg = '{"theme": "dark"}\n'
            gemini_settings.write_text(original_user_cfg, encoding="utf-8")

            # Dry-run reports conflict and returns non-zero
            dry_conflict = run_install(project, "--agent", "all", "--dry-run")
            self.assertEqual(dry_conflict.returncode, 1)
            self.assertIn("conflict:", dry_conflict.stdout)
            self.assertIn("configure_auto.py --agent gemini --print", dry_conflict.stderr)

            # Real install aborts atomically: zero new files or dirs created!
            conflict = run_install(project, "--agent", "all")
            self.assertEqual(conflict.returncode, 1)
            self.assertIn("configure_auto.py --agent gemini --print", conflict.stderr)
            self.assertEqual(gemini_settings.read_text(encoding="utf-8"), original_user_cfg)
            self.assertEqual(sorted(p.name for p in project.iterdir()), [".gemini"])
            self.assertFalse((project / ".agents").exists())
            self.assertFalse((project / ".codex").exists())
            self.assertFalse((project / ".claude").exists())
            self.assertFalse((project / ".opencode").exists())

    def test_refuses_symlinks_on_target_parent_and_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root / "outside.txt"
            outside.write_text("keep-safe", encoding="utf-8")
            outside_dir = root / "outside_dir"
            outside_dir.mkdir()

            # 1. Symlink target file (install and uninstall)
            proj1 = root / "proj1"
            proj1.mkdir()
            (proj1 / ".codex").mkdir()
            (proj1 / ".codex/hooks.json").symlink_to(outside)

            res1 = run_install(proj1, "--agent", "codex")
            self.assertEqual(res1.returncode, 1)
            self.assertIn("symlink", res1.stderr.lower())
            self.assertEqual(outside.read_text(encoding="utf-8"), "keep-safe")
            self.assertFalse((proj1 / ".agents").exists())

            un1 = run_install(proj1, "--agent", "codex", "--uninstall")
            self.assertEqual(un1.returncode, 1)
            self.assertTrue((proj1 / ".codex/hooks.json").is_symlink())
            self.assertEqual(outside.read_text(encoding="utf-8"), "keep-safe")

            # 2. Dangling symlink target file
            proj2 = root / "proj2"
            proj2.mkdir()
            (proj2 / ".codex").mkdir()
            (proj2 / ".codex/hooks.json").symlink_to(root / "does-not-exist.json")
            res2 = run_install(proj2, "--agent", "codex")
            self.assertEqual(res2.returncode, 1)
            self.assertFalse((root / "does-not-exist.json").exists())

            # 3. Symlink parent directory
            proj3 = root / "proj3"
            proj3.mkdir()
            (proj3 / ".agents").symlink_to(outside_dir)
            res3 = run_install(proj3, "--agent", "codex")
            self.assertEqual(res3.returncode, 1)
            self.assertIn("symlink", res3.stderr.lower())
            self.assertEqual(list(outside_dir.iterdir()), [])
            self.assertFalse((proj3 / ".codex").exists())

            # 4. Symlink project root itself
            proj_link = root / "proj_link"
            proj_link.symlink_to(outside_dir)
            res4 = run_install(proj_link, "--agent", "codex")
            self.assertEqual(res4.returncode, 1)
            self.assertEqual(list(outside_dir.iterdir()), [])

    def test_uninstall_removes_unmodified_cleans_empty_dirs_and_preserves_custom_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            # Install everything
            self.assertEqual(run_install(project, "--agent", "all").returncode, 0)

            # Replace claude skill with plugin SKILL.md variant (also PRUNE-managed, must be removed)
            claude_skill = project / ".claude/skills/prune/SKILL.md"
            claude_skill.write_bytes(PLUGIN_SKILL.read_bytes())

            # Customize gemini settings (must be preserved!)
            gemini_settings = project / ".gemini/settings.json"
            custom_gemini = '{"hooks": {"custom": true}}\n'
            gemini_settings.write_text(custom_gemini, encoding="utf-8")

            # Add an unrelated user skill under .agents/skills/other/SKILL.md (parent must stay!)
            other_skill = project / ".agents/skills/other/SKILL.md"
            other_skill.parent.mkdir(parents=True)
            other_skill.write_text("# user skill\n", encoding="utf-8")

            uninstall = run_install(project, "--agent", "all", "--uninstall")
            self.assertEqual(uninstall.returncode, 0, uninstall.stderr)
            self.assertEqual(uninstall.stdout.count("removed:"), 7)
            self.assertEqual(uninstall.stdout.count("skipped (customized):"), 1)

            # Unmodified PRUNE files & empty directories are gone
            self.assertFalse((project / ".codex").exists())
            self.assertFalse((project / ".claude").exists())
            self.assertFalse((project / ".opencode").exists())
            self.assertFalse((project / ".agents/hooks.json").exists())
            self.assertFalse((project / ".agents/skills/prune").exists())
            self.assertFalse((project / ".gemini/skills").exists())

            # Customized file and sibling user files remain intact
            self.assertEqual(gemini_settings.read_text(encoding="utf-8"), custom_gemini)
            self.assertEqual(other_skill.read_text(encoding="utf-8"), "# user skill\n")

    def test_shell_wrapper_is_executable_and_works_with_spaces(self):
        mode = stat.S_IMODE(INSTALL_SH.stat().st_mode)
        self.assertEqual(mode & 0o111, 0o111, "scripts/install.sh must be executable")

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "my project dir"
            project.mkdir()
            res = sp.run(
                [str(INSTALL_SH), str(project), "--agent", "opencode"],
                cwd=tmp,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue((project / ".agents/skills/prune/SKILL.md").is_file())
            self.assertTrue((project / ".opencode/plugins/prune.js").is_file())

    def test_packaged_zip_permissions_and_end_to_end_install(self):
        # Ensure the current version's release ZIP is built and deterministic
        manifest = json.loads((ROOT / "plugins/prune-engine/.codex-plugin/plugin.json").read_text(encoding="utf-8"))
        pkg_run = sp.run([sys.executable, "-B", str(PACKAGE_PY)], capture_output=True, text=True)
        self.assertEqual(pkg_run.returncode, 0, pkg_run.stderr)
        zip_path = ROOT / "dist" / f"prune-engine-v{manifest['version']}.zip"
        self.assertTrue(zip_path.is_file())

        with ZipFile(zip_path) as archive:
            names = set(archive.namelist())
            self.assertIn("SKILL.md", names)
            self.assertIn("scripts/install.py", names)
            self.assertIn("scripts/install.sh", names)
            for info in archive.infolist():
                expected_mode = 0o100755 if info.filename.endswith(".sh") else 0o100644
                self.assertEqual(
                    info.external_attr >> 16,
                    expected_mode,
                    f"Unexpected mode for {info.filename}",
                )

        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            extracted = workspace / "extracted"
            project = workspace / "target-project"
            project.mkdir()
            extract_zip_with_modes(zip_path, extracted)

            # Run extracted install.sh end-to-end
            install_res = sp.run(
                [str(extracted / "scripts" / "install.sh"), str(project), "--agent", "all"],
                cwd=workspace,
                capture_output=True,
                text=True,
            )
            self.assertEqual(install_res.returncode, 0, install_res.stderr)

            # Verify installed Codex hook points to the extracted hook and rewrites commands
            hooks_cfg = json.loads((project / ".codex/hooks.json").read_text(encoding="utf-8"))
            cmd_str = hooks_cfg["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
            cmd_argv = shlex.split(cmd_str)
            expected_hook = (extracted / "plugins" / "prune-engine" / "hooks" / "auto_test.py").resolve()
            self.assertEqual(Path(cmd_argv[-1]).resolve(), expected_hook)

            hook_event = json.dumps({
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": "pytest -q"},
            }).encode()
            hook_run = sp.run(cmd_argv, input=hook_event, capture_output=True, check=True)
            rewritten = json.loads(hook_run.stdout.decode())
            self.assertEqual(
                shlex.split(rewritten["hookSpecificOutput"]["updatedInput"]["command"])[7:],
                ["pytest", "-q"],
            )

            # Uninstall cleanly from extracted ZIP leaves project completely empty
            uninstall_res = sp.run(
                [str(extracted / "scripts" / "install.sh"), str(project), "--agent", "all", "--uninstall"],
                cwd=workspace,
                capture_output=True,
                text=True,
            )
            self.assertEqual(uninstall_res.returncode, 0, uninstall_res.stderr)
            self.assertEqual(list(project.iterdir()), [])

    def test_security_configure_auto_refuses_symlink_project_and_package_rejects_bad_version(self):
        # 1. configure_auto.py refuses symlinked project directory without writing
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real_proj = root / "real_proj"
            real_proj.mkdir()
            sym_proj = root / "sym_proj"
            sym_proj.symlink_to(real_proj)

            res = sp.run(
                [sys.executable, "-B", str(SCRIPTS / "configure_auto.py"), str(sym_proj)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 1)
            self.assertIn("symlink", res.stderr.lower())
            self.assertEqual(list(real_proj.iterdir()), [])

            # 2. install.py _read_regular_bytes refuses oversized file (>1 MiB) and FIFOs
            oversized = root / "oversized.md"
            with open(oversized, "wb") as fh:
                fh.truncate(install_mod.MAX_MANAGED_BYTES + 1)
            with self.assertRaises(install_mod.InstallError):
                install_mod._read_regular_bytes(oversized)
            if hasattr(os, "mkfifo"):
                fifo = root / "pipe.md"
                os.mkfifo(fifo)
                with self.assertRaises(install_mod.InstallError):
                    install_mod._read_regular_bytes(fifo)

        # 3. package_engine.py rejects path traversal and invalid version strings
        for bad_ver in ("../evil", "1.0.0/../../x", "1.0", "1.0.0;rm", ""):
            with self.subTest(bad_ver=bad_ver), self.assertRaises(ValueError):
                package_engine._validate_version(bad_ver)
        self.assertEqual(package_engine._validate_version("1.2.3"), "1.2.3")
        self.assertEqual(package_engine._validate_version("1.2.3-rc.1"), "1.2.3-rc.1")


if __name__ == "__main__":
    unittest.main()
