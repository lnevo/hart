#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

import ratchet_base  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
ALLOW_FILE = "tools/audit/binary_allow.toml"
MB = 1024 * 1024
# why: git calls a file binary when its first 8000 bytes hold a NUL (xdiff buffer_is_binary)
SNIFF_BYTES = 8000
BINARY_SUFFIXES = frozenset(
    ".png .jpg .jpeg .gif .webp .bmp .tif .tiff .ico .heic .psd .xcf "
    ".mp4 .mov .m4v .avi .mkv .webm .mp3 .wav .m4a .flac .ogg "
    ".pdf .doc .docx .xls .xlsx .ppt .pptx .odt .ods .odp .key .pages .numbers "
    ".zip .gz .tgz .bz2 .xz .zst .7z .rar .tar .jar .whl .dmg .iso .deb "
    ".stl .3mf .step .stp .obj .fbx .glb .blend .f3d .skp .dwg "
    ".pt .pth .onnx .h5 .pkl .npy .npz .safetensors .ckpt .tflite .sqlite .db "
    ".ttf .otf .woff .woff2 .bin .exe .dll .so .dylib .class .pyc".split()
)
DESCRIPTION = (
    "Fail when a change adds a binary file over the size limit, or grows one past it; limits and allowed folders: "
    f"{ALLOW_FILE}."
)
WHERE = (
    "Keep large files out of git: in private/ (git ignores it) or on the host that uses them, and link to them. "
    f"Shrink an image or PDF before it is committed. The folders allowed larger files, and their caps, are in "
    f"{ALLOW_FILE}; a new folder or a higher cap there is the owner's decision."
)


class BinaryError(Exception):
    pass


@dataclass(frozen=True)
class Allow:
    path: str
    max_bytes: int


@dataclass(frozen=True)
class Policy:
    limit: int
    allows: tuple[Allow, ...]

    def cap(self, path: str) -> int:
        found = [a for a in self.allows if path.startswith(a.path)]
        return max(found, key=lambda a: len(a.path)).max_bytes if found else self.limit


class Problem(NamedTuple):
    path: str
    text: str


def load_policy(root: Path) -> Policy:
    try:
        data = tomllib.loads((root / ALLOW_FILE).read_text(encoding="utf-8"))
        limit = int(data["limit_mb"] * MB)
        allows = []
        for row in data.get("allow", []):
            path = str(row["path"])
            if not path.endswith("/") or path.startswith("/"):
                raise BinaryError(f"{ALLOW_FILE}: allow path {path!r} must be a repo folder ending in /")
            if not str(row.get("why", "")).strip():
                raise BinaryError(f"{ALLOW_FILE}: allow path {path!r} has no why")
            allows.append(Allow(path, int(row["max_mb"] * MB)))
    except (OSError, tomllib.TOMLDecodeError, KeyError, TypeError, ValueError) as e:
        raise BinaryError(f"{ALLOW_FILE} does not load: {e}") from e
    return Policy(limit, tuple(allows))


def _git_z(root: Path, *args: str) -> list[str]:
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=ratchet_base.TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        raise BinaryError(f"git {args[0]} could not run: {e}") from e
    if done.returncode != 0:
        raise BinaryError(f"git {' '.join(args[:2])} failed: {done.stderr.decode(errors='replace').strip()}")
    return [p for p in os.fsdecode(done.stdout).split("\0") if p]


def candidates(root: Path, base: str | None) -> list[str]:
    untracked = _git_z(root, "ls-files", "-z", "--others", "--exclude-standard")
    if base is None:
        return sorted(set(_git_z(root, "ls-files", "-z")) | set(untracked))
    return sorted(set(ratchet_base.changed(root, base)) | set(untracked))


def size_of(root: Path, path: str) -> int | None:
    try:
        st = (root / path).lstat()
    except OSError:
        return None
    return st.st_size if (st.st_mode & 0o170000) == 0o100000 else None


def is_binary(root: Path, path: str) -> bool:
    if Path(path).suffix.lower() in BINARY_SUFFIXES:
        return True
    try:
        with (root / path).open("rb") as f:
            return b"\0" in f.read(SNIFF_BYTES)
    except OSError:
        return False


def base_sizes(root: Path, base: str, paths: Iterable[str]) -> dict[str, int]:
    names = list(dict.fromkeys(paths))
    if not names:
        return {}
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "cat-file", "--batch-check"],
            input="".join(f"{base}:{p}\n" for p in names).encode(),
            capture_output=True,
            timeout=ratchet_base.TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as e:
        raise BinaryError(f"git cat-file could not run: {e}") from e
    if done.returncode != 0:
        raise BinaryError(f"git cat-file --batch-check failed: {done.stderr.decode(errors='replace').strip()}")
    out: dict[str, int] = {}
    for name, line in zip(names, done.stdout.decode("utf-8", "replace").splitlines(), strict=True):
        head = line.split()
        if len(head) == 3 and head[1] == "blob":
            out[name] = int(head[2])
    return out


def problems(policy: Policy, now: Mapping[str, int], was: Mapping[str, int]) -> list[Problem]:
    out = []
    for path, size in sorted(now.items()):
        cap = policy.cap(path)
        before = was.get(path)
        if size <= cap or (before is not None and size <= before):
            continue
        grew = f"grew from {before / MB:.1f} MB to" if before is not None else "new,"
        where = "its folder's cap" if cap != policy.limit else "the limit"
        out.append(Problem(path, f"binary, {grew} {size / MB:.1f} MB, over {where} of {cap / MB:.0f} MB"))
    return out


def measure(root: Path, policy: Policy, paths: Iterable[str]) -> dict[str, int]:
    out = {}
    for path in paths:
        size = size_of(root, path)
        if size is not None and size > policy.limit and is_binary(root, path):
            out[path] = size
    return out


def run(root: Path, everything: bool) -> tuple[list[Problem], str]:
    policy = load_policy(root)
    base = None if everything else ratchet_base.resolve(root)
    now = measure(root, policy, candidates(root, base))
    was: dict[str, int] = {}
    if base is not None and now:
        source = ratchet_base.sources(root, base)
        found = base_sizes(root, base, (source.get(p, p) for p in now))
        was = {p: found[source.get(p, p)] for p in now if source.get(p, p) in found}
    since = "in the whole tree" if base is None else f"since {base[:12]}"
    return problems(policy, now, was), since


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=DESCRIPTION)
    ap.add_argument("--all", action="store_true", help="check every file as if new, with no base commit")
    args = ap.parse_args(argv)
    try:
        left, since = run(ROOT, args.all)
    except (BinaryError, ratchet_base.BaseError) as e:
        print(f"check_binary_sizes: {e}", file=sys.stderr)
        return 2
    if left:
        print(f"check_binary_sizes: {len(left)} binary file(s) over the size limit {since}:")
        for p in left:
            print(f"  {p.path}: {p.text}")
        print(f"check_binary_sizes: {WHERE}")
        return 1
    print(f"check_binary_sizes: no binary file added or grown past its size limit {since}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
