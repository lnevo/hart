from __future__ import annotations

import os
import sys

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable
    from types import FrameType
    from typing import Any

    Args = tuple[Any, ...]

LOG_ENV, ROOT_ENV, TOKEN_ENV, PATH_ENV = "HART_TRACE_LOG", "HART_TRACE_ROOT", "HART_TRACE_SPAWN", "HART_TRACE_PATH"


_state: dict = {}


def install() -> bool:
    log, root = os.environ.get(LOG_ENV), os.environ.get(ROOT_ENV)
    if not log or not root or _state:
        return False
    import threading
    import time

    fd = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    now = time.time_ns()
    _state.update(
        fd=fd,
        root=os.path.normpath(root) + os.sep,
        pid=os.getpid(),
        n=0,
        lock=threading.Lock(),
        last_popen=None,
        prefix=getattr(sys, "pycache_prefix", None),
        busy=threading.local(),
        born=now,
    )
    argv = list(getattr(sys, "orig_argv", None) or sys.argv or [""])
    _write("s", f"{os.getppid()}\t{os.environ.get(TOKEN_ENV, '')}\t{now}\t{_words(argv)}")
    os.register_at_fork(after_in_child=_after_fork)
    _patch_stat()
    _patch_which()
    if _runs_unittest(argv):
        _patch_skips()
    sys.addaudithook(_hook)
    return True


def _runs_unittest(argv: list[str]) -> bool:
    return any(a == "-m" and argv[i + 1 : i + 2] == ["unittest"] for i, a in enumerate(argv))


def _after_fork() -> None:
    import time

    _state["pid"], _state["born"], _state["n"] = os.getpid(), time.time_ns(), 0
    _write("s", f"{os.getppid()}\tfork\t0\tfork")


def _words(argv: Any) -> str:
    try:
        words = [os.fsdecode(a) for a in (argv if isinstance(argv, (list, tuple)) else [argv])]
    except Exception:  # noqa: BLE001
        words = [repr(argv)]
    return "\t".join(w.replace("\t", " ").replace("\n", " ") for w in words)


def _write(kind: str, data: str) -> None:
    try:
        os.write(_state["fd"], f"{_state['pid']}\t{kind}\t{data}\n".encode("utf-8", "surrogateescape"))
    except OSError:
        pass


def _path(path: object, dir_fd: int | None = None) -> str | None:
    if dir_fd is not None or isinstance(path, int):
        return None
    try:
        p = os.fsdecode(path) if isinstance(path, (str, bytes, os.PathLike)) else None
    except Exception:  # noqa: BLE001 - an odd argument is no path
        return None
    if not p:
        return None
    return os.path.normpath(os.path.join(os.getcwd(), p)) if not os.path.isabs(p) else os.path.normpath(p)


def _source_of_pyc(p: str) -> str:
    if not p.endswith(".pyc"):
        return p
    folder, name = os.path.split(p)
    stem = name.split(".", 1)[0]
    if os.path.basename(folder) == "__pycache__":
        return os.path.join(os.path.dirname(folder), stem + ".py")
    prefix = _state.get("prefix")
    if prefix and p.startswith(os.path.normpath(prefix) + os.sep):
        return os.path.join(folder[len(os.path.normpath(prefix)) :] or os.sep, stem + ".py")
    return p


def _hook(event: str, args: Args) -> None:
    if event not in _EVENTS:
        return
    busy = _state["busy"]
    if getattr(busy, "on", False):
        return
    busy.on = True
    try:
        _EVENTS[event](args)
    except Exception as err:  # noqa: BLE001
        try:
            said = f"{type(err).__name__}: {err}"
        except Exception:  # noqa: BLE001
            said = type(err).__name__
        _write("e", _words([event, said]))
    finally:
        busy.on = False


def _on_open(args: Args) -> None:
    path, mode, flags = args
    p = _path(path)
    if p is None:
        return
    if isinstance(mode, str):
        writes, reads = any(c in mode for c in "wax+"), "r" in mode
    else:
        flags = flags if isinstance(flags, int) else 0
        acc = flags & (os.O_RDONLY | os.O_WRONLY | os.O_RDWR)
        writes = acc != os.O_RDONLY or bool(flags & (os.O_CREAT | os.O_TRUNC))
        reads = acc == os.O_RDONLY or (acc == os.O_RDWR and not flags & os.O_TRUNC)
    if writes:
        _write("w", p)
    if reads:
        p = _source_of_pyc(p)
        if os.path.isdir(p):
            _write_listing(p)
        elif os.path.exists(p):
            code = _opened_as_code()
            real = os.path.realpath(p)
            for q in (p, real) if real != p else (p,):
                _write("c" if code else "r", q)
        else:
            _write("m", p)


