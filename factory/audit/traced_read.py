from __future__ import annotations

import os
import sys

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    _Hasher = Callable[[str], str]

VERSION = 1
LITTER_NAMES = {"__pycache__", ".DS_Store"}


class Trace:
    def __init__(self) -> None:
        self.reads: set[str] = set()
        self.code: set[str] = set()
        self.writes: set[str] = set()
        self.misses: set[str] = set()
        self.present: dict[str, str] = {}
        self.listed: set[str] = set()
        self.listed_as: dict[str, str] = {}
        self.starts: list[tuple[int, int, str, int]] = []
        self.start_argv: list[list[str]] = []
        self.spawns: list[tuple[int, str, str, list[str]]] = []
        self.expected_roots = 0
        self.runner_ns: list[int] = []
        self.skips: list[tuple[str, str]] = []
        self.which: set[tuple[str, str]] = set()
        self.errors: list[str] = []

    RUN_KINDS = ("b", "s", "x", "t")

    def add_run_line(self, pid: int, kind: str, rest: list[str]) -> None:
        if kind == "b":
            self.expected_roots += 1
        elif kind == "s" and len(rest) >= 3:
            try:
                self.starts.append((pid, int(rest[0]), rest[1], int(rest[2])))
                self.start_argv.append(rest[3:])
            except ValueError:
                pass
        elif kind == "x" and len(rest) >= 2:
            self.spawns.append((pid, rest[0], rest[1], rest[2:]))
        elif kind == "t" and len(rest) == 1 and rest[0].isdigit():
            self.runner_ns.append(int(rest[0]))

    def add_file_line(self, kind: str, rest: list[str]) -> None:
        if kind == "d" and len(rest) == 2:
            self.listed.add(rest[0])
            self.listed_as.setdefault(rest[0], rest[1])
        elif kind == "p" and len(rest) == 2:
            self.present.setdefault(rest[1], rest[0])
        elif kind == "k" and len(rest) == 2:
            self.skips.append((rest[0], rest[1]))
        elif kind == "e":
            self.errors.append(" ".join(rest))
        elif kind == "h" and len(rest) == 2:
            self.which.add((rest[0], rest[1]))
        elif kind == "c" and rest:
            self.reads.add(rest[0])
            self.code.add(rest[0])
        elif rest:
            {"r": self.reads, "w": self.writes, "m": self.misses, "d": self.listed}.get(kind, set()).add(rest[0])

    @property
    def started_ns(self) -> int | None:
        times = [t for *_, t in self.starts if t] + self.runner_ns
        return min(times) if times else None


def parse(log: str | os.PathLike) -> Trace:
    t = Trace()
    try:
        with open(log, encoding="utf-8", errors="surrogateescape") as f:
            text = f.read()
    except OSError:
        return t
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        pid_s, kind, rest = parts[0], parts[1], parts[2:]
        try:
            pid = int(pid_s)
        except ValueError:
            continue
        if kind in Trace.RUN_KINDS:
            t.add_run_line(pid, kind, rest)
        else:
            t.add_file_line(kind, rest)
    return t


PYTHON_NAME = __import__("re").compile(r"python[0-9.]*$|Python$")


def traced_spawns(t: Trace) -> set[str]:
    by_token = {s[1]: (s[0], s[3]) for s in t.spawns}
    done = set()
    for (pid, ppid, token, _t), child in zip(t.starts, t.start_argv):
        found = by_token.get(token)
        if found is None or found[0] not in (pid, ppid):
            continue
        argv = found[1]
        args = argv[1:]
        if (args and child[-len(args) :] == args) or (not args and PYTHON_NAME.search(program(argv))):
            done.add(token)
    return done


RUNNER_PID = 0


