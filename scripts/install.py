"""Zero-dependency multi-agent installer for PRUNE skills and automatic hooks."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import stat
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import configure_auto

ROOT = SCRIPT_DIR.parent
ROOT_SKILL = ROOT / "SKILL.md"
PLUGIN_SKILL = ROOT / "plugins" / "prune-engine" / "skills" / "prune-engine" / "SKILL.md"

AGENTS = configure_auto.AGENTS
AGENT_CHOICES = (*AGENTS, "all")

SKILL_TARGETS = {
    "codex": Path(".agents") / "skills" / "prune" / "SKILL.md",
    "claude": Path(".claude") / "skills" / "prune" / "SKILL.md",
    "gemini": Path(".gemini") / "skills" / "prune" / "SKILL.md",
    "opencode": Path(".agents") / "skills" / "prune" / "SKILL.md",
    "antigravity": Path(".agents") / "skills" / "prune" / "SKILL.md",
}

O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
O_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
MAX_MANAGED_BYTES = 1024 * 1024


class InstallError(OSError):
    """Fail-closed installation or validation error."""


@dataclass(frozen=True)
class TargetSpec:
    kind: str  # "skill" or "hook"
    rel_path: Path
    agents: tuple[str, ...]
    content: bytes
    known_contents: tuple[bytes, ...]


def _read_regular_bytes(path: Path) -> bytes:
    """Read a regular file without following symlinks, blocking on FIFOs, or exceeding MAX_MANAGED_BYTES."""
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode):
        raise InstallError(f"Refusing symlink path: {path}")
    if not stat.S_ISREG(st.st_mode):
        raise InstallError(f"Expected a regular file: {path}")
    fd = os.open(path, os.O_RDONLY | O_NOFOLLOW | O_NONBLOCK)
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            raise InstallError(f"Expected a regular file: {path}")
        if fst.st_size > MAX_MANAGED_BYTES:
            raise InstallError(f"File exceeds {MAX_MANAGED_BYTES} byte limit: {path}")
        stream = os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise
    with stream:
        data = stream.read(MAX_MANAGED_BYTES + 1)
    if len(data) > MAX_MANAGED_BYTES:
        raise InstallError(f"File exceeds {MAX_MANAGED_BYTES} byte limit: {path}")
    return data


def _known_skill_contents() -> tuple[bytes, ...]:
    seen: list[bytes] = []
    for candidate in (ROOT_SKILL, PLUGIN_SKILL):
        if candidate.is_symlink():
            raise InstallError(f"Refusing symlink skill source: {candidate}")
        if candidate.is_file():
            data = _read_regular_bytes(candidate)
            if data not in seen:
                seen.append(data)
    if not seen:
        raise InstallError(f"PRUNE SKILL.md not found under {ROOT}")
    return tuple(seen)


def resolve_agents(agent: str) -> tuple[str, ...]:
    if agent == "all":
        return AGENTS
    if agent in AGENTS:
        return (agent,)
    raise ValueError(f"Unsupported agent: {agent}")


def build_plan(
    agent: str = "codex",
    *,
    include_skill: bool = True,
    include_hook: bool = True,
) -> list[TargetSpec]:
    """Build a deduplicated, deterministic list of target files."""
    selected = resolve_agents(agent)
    plan: list[TargetSpec] = []
    skill_index: dict[Path, int] = {}

    if include_skill:
        known_skills = _known_skill_contents()
        active_skill = known_skills[0]
        for name in selected:
            rel_path = SKILL_TARGETS[name]
            if rel_path in skill_index:
                idx = skill_index[rel_path]
                prev = plan[idx]
                plan[idx] = TargetSpec(
                    kind=prev.kind,
                    rel_path=prev.rel_path,
                    agents=(*prev.agents, name),
                    content=prev.content,
                    known_contents=prev.known_contents,
                )
            else:
                skill_index[rel_path] = len(plan)
                plan.append(
                    TargetSpec(
                        kind="skill",
                        rel_path=rel_path,
                        agents=(name,),
                        content=active_skill,
                        known_contents=known_skills,
                    )
                )

    if include_hook:
        for name in selected:
            rel_path = configure_auto.TARGETS[name]
            rendered = configure_auto.render(name).encode("utf-8")
            plan.append(
                TargetSpec(
                    kind="hook",
                    rel_path=rel_path,
                    agents=(name,),
                    content=rendered,
                    known_contents=(rendered,),
                )
            )

    return plan


def _resolve_project(project: Path) -> Path:
    if project.is_symlink():
        raise InstallError(f"Refusing symlink project directory: {project}")
    if not project.exists():
        raise InstallError(f"Project directory does not exist: {project}")
    resolved = project.resolve(strict=True)
    if not resolved.is_dir():
        raise InstallError(f"Project path is not a directory: {project}")
    return resolved


def _check_path_safety(project_root: Path, rel_path: Path) -> Path:
    """Verify no component under project_root is a symlink and parents are dirs if present."""
    current = project_root
    parts = rel_path.parts
    for idx, part in enumerate(parts):
        if part in ("", ".", ".."):
            raise InstallError(f"Invalid target path: {rel_path}")
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            # Remaining components do not exist yet; safe.
            break
        if stat.S_ISLNK(st.st_mode):
            raise InstallError(f"Refusing symlink path: {current}")
        is_last = idx == len(parts) - 1
        if not is_last and not stat.S_ISDIR(st.st_mode):
            raise InstallError(f"Parent path is not a directory: {current}")
    return project_root / rel_path


def _ensure_parents_safe(project_root: Path, rel_path: Path) -> None:
    current = project_root
    for part in rel_path.parts[:-1]:
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            current.mkdir(mode=0o755)
            continue
        if stat.S_ISLNK(st.st_mode):
            raise InstallError(f"Refusing symlink directory: {current}")
        if not stat.S_ISDIR(st.st_mode):
            raise InstallError(f"Parent path is not a directory: {current}")


def _write_exclusive(target: Path, content: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | O_NOFOLLOW
    fd = os.open(target, flags, 0o644)
    try:
        stream = os.fdopen(fd, "wb")
    except BaseException:
        os.close(fd)
        raise
    with stream:
        stream.write(content)


def _cleanup_empty_dirs(project_root: Path, target: Path) -> None:
    for parent in target.parents:
        if parent == project_root or project_root not in parent.parents:
            break
        try:
            st = os.lstat(parent)
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            break
        try:
            parent.rmdir()
        except OSError:
            break


def _conflict_hint(spec: TargetSpec) -> str:
    if spec.kind == "hook":
        agent = spec.agents[0]
        return f"Merge manually with: python3 -B {SCRIPT_DIR / 'configure_auto.py'} --agent {agent} --print"
    return "Back up or remove the existing file before installing PRUNE."


def run_install(
    project: Path,
    *,
    agent: str = "codex",
    include_skill: bool = True,
    include_hook: bool = True,
    dry_run: bool = False,
    out=None,
    err=None,
) -> int:
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err

    try:
        project_root = _resolve_project(project)
        plan = build_plan(agent, include_skill=include_skill, include_hook=include_hook)
    except (InstallError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=err)
        return 1

    # Phase 1: Validate every target before modifying anything (atomic pre-check).
    planned_actions: list[tuple[TargetSpec, Path, str]] = []
    conflicts: list[tuple[TargetSpec, Path, str]] = []
    try:
        for spec in plan:
            target = _check_path_safety(project_root, spec.rel_path)
            try:
                st = os.lstat(target)
            except FileNotFoundError:
                planned_actions.append((spec, target, "install"))
                continue
            if stat.S_ISLNK(st.st_mode):
                raise InstallError(f"Refusing symlink path: {target}")
            if not stat.S_ISREG(st.st_mode):
                conflicts.append((spec, target, "Target exists and is not a regular file."))
                planned_actions.append((spec, target, "conflict"))
                continue
            existing = _read_regular_bytes(target)
            if existing == spec.content:
                planned_actions.append((spec, target, "unchanged"))
            else:
                conflicts.append((spec, target, _conflict_hint(spec)))
                planned_actions.append((spec, target, "conflict"))
    except (InstallError, OSError) as exc:
        print(f"error: {exc}", file=err)
        return 1

    if conflicts:
        if dry_run:
            for _, target, action in planned_actions:
                label = "would install" if action == "install" else action
                print(f"{label}: {target}", file=out)
        for _, target, hint in conflicts:
            print(f"conflict: {target} already exists with different content. {hint}", file=err)
        print("Aborted with no files written.", file=err)
        return 1

    # Phase 2: Execute writes (or report dry-run).
    installed_count = 0
    unchanged_count = 0
    try:
        for spec, target, action in planned_actions:
            if action == "unchanged":
                unchanged_count += 1
                print(f"unchanged: {target}", file=out)
                continue
            if dry_run:
                installed_count += 1
                print(f"would install: {target}", file=out)
                continue
            _ensure_parents_safe(project_root, spec.rel_path)
            _write_exclusive(target, spec.content)
            installed_count += 1
            print(f"installed: {target}", file=out)
    except (InstallError, OSError) as exc:
        print(f"error: {exc}", file=err)
        return 1

    # Summary and next steps.
    if dry_run:
        print(
            f"\nDry run complete: {installed_count} to install, {unchanged_count} unchanged (no files modified).",
            file=out,
        )
    else:
        print(
            f"\nPRUNE install complete: {installed_count} installed, {unchanged_count} unchanged.",
            file=out,
        )
        print("Next steps:", file=out)
        print("  - Open a fresh agent session in this project so skills/hooks reload.", file=out)
        if include_hook and ("codex" in resolve_agents(agent)):
            print("  - In Codex CLI, run /hooks to review and trust the PRUNE hook.", file=out)
        if include_hook:
            print("  - Optional: export PRUNE_STATS=1 to track local offline token savings.", file=out)
    return 0


def run_uninstall(
    project: Path,
    *,
    agent: str = "codex",
    include_skill: bool = True,
    include_hook: bool = True,
    dry_run: bool = False,
    out=None,
    err=None,
) -> int:
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err

    try:
        project_root = _resolve_project(project)
        plan = build_plan(agent, include_skill=include_skill, include_hook=include_hook)
    except (InstallError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=err)
        return 1

    # Phase 1: Validate every target for symlinks before removing anything.
    actions: list[tuple[TargetSpec, Path, str]] = []
    try:
        for spec in plan:
            target = _check_path_safety(project_root, spec.rel_path)
            try:
                st = os.lstat(target)
            except FileNotFoundError:
                actions.append((spec, target, "missing"))
                continue
            if stat.S_ISLNK(st.st_mode):
                raise InstallError(f"Refusing symlink path: {target}")
            if not stat.S_ISREG(st.st_mode):
                actions.append((spec, target, "customized"))
                continue
            existing = _read_regular_bytes(target)
            if existing in spec.known_contents:
                actions.append((spec, target, "remove"))
            else:
                actions.append((spec, target, "customized"))
    except (InstallError, OSError) as exc:
        print(f"error: {exc}", file=err)
        return 1

    # Phase 2: Execute removals (or report dry-run).
    removed_count = 0
    missing_count = 0
    skipped_count = 0
    try:
        for _, target, action in actions:
            if action == "missing":
                missing_count += 1
                print(f"missing: {target}", file=out)
            elif action == "customized":
                skipped_count += 1
                label = "customized (skip)" if dry_run else "skipped (customized)"
                print(f"{label}: {target}", file=out)
            elif dry_run:
                removed_count += 1
                print(f"would remove: {target}", file=out)
            else:
                target.unlink()
                _cleanup_empty_dirs(project_root, target)
                removed_count += 1
                print(f"removed: {target}", file=out)
    except (InstallError, OSError) as exc:
        print(f"error: {exc}", file=err)
        return 1

    if dry_run:
        print(
            f"\nDry run complete: {removed_count} to remove, {missing_count} missing, "
            f"{skipped_count} customized (no files modified).",
            file=out,
        )
    else:
        print(
            f"\nPRUNE uninstall complete: {removed_count} removed, {missing_count} missing, "
            f"{skipped_count} customized (kept).",
            file=out,
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "project",
        nargs="?",
        type=Path,
        default=Path.cwd(),
        help="target project directory (default: current working directory)",
    )
    parser.add_argument(
        "--agent",
        choices=AGENT_CHOICES,
        default="codex",
        help="target coding agent or 'all' (default: codex)",
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--skill-only", action="store_true", help="only install/uninstall SKILL.md files")
    scope.add_argument("--hook-only", action="store_true", help="only install/uninstall hook/plugin files")
    parser.add_argument("--uninstall", action="store_true", help="safely remove unmodified PRUNE-managed files")
    parser.add_argument("--dry-run", action="store_true", help="show planned actions without touching the filesystem")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    include_skill = not args.hook_only
    include_hook = not args.skill_only
    if args.uninstall:
        return run_uninstall(
            args.project,
            agent=args.agent,
            include_skill=include_skill,
            include_hook=include_hook,
            dry_run=args.dry_run,
        )
    return run_install(
        args.project,
        agent=args.agent,
        include_skill=include_skill,
        include_hook=include_hook,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