_IMPORTLIB = ("<frozen importlib._bootstrap_external>", os.path.join("importlib", "_bootstrap_external.py"))


def _opened_as_code(frame: FrameType | None = None) -> bool:
    f: FrameType | None = frame if frame is not None else sys._getframe(1)
    while frame is None and f is not None and f.f_code.co_filename == __file__:
        f = f.f_back
    if f is None:
        return True
    name, file, up = f.f_code.co_name, f.f_code.co_filename, f.f_back
    if file.endswith(_IMPORTLIB) and name == "get_data":
        return up is not None and up.f_code.co_filename.endswith(_IMPORTLIB) and up.f_code.co_name == "get_code"
    if name == "_get_code_from_file" and (file == "<frozen runpy>" or os.path.basename(file) == "runpy.py"):
        return True
    if file == "<frozen zipimport>" or os.path.basename(file) == "zipimport.py":
        return True
    return (
        name == "open"
        and os.path.basename(file) == "tokenize.py"
        and up is not None
        and (up.f_code.co_filename == "<frozen linecache>" or os.path.basename(up.f_code.co_filename) == "linecache.py")
    )


def _on_list(args: Args) -> None:
    p = _path(args[0] if args and args[0] is not None else ".")
    if p is not None:
        _write_listing(p)


def _write_listing(p: str) -> None:
    _write("d", f"{p}\t{listing(p) or kind_of(p)}")


def _on_glob(args: Args) -> None:
    pattern, root_dir = args[0], (args[2] if len(args) > 2 else None)
    if isinstance(pattern, (str, bytes)):
        pattern = os.fsdecode(pattern)
        head = pattern.split("*", 1)[0].split("?", 1)[0].split("[", 1)[0]
        folder = os.path.dirname(head) or "."
        p = _path(os.path.join(os.fsdecode(root_dir), folder) if root_dir else folder)
        if p is not None:
            _write_listing(p)


def _on_write(args: Args) -> None:
    for a in args[:2]:
        p = _path(a)
        if p is not None:
            _write("w", p)


def _on_remove(args: Args) -> None:
    _on_write(args[:1])


def _spawn(argv: object, cwd: object, env: object) -> None:
    with _state["lock"]:
        _state["n"] += 1
        token = f"{_state['pid']}:{_state['born']}:{_state['n']}"
    target = env if isinstance(env, dict) else (os.environ if env is None else None)
    if target is not None:
        try:
            target[TOKEN_ENV] = token
        except (OSError, ValueError):
            pass
    here = _path(cwd) if cwd is not None else os.getcwd()
    _write("x", f"{token}\t{here or ''}\t{_words(argv)}")


def _on_popen(args: Args) -> None:
    executable, argv, cwd, env = args
    words = list(argv) if isinstance(argv, (list, tuple)) else [argv]
    _state["last_popen"] = words
    _spawn(words, cwd, env)


def _on_posix_spawn(args: Args) -> None:
    path, argv, env = args[:3]
    if _state.get("last_popen") is not None and list(argv) == _state["last_popen"]:
        _state["last_popen"] = None
        return
    _spawn(list(argv), None, env)


def _on_system(args: Args) -> None:
    _spawn(["sh", "-c", os.fsdecode(args[0])], None, None)


def _on_exec(args: Args) -> None:
    path, argv, env = args[:3]
    _spawn(list(argv), None, env)


def _on_spawn(args: Args) -> None:
    mode, path, argv, env = args[:4]
    _spawn(list(argv), None, env)


_EVENTS = {
    "open": _on_open,
    "os.listdir": _on_list,
    "os.scandir": _on_list,
    "glob.glob/2": _on_glob,
    "os.rename": _on_write,
    "os.replace": _on_write,
    "os.remove": _on_remove,
    "os.rmdir": _on_remove,
    "shutil.rmtree": _on_remove,
    "subprocess.Popen": _on_popen,
    "os.posix_spawn": _on_posix_spawn,
    "os.system": _on_system,
    "os.exec": _on_exec,
    "os.spawn": _on_spawn,
}