def problem(t: Trace) -> str | None:
    if not t.starts:
        if t.expected_roots == 0 and t.spawns and all(s[0] == RUNNER_PID for s in t.spawns) and t.runner_ns:
            return None
        return "the trace hook did not load (no process start in the log)"
    if t.errors:
        return f"the trace hook failed: {t.errors[0]}"
    tokens = {s[1] for s in t.spawns}
    roots = [s for s in t.starts if s[2] not in tokens and s[2] != "fork"]
    if len(roots) < t.expected_roots:
        return f"the trace hook loaded in {len(roots)} of the {t.expected_roots} Python processes started"
    return None


GIT_READ = {
    "rev-parse",
    "merge-base",
    "symbolic-ref",
    "rev-list",
    "log",
    "show",
    "cat-file",
    "ls-tree",
    "describe",
    "for-each-ref",
    "show-ref",
    "ls-files",
    "version",
    "--version",
    "name-rev",
    "diff",
    "check-ignore",
}
GIT_READ_IF = {"config": {"--get", "--list", "-l", "--get-all", "--get-regexp"}, "worktree": {"list"}}
ROOT_MARK = "{root}"


def git_subcommand(argv: list[str]) -> tuple[str | None, str | None, int]:
    i, where = 1, None
    while i < len(argv):
        a = argv[i]
        if a == "-C" and i + 1 < len(argv):
            where = argv[i + 1]
            i += 2
        elif a in ("-c", "--git-dir", "--work-tree", "--namespace") and i + 1 < len(argv):
            i += 2
        elif a.startswith("-") and a != "--version":
            i += 1
        else:
            return a, where, i
    return None, where, i


def git_reads_only(argv: list[str]) -> bool:
    sub, _, i = git_subcommand(argv)
    if sub in GIT_READ:
        return True
    return sub in GIT_READ_IF and bool(GIT_READ_IF[sub] & set(argv[i + 1 :]))


def program(argv: list[str]) -> str:
    return os.path.basename(argv[0]) if argv else ""


def _replay_cmd(cwd: str, argv: list[str], root: str) -> list[str]:
    cmd = [cwd, *argv]
    for r in _root_forms(root):
        cmd = [a.replace(r, ROOT_MARK, 1) if (a == r or a.startswith(r + os.sep)) else a for a in cmd]
    return cmd


def untraced(t: Trace, root: str, also_inside: tuple[str, ...] = ()) -> tuple[list[str], list[list[str]]]:
    done = traced_spawns(t)
    homes = [f for p in (root, *also_inside) if p for f in _root_forms(p)]
    progs, gits = set(), []

    def inside(p: str) -> bool:
        return any(p == h or p.startswith(h + os.sep) for h in homes)

    for _pid, token, cwd, argv in t.spawns:
        if token in done:
            continue
        name = program(argv)
        where = cwd
        if name == "git":
            c = git_subcommand(argv)[1]
            if c:
                where = os.path.normpath(os.path.join(cwd, c))
        if not inside(where) and not any(h in a for a in argv for h in homes):
            continue
        if name == "git":
            if git_reads_only(argv):
                cmd = _replay_cmd(cwd, argv, root)
                if cmd not in gits:
                    gits.append(cmd)
                continue
            progs.add(f"git {git_subcommand(argv)[0] or ''}".strip())
            continue
        progs.add(name)
    return sorted(progs), gits


def git_replay(cmds: list[list[str]], root: str) -> list[str]:
    import hashlib
    import subprocess

    out = []
    forms = sorted({f.encode() for f in _root_forms(root)}, key=len, reverse=True)
    for cmd in cmds:
        cmd = [a.replace(ROOT_MARK, os.path.normpath(root), 1) for a in cmd]
        cwd, argv = cmd[0], cmd[1:]
        try:
            done = subprocess.run(argv, cwd=cwd if os.path.isdir(cwd) else None, capture_output=True, timeout=60)
            text = done.stdout
            for form in forms:
                text = text.replace(form, ROOT_MARK.encode())
            out.append(hashlib.sha256(f"{done.returncode}\0".encode() + text).hexdigest())
        except (OSError, subprocess.SubprocessError) as exc:
            out.append(f"unavailable:{type(exc).__name__}")
    return out


