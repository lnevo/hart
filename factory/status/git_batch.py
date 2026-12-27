from __future__ import annotations

import contextlib
import json
import os
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

import git_cmd

CACHE_DIR = Path.home() / ".cache" / "hart" / "status" / "sha-cache"
KEPT = 6  # why: main moves every few minutes; the older shas are not read again
TIMEOUT = 20


class Missing(subprocess.CalledProcessError):
    # why: the same exception `git show` raised for a path that is not in the commit, which callers already catch
    def __init__(self, sha: str, path: str) -> None:
        super().__init__(128, ["git", "show", f"{sha}:{path}"], "", f"{path} is not in {sha[:12]}")


def _text(raw: bytes) -> str:
    # why: subprocess text mode, which the `git show` calls used, turns CRLF and CR into LF
    return raw.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")


def tree_names(raw: bytes) -> list[str]:
    names, i = [], 0
    while i < len(raw):
        sp, nul = raw.index(b" ", i), raw.index(b"\0", i)
        names.append(raw[sp + 1 : nul].decode("utf-8", "replace"))
        i = nul + 21
    return names


class Reader:
    def __init__(self, repo: str | Path, ref: str, cache_dir: Path = CACHE_DIR, sha: str | None = None) -> None:
        self.repo, self.ref, self.cache_dir = Path(repo), ref, cache_dir
        self.sha = (
            sha
            or git_cmd.git(
                "rev-parse", "--verify", ref, cwd=self.repo, say=git_cmd.raised, timeout=TIMEOUT, binary=True
            )
            .decode()
            .strip()
        )
        self.lock = threading.RLock()
        self.proc: subprocess.Popen[bytes] | None = None
        self.file = cache_dir / f"{self.sha}.json"
        self.data = self._load()
        self.dirty = False

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _object(self, path: str) -> tuple[str, bytes] | None:
        # why: (type, bytes) of sha:path from the batch process, None when the path is not in the commit
        if self.proc is None:
            self.proc = subprocess.Popen(
                ["git", "-C", str(self.repo), "cat-file", "--batch"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        stdin, stdout = self.proc.stdin, self.proc.stdout
        assert stdin is not None and stdout is not None
        stdin.write(f"{self.sha}:{path.rstrip('/')}\n".encode())
        stdin.flush()
        head = stdout.readline().split()
        if len(head) < 2:
            raise OSError("git cat-file ended early")
        if len(head) == 2 and head[1] == b"missing":
            return None
        kind, size = head[1].decode(), int(head[2])
        body = _read_exact(stdout, size)
        stdout.read(1)  # why: the newline after the body
        return kind, body

    def cached(self, key: str, fn: Callable[[], Any]) -> Any:
        with self.lock:
            if key not in self.data:
                self.data[key] = fn()
                self.dirty = True
            return self.data[key]

    memo = cached

    def read(self, path: str) -> str:

        def get() -> str | None:
            found = self._object(path)
            return _text(found[1]) if found and found[0] == "blob" else None

        text = self.cached(f"blob:{path}", get)
        if text is None:
            raise Missing(self.sha, path)
        return str(text)

    def names(self, folder: str) -> list[str]:
        base = folder.rstrip("/") + "/"

        def get() -> list[str]:
            found = self._object(folder)
            return [base + n for n in tree_names(found[1])] if found and found[0] == "tree" else []

        return list(self.cached(f"tree:{folder}", get))

    def exists(self, path: str) -> bool:
        return bool(self.cached(f"exists:{path}", lambda: self._object(path) is not None))

    def close(self) -> None:
        with self.lock:
            if self.proc is not None:
                if self.proc.stdin:
                    # why: git died with a request unflushed; the wait below reaps it
                    with contextlib.suppress(BrokenPipeError):
                        self.proc.stdin.close()
                self.proc.wait(timeout=TIMEOUT)
                if self.proc.stdout:
                    self.proc.stdout.close()
                self.proc = None
            if self.dirty:
                self._save()
                self.dirty = False

    def _save(self) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_dir / f".{self.sha}.{os.getpid()}.tmp"
            tmp.write_text(json.dumps(self.data), encoding="utf-8")
            tmp.replace(self.file)
            old = sorted((p for p in self.cache_dir.glob("*.json") if p != self.file), key=lambda p: p.stat().st_mtime)
            for p in old[: max(0, len(old) + 1 - KEPT)]:
                p.unlink(missing_ok=True)
        except OSError:
            pass  # why: the cache only saves time; the next run reads git again


def _read_exact(stream: IO[bytes], size: int) -> bytes:
    chunks, left = [], size
    while left:
        chunk = stream.read(left)
        if not chunk:
            raise OSError("git cat-file ended early")
        chunks.append(chunk)
        left -= len(chunk)
    return b"".join(chunks)


_shared: dict[tuple[str, str], Reader] = {}


def shared(repo: str | Path, ref: str) -> Reader:
    key = (str(repo), ref)
    if key not in _shared:
        _shared[key] = Reader(repo, ref)
    return _shared[key]


def close_all() -> None:
    for r in _shared.values():
        r.close()
    _shared.clear()
