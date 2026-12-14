"""Build the deterministic PRUNE Engine release ZIP from reviewed source paths."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = Path("plugins/prune-engine")
VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.]+)?")
FILES = (
    Path(".agents/plugins/marketplace.json"),
    PLUGIN / ".codex-plugin" / "plugin.json",
    PLUGIN / "cli.py",
    PLUGIN / "engine" / "audit.py",
    PLUGIN / "engine" / "formats.py",
    PLUGIN / "engine" / "proxy.py",
    PLUGIN / "engine" / "reduce.py",
    PLUGIN / "engine" / "stats.py",
    PLUGIN / "hooks" / "auto_test.py",
    PLUGIN / "prune.py",
    PLUGIN / "skills" / "prune-engine" / "SKILL.md",
    Path("SKILL.md"),
    Path("scripts/configure_auto.py"),
    Path("scripts/install.py"),
    Path("scripts/install.sh"),
)


def _validate_version(version):
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        raise ValueError(f"Invalid package version: {version!r}")
    return version


def build():
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for path in FILES:
            source = ROOT / path
            if source.is_symlink() or not source.resolve().is_relative_to(ROOT):
                raise ValueError(f"Invalid package source: {path}")
            info = ZipInfo(path.as_posix())
            info.create_system = 3
            mode = 0o100755 if path.suffix == ".sh" else 0o100644
            info.external_attr = mode << 16
            archive.writestr(info, source.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(stream) as archive:
        if archive.namelist() != [path.as_posix() for path in FILES]:
            raise RuntimeError("Archive entry list mismatch")
        bad_member = archive.testzip()
        if bad_member is not None:
            raise RuntimeError(f"Corrupt archive entry: {bad_member}")
    version = _validate_version(json.loads((ROOT / FILES[1]).read_text(encoding="utf-8"))["version"])
    dist_dir = ROOT / "dist"
    path = dist_dir / f"prune-engine-v{version}.zip"
    if path.parent != dist_dir:
        raise ValueError(f"Invalid archive destination: {path}")
    dist_dir.mkdir(exist_ok=True)
    data = stream.getvalue()
    try:
        with path.open("xb") as target:
            target.write(data)
    except FileExistsError:
        if path.is_symlink() or not path.is_file():
            raise SystemExit(f"Refusing non-regular archive path: {path}")
        if path.read_bytes() != data:
            raise SystemExit(f"Existing archive differs: {path}")
    print(f"{path} {sha256(data).hexdigest()}")


if __name__ == "__main__":
    build()