def _skip_prefixes(root: str) -> tuple[str, ...]:
    import tempfile

    out = {
        "/dev/",
        "/proc/",
        "/sys/",
        "/System/",
        "/usr/",
        "/Library/",
        "/opt/",
        "/etc/",
        "/private/etc/",
        "/bin/",
        "/sbin/",
        "/Applications/",
        "/private/var/",
        "/var/",
        "/tmp/",
        "/private/tmp/",
        os.path.expanduser("~/Library/"),
    }
    for p in (tempfile.gettempdir(), sys.prefix, sys.base_prefix, sys.exec_prefix):
        if p:
            out.add(os.path.normpath(p) + os.sep)
            out.add(os.path.realpath(p) + os.sep)
    return tuple(sorted(out))


_ROOT_FORMS: dict[str, tuple[str, ...]] = {}


def _root_forms(root: str) -> tuple[str, ...]:
    if root not in _ROOT_FORMS:
        _ROOT_FORMS[root] = tuple(dict.fromkeys((os.path.normpath(root), os.path.realpath(root))))
    return _ROOT_FORMS[root]


def keep(path: str, root: str, skip: tuple[str, ...]) -> str | None:
    p = os.path.normpath(path)
    rel = None
    for r in _root_forms(root):
        if p == r:
            rel = "."
        elif p.startswith(r + os.sep):
            rel = p[len(r) + 1 :]
        if rel is not None:
            break
    parts = (rel or p).split(os.sep)
    if (
        ".cache" in parts
        or LITTER_NAMES & set(parts)
        or "site-packages" in parts
        or ".git" in parts[:-1]
        or (".git" in parts and parts[-1] != ".git")
    ):
        return None
    if rel is not None:
        if rel == "external/model-railroad-skills" or rel.startswith("external/model-railroad-skills/"):
            return None
        return rel
    if p.startswith(skip) or p + os.sep in skip:
        return None
    real = os.path.realpath(p)
    if real != p and (real.startswith(skip) or real + os.sep in skip):
        return None
    return p


def sha_file(p: str) -> str:
    import hashlib

    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def listing(p: str) -> str | None:
    import hashlib

    try:
        names = sorted(n for n in os.listdir(p) if n not in LITTER_NAMES and not n.endswith(".pyc"))
    except OSError:
        return None
    return hashlib.sha256("\0".join(names).encode("utf-8", "surrogateescape")).hexdigest()


def kind_of(p: str) -> str:
    if os.path.isdir(p):
        return "d"
    try:
        return f"f:{os.stat(p).st_size}"
    except OSError:
        return "-"


def read_set(t: Trace, root: str) -> dict[str, list[str]]:
    skip = _skip_prefixes(root)

    def names(paths: Iterable[str]) -> set[str]:
        return {n for n in (keep(p, root, skip) for p in paths) if n is not None}

    files = names(t.reads)
    missing = names(t.misses) - files
    dirs = names(t.listed)
    present = {n for n in names(t.present) if n not in files and n not in dirs} - missing
    return {"files": sorted(files), "missing": sorted(missing), "dirs": sorted(dirs), "present": sorted(present)}


def _abs(name: str, root: str) -> str:
    return name if os.path.isabs(name) else os.path.join(root, name)


def hash_entries(rs: dict[str, list[str]], root: str, hasher: _Hasher | None = None) -> dict[str, dict[str, str]]:
    hasher = hasher or sha_file
    out: dict[str, dict[str, str]] = {"files": {}, "missing": {}, "dirs": {}, "present": {}}
    for n in rs["files"]:
        p = _abs(n, root)
        out["files"][n] = hasher(p) if os.path.isfile(p) else kind_of(p)
    for n in rs["missing"]:
        out["missing"][n] = kind_of(_abs(n, root))
    for n in rs["dirs"]:
        out["dirs"][n] = listing(_abs(n, root)) or kind_of(_abs(n, root))
    for n in rs["present"]:
        out["present"][n] = kind_of(_abs(n, root))
    return out


