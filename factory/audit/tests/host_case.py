"""Keeps a test off the host's own state (ps, lsof, git worktree list, sockets), no tests (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import unittest
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from types import ModuleType
from unittest import mock

HOST_PROGRAMS = frozenset({"ps", "lsof"})


class HostTouched(AssertionError):
    pass


def _argv(args: object) -> list[str]:
    if isinstance(args, (str, bytes, os.PathLike)):
        return os.fsdecode(args).split()
    return [os.fsdecode(a) for a in args]  # type: ignore[attr-defined]


def host_call(argv: Sequence[str], worktree_list: bool) -> str | None:
    name = os.path.basename(argv[0]) if argv else ""
    if name in HOST_PROGRAMS:
        return name
    if name == "git" and not worktree_list and "worktree" in argv and "list" in argv[list(argv).index("worktree") :]:
        return "git worktree list"
    return None


@contextmanager
def no_host(worktree_list: bool = False) -> Iterator[list[str]]:
    touched: list[str] = []
    real = subprocess.Popen

    class Guarded(real):  # type: ignore[misc, valid-type]
        def __init__(self, args, *rest, **kw):  # noqa: ANN001
            what = host_call(_argv(args), worktree_list)
            if what is not None:
                touched.append(what)
                raise HostTouched(f"the test ran {what} on the host")
            super().__init__(args, *rest, **kw)

    def connect(address, *rest, **kw):  # noqa: ANN001
        touched.append(f"socket {address}")
        raise HostTouched(f"the test opened a socket to {address}")

    # why: the code under test may catch the error; the list still fails the test at the end of the block
    with mock.patch.object(subprocess, "Popen", Guarded), mock.patch.object(socket, "create_connection", connect):
        yield touched
    if touched:
        raise HostTouched(f"the test read the host: {', '.join(touched)}")


@contextmanager
def fake_worktrees(
    orient: ModuleType, trees: Sequence[tuple], gone: Callable[[str], bool] = lambda reason: False, main: str = ""
) -> Iterator[None]:
    real = orient.load_worktrees_module

    def load() -> ModuleType:
        wt = real()
        wt.worktrees = lambda cwd=None: [wt.Worktree(*t) for t in trees]
        wt.lock_session_gone = gone
        return wt

    # why: main_state reads the host's main checkout (its worktree list, how far behind origin/main it is)
    with (
        mock.patch.object(orient, "load_worktrees_module", load),
        mock.patch.object(orient, "main_state", lambda root: main),
        mock.patch.object(orient, "failed_steps", lambda last: ""),
        no_host(),
    ):
        yield


def fake_scan(test: unittest.TestCase, cwds: Sequence[tuple[int, str]] = ()) -> None:
    busy = sys.modules["worktree_list"]  # why: Busy.scan() calls this module's process_cwds; worktrees.py imports it
    patcher = mock.patch.object(busy, "process_cwds", return_value=list(cwds))
    patcher.start()
    test.addCleanup(patcher.stop)
    listing = mock.patch.object(busy, "list_processes", return_value={})  # why: the own-shell check lists processes too
    listing.start()
    test.addCleanup(listing.stop)


def hermetic(test: unittest.TestCase, cwds: Sequence[tuple[int, str]] = (), worktree_list: bool = True) -> None:
    fake_scan(test, cwds)
    # why: a sweep test lists the worktrees of its own temporary repo
    guard = no_host(worktree_list=worktree_list)
    guard.__enter__()
    test.addCleanup(guard.__exit__, None, None, None)