def _patch_stat() -> None:
    real_stat, real_lstat = os.stat, os.lstat

    def wrap(real: Callable[..., os.stat_result]) -> Callable[..., os.stat_result]:
        def probe(
            path: object, *args: object, dir_fd: int | None = None, follow_symlinks: bool = True
        ) -> os.stat_result:
            try:
                st = (
                    real(path, *args, dir_fd=dir_fd, follow_symlinks=follow_symlinks)
                    if real is real_stat
                    else real(path, *args, dir_fd=dir_fd)
                )
            except FileNotFoundError:
                _note_probe(path, dir_fd, None)
                raise
            except NotADirectoryError:
                _note_probe(path, dir_fd, None)
                raise
            _note_probe(path, dir_fd, st)
            return st

        setattr(probe, "__wrapped__", real)
        probe.__name__ = real.__name__
        probe.__doc__ = real.__doc__
        return probe

    os.stat, os.lstat = wrap(real_stat), wrap(real_lstat)


def _patch_which() -> None:
    import shutil

    real, start_path = shutil.which, os.environ.setdefault(PATH_ENV, os.environ.get("PATH", ""))

    def which(cmd: str, mode: int = os.F_OK | os.X_OK, path: str | None = None) -> str | None:
        found = real(cmd, mode, path)
        try:
            if (
                path is None
                and mode == os.F_OK | os.X_OK
                and isinstance(cmd, str)
                and os.environ.get("PATH", "") == start_path
            ):
                _write("h", _words([cmd, found or ""]))
        except ValueError:
            pass
        return found

    setattr(which, "__wrapped__", real)
    which.__doc__ = real.__doc__
    setattr(shutil, "which", which)


def _patch_skips() -> None:
    import unittest.result

    real = unittest.result.TestResult.addSkip

    def add_skip(self: unittest.result.TestResult, test: unittest.TestCase, reason: str) -> None:
        try:
            _write("k", _words([test.id(), str(reason)]))
        except (AttributeError, ValueError):
            pass
        return real(self, test, reason)

    setattr(unittest.result.TestResult, "addSkip", add_skip)


def _note_probe(path: object, dir_fd: int | None, st: os.stat_result | None) -> None:
    busy = _state["busy"]
    if getattr(busy, "on", False):
        return
    busy.on = True
    try:
        p = _path(path, dir_fd)
        if p is not None:
            if st is None:
                _write("m", p)
            else:
                import stat as _st

                _write("p", f"{'d' if _st.S_ISDIR(st.st_mode) else f'f:{st.st_size}'}\t{p}")
    except (OSError, ValueError):
        pass
    finally:
        busy.on = False


HOOK_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trace_hook")
PARTS = ("traced_read",)
HOOK_FILES = (
    "factory/audit/traced.py",
    *(f"factory/audit/{p}.py" for p in PARTS),
    "factory/audit/trace_hook/sitecustomize.py",
    "factory/audit/trace_hook/hook_chain.py",
)


def _import_part(stem: str) -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, f"{stem}.py")
    if not os.path.isfile(path):
        raise ImportError(f"traced: its part {path} is missing")
    mod = sys.modules.get(stem)
    if mod is None:
        mod = _load_part(stem, path)
    got = os.path.dirname(os.path.abspath(getattr(mod, "__file__", None) or ""))
    if os.path.normcase(os.path.realpath(got)) != os.path.normcase(os.path.realpath(here)):
        raise ImportError(f"traced: its part {stem} was imported from {got}, not from {here}")


def _load_part(stem: str, path: str) -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location(stem, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"traced: its part {path} cannot be loaded")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[stem] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(stem, None)
        raise
    return mod


_import_part("traced_read")
from traced_read import (  # noqa: E402,F401
    GIT_READ,
    GIT_READ_IF,
    LITTER_NAMES,
    PYTHON_NAME,
    ROOT_MARK,
    RUNNER_PID,
    VERSION,
    _ROOT_FORMS,
    Trace,
    _abs,
    _modified_since,
    _replay_cmd,
    _root_forms,
    _skip_prefixes,
    changed_since,
    git_replay,
    git_reads_only,
    git_subcommand,
    hash_entries,
    keep,
    kind_of,
    listing,
    load,
    make_stamp,
    mismatch,
    parse,
    problem,
    program,
    read_set,
    save,
    sha_file,
    snapshot,
    traced_spawns,
    untraced,
)