def _modified_since(names: list[str], root: str, since: int) -> list[str]:
    late = []
    for n in names:
        try:
            if os.stat(_abs(n, root)).st_mtime_ns >= since:
                late.append(n)
        except OSError:
            late.append(n)
    return late


def changed_since(t: Trace, rs: dict[str, list[str]], root: str, extra_files: Iterable[str] = ()) -> list[str]:
    since = t.started_ns
    if since is None:
        return ["(no start time)"]
    skip = _skip_prefixes(root)
    written = {n for n in (keep(p, root, skip) for p in t.writes) if n is not None}
    late = _modified_since([n for n in [*rs["files"], *extra_files] if n not in written], root, since)
    holders = {os.path.dirname(w) or "." for w in written} | written
    as_listed = {n: v for n, v in ((keep(p, root, skip), v) for p, v in t.listed_as.items()) if n is not None}
    for n in rs["dirs"]:
        if n in holders:
            continue
        p = _abs(n, root)
        if as_listed.get(n) not in (None, listing(p) or kind_of(p)):
            late.append(n)
    seen = {n: v for n, v in ((keep(p, root, skip), v) for p, v in t.present.items()) if n is not None}
    for n in rs["missing"]:
        if n not in written and kind_of(_abs(n, root)) != "-":
            late.append(n)
    for n in rs["present"]:
        if n not in written and n not in holders and seen.get(n) not in (None, kind_of(_abs(n, root))):
            late.append(n)
    return late


def make_stamp(key: str, t: Trace, root: str, hasher: _Hasher | None = None, **meta: object) -> dict:
    rs = read_set(t, root)
    return {
        "version": VERSION,
        "key": key,
        **meta,
        "state": hash_entries(rs, root, hasher),
        "which": [list(w) for w in sorted(t.which)],
    }


def mismatch(stamp: dict | None, key: str, root: str, hasher: _Hasher | None = None) -> str | None:
    if not stamp or stamp.get("version") != VERSION:
        return "no traced stamp"
    if stamp.get("key") != key:
        return "the code, command, interpreter, plugin or environment changed"
    import shutil

    for name, found in stamp.get("which") or ():
        now = shutil.which(name) or ""
        if now != found:
            return f"shutil.which({name!r}) finds {now or 'nothing'} now, not {found or 'nothing'}"
    st = stamp.get("state") or {}
    rs = {k: sorted(st.get(k) or {}) for k in ("files", "missing", "dirs", "present")}
    now = hash_entries(rs, root, hasher)
    for k, label in (("files", "read"), ("missing", "absent"), ("dirs", "listed"), ("present", "stat'ed")):
        for n, v in (st.get(k) or {}).items():
            if now[k].get(n) != v:
                return f"{label} {n} changed"
    return None


def load(path: str | os.PathLike[str]) -> dict | None:
    import json

    try:
        with open(path, encoding="utf-8") as f:
            stamp: dict = json.loads(f.read())
            return stamp
    except (OSError, ValueError):
        return None


def save(path: str | os.PathLike[str], stamp: dict) -> None:
    import json

    os.makedirs(os.path.dirname(os.fspath(path)), exist_ok=True)
    tmp = f"{os.fspath(path)}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(stamp, f, sort_keys=True)
    os.replace(tmp, path)


def snapshot(root: str | os.PathLike[str], *parts: str) -> str:
    import hashlib
    import subprocess

    def run(*a: str) -> str:
        try:
            r = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return "unavailable"
        return r.stdout.strip() if r.returncode == 0 else f"failed:{r.returncode}"

    text = "\0".join(
        (run("rev-parse", "HEAD"), run("rev-parse", "origin/main"), run("merge-base", "HEAD", "origin/main"), *parts)
    )
    return hashlib.sha256(text.encode()).hexdigest()
