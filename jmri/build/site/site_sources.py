"""What the railroad hands the website besides the files built from its data (site_package.py): the documents and
pictures published-files.json names (site path -> repo source), the tracked operator logos, under operator_logos/,
and the remote dispatcher's profile."""

from __future__ import annotations

from collections.abc import Iterable
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
MANIFEST = "jmri/build/site/published-files.json"
LOGO_SOURCE = "ops/hart-ops/operator_logos"
LOGOS = "operator_logos"
PROFILE = "remote/HART_Remote_JMRI.zip"
PROFILE_BUILDER = ROOT / "tools/hosts/remote/build_remote_profile.py"


def documents(root: Path = ROOT) -> dict[str, str]:
    return json.loads((root / MANIFEST).read_text(encoding="utf-8"))


def logos(root: Path = ROOT) -> dict[str, str]:
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--", LOGO_SOURCE], check=True, capture_output=True
    ).stdout.decode("utf-8")
    return {
        LOGOS + name.removeprefix(LOGO_SOURCE): name
        for name in filter(None, out.split("\0"))
        if (root / name).is_file()
    }


def held(ref: str, listed: dict[str, str]) -> str | None:
    """The package path of a file a page or data file names (a document's site path, or a logo as
    ../ops/hart-ops/operator_logos/...); None for a file the package does not take from its source."""
    if ref in listed:
        return ref
    prefix = f"../{LOGO_SOURCE}/"
    if ref.startswith(prefix) and ".." not in Path(ref.removeprefix(prefix)).parts:
        return f"{LOGOS}/{ref.removeprefix(prefix)}"
    return None


def copy_sources(folder: Path, root: Path = ROOT, only: Iterable[str] | None = None) -> tuple[list[str], list[str]]:
    """Copy the documents and logos (those at the package paths in `only`) into `folder`: (the paths written, the
    error of each missing source)."""
    wanted = {**documents(root), **logos(root)}
    made, failed = [], []
    for name in wanted if only is None else only:
        source = root / wanted[name]
        if not source.is_file():
            failed.append(f"published-files.json: missing source {wanted[name]}")
            continue
        out = folder / name
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, out)
        made.append(name)
    return made, failed


def build_profile(folder: Path) -> bool:
    """Write the profile into `folder`; False when its builder fails (it says why on stderr)."""
    command = [sys.executable, str(PROFILE_BUILDER), "--out", str(folder / PROFILE)]
    return subprocess.run(command, check=False).returncode == 0
