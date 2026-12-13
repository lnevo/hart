"""factory/agent/housekeeping.py: the branch prune, the land job's sweep call, the launchd agent and make housekeeping.

Temporary repos stand in for hart; the sweep and prune scripts are stubs that write down how they were called, and
launchctl is never run."""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
DRY_MAKE = ["make", "--no-print-directory", "-n", "-C", str(ROOT), "PY=python3"]
hartlib.root.use("factory/agent")


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


HK = _load("hart_housekeeping_test", ROOT / "factory/agent/housekeeping.py")


def git(*args: str, cwd: str | Path) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


def new_repo(base: Path) -> Path:
    """A clone of a bare origin, on main with one commit."""
    origin, repo = base / "origin.git", base / "repo"
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=base)
    git("clone", "-q", str(origin), str(repo), cwd=base)
    git("config", "user.email", "t@example.invalid", cwd=repo)
    git("config", "user.name", "t", cwd=repo)
    git("checkout", "-q", "-b", "main", cwd=repo)
    git("commit", "-q", "--allow-empty", "-m", "init", cwd=repo)
    git("push", "-q", "origin", "main", cwd=repo)
    return repo


PYTHON3_SHIM = """#!/bin/sh
echo "$*" >> "$SHIM_LOG"
case "$1" in
  factory/agent/land.py) exit "${RC_land:-0}" ;;
  factory/agent/housekeeping.py) exit "${RC_housekeeping:-0}" ;;
  factory/agent/reconcile.py) exit "${RC_reconcile:-0}" ;;
esac
exit 99
"""


def run_recipe(case: unittest.TestCase, args: list[str], codes: dict[str, int]) -> tuple[int, list[str]]:
    recipe = subprocess.run([*DRY_MAKE, *args], check=True, capture_output=True, text=True).stdout
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        shim = base / "python3"
        shim.write_text(PYTHON3_SHIM)
        shim.chmod(0o755)
        log = base / "calls.log"
        env = {**os.environ, "PATH": f"{base}{os.pathsep}{os.environ['PATH']}", "SHIM_LOG": str(log)}
        env.update({"RC_" + script.removesuffix(".py"): str(code) for script, code in codes.items()})
        done = subprocess.run(["sh", "-c", recipe], cwd=base, env=env, capture_output=True, text=True)
        calls = log.read_text().splitlines() if log.exists() else []
    case.assertNotIn(99, [done.returncode], done.stderr)
    return done.returncode, calls


class Branches(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(os.path.realpath(tmp.name))
        self.repo = new_repo(self.base)
        repo = self.repo
        git("branch", "agent/claude/merged", cwd=repo)  # on origin/main already
        git("checkout", "-q", "-b", "agent/claude/unmerged", cwd=repo)
        git("commit", "-q", "--allow-empty", "-m", "work nowhere else", cwd=repo)
        git("checkout", "-q", "main", cwd=repo)
        git("worktree", "add", "-q", "-b", "agent/claude/in-tree", str(self.base / "in-tree"), cwd=repo)

    def branches(self) -> set[str]:
        return set(git("for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=self.repo).splitlines())

    def test_merged_deleted_unmerged_and_worktree_branches_kept(self) -> None:
        ok, lines = HK.prune_branches(self.repo, dry_run=False)
        self.assertTrue(ok, lines)
        self.assertEqual(self.branches(), {"main", "agent/claude/unmerged", "agent/claude/in-tree"})
        self.assertIn("deleted agent/claude/merged", lines)
        self.assertEqual(lines[-1], "branches: deleted 1, refused 0, kept 1 merged ones a worktree has out")

    def test_dry_run_deletes_nothing(self) -> None:
        before = self.branches()
        ok, lines = HK.prune_branches(self.repo, dry_run=True)
        self.assertTrue(ok)
        self.assertEqual(self.branches(), before)
        self.assertEqual(
            lines,
            ["would delete agent/claude/merged", "branches: would delete 1, keep 1 merged ones a worktree has out"],
        )

    def test_a_refusal_is_a_line_and_the_branch_stays(self) -> None:
        # merged into origin/main, but the main checkout's main lags it and the branch has no upstream: -d refuses
        git("commit", "-q", "--allow-empty", "-m", "newer main", cwd=self.repo)
        git("push", "-q", "origin", "main", cwd=self.repo)
        git("branch", "agent/claude/lagging", cwd=self.repo)
        git("reset", "-q", "--hard", "HEAD~1", cwd=self.repo)
        ok, lines = HK.prune_branches(self.repo, dry_run=False)
        self.assertTrue(ok)
        self.assertIn("agent/claude/lagging", self.branches())
        self.assertTrue(any(line.startswith("kept agent/claude/lagging: ") for line in lines), lines)
        self.assertEqual(lines[-1], "branches: deleted 1, refused 1, kept 1 merged ones a worktree has out")


STUB = """import sys
from pathlib import Path
with open(Path(__file__).resolve().parents[2] / "calls.txt", "a") as out:
    out.write(Path(__file__).name + " " + " ".join(sys.argv[1:]) + "\\n")
print("stub line from " + Path(__file__).name)
sys.exit({code})
"""


HARTLIB = "tools/hartlib/src"  # why: a script finds its checkout through hartlib (tools/AGENTS.md)


def module_files(folder: str, name: str) -> list[str]:
    parts = name.split(".")
    leaf = next(
        (f for f in (f"{'/'.join(parts)}.py", f"{'/'.join(parts)}/__init__.py") if (ROOT / folder / f).is_file()), ""
    )
    if not leaf:
        return []
    packages = [f"{'/'.join(parts[:i])}/__init__.py" for i in range(1, len(parts))]
    return [f"{folder}/{f}".removeprefix("./") for f in [leaf, *packages] if (ROOT / folder / f).is_file()]


def scripts_and_their_folders_modules(*rels: str) -> set[str]:
    # why: sys.path is one list for the process, so a folder any walked file passes to hartlib.root.use serves all
    path = [*(Path(r).parent.as_posix() for r in rels), ".", HARTLIB]
    todo, found = list(rels), set()
    waiting: list[tuple[str, str]] = []
    while todo or waiting:
        if not todo:
            retry = [(rel, name, files) for rel, name in waiting if (files := resolve(rel, name, path))]
            if not retry:
                rel, name = waiting[0]
                raise ImportError(
                    f"{rel} imports {name}: no module of the scripts' folders, a folder a walked script passes to "
                    f"hartlib.root.use, the repo root, {HARTLIB} or the standard library"
                )
            waiting = [w for w in waiting if w not in [(r, n) for r, n, _ in retry]]
            todo += [f for _, _, files in retry for f in files]
            continue
        rel = todo.pop()
        if rel in found:
            continue
        found.add(rel)
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        path += [
            arg.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "hartlib.root.use"
            for arg in node.args
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value not in path
        ]  # why: hartlib.root.use("factory/status") is how a script reaches another folder (tools/AGENTS.md)
        for node in ast.walk(tree):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module]
                if isinstance(node, ast.ImportFrom) and node.module and not node.level
                else []
            )
            for name in names:
                if files := resolve(rel, name, path):
                    todo += files
                elif name.split(".")[0] not in sys.stdlib_module_names | {"__future__"}:
                    waiting.append((rel, name))  # why: a file walked later may pass the folder that holds it
    return found


def resolve(rel: str, name: str, path: list[str]) -> list[str]:
    for folder in [Path(rel).parent.as_posix(), *path]:
        if files := module_files(folder, name):
            return files
    return []


def dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def age(worktree: Path, seconds: float) -> None:
    """Make the worktree look untouched for `seconds`: its git files (HEAD, index) and its folder."""
    gitdir = Path(git("rev-parse", "--path-format=absolute", "--git-dir", cwd=worktree))
    then = time.time() - seconds
    for path in (gitdir / "HEAD", gitdir / "index", worktree):
        if path.exists():
            os.utime(path, (then, then))


class Locks(unittest.TestCase):
    """Only a lock that still binds goes to the sweep as --keep; a dead session's lock is the sweep's to judge."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(os.path.realpath(tmp.name))
        self.repo = new_repo(self.base)

    def tree(self, name: str, pid: int) -> Path:
        path = self.base / ".claude-worktrees" / name
        git("worktree", "add", "-q", "--detach", str(path), "main", cwd=self.repo)
        git("worktree", "lock", "--reason", f"claude agent {name} (pid {pid})", str(path), cwd=self.repo)
        return path

    def test_a_live_lock_is_kept_and_a_dead_idle_one_is_not(self) -> None:
        live = self.tree("wt-live", os.getpid())
        dead = self.tree("wt-dead", dead_pid())
        age(dead, 2 * 3600)
        self.assertEqual(HK.locked_paths(self.repo), [str(live)])

    def test_a_dead_lock_still_in_use_is_kept(self) -> None:
        fresh = self.tree("wt-fresh", dead_pid())  # touched now: inside LOCK_IDLE
        self.assertEqual(HK.locked_paths(self.repo), [str(fresh)])

    def test_a_live_agent_lock_is_left_to_the_sweep(self) -> None:
        self.tree("agent-live", os.getpid())  # the sweep keeps it unless merged, clean and unused (worktree_busy)
        self.assertEqual(HK.locked_paths(self.repo), [])

    def test_the_real_sweep_removes_a_dead_idle_locked_worktree_and_keeps_a_live_one(self) -> None:
        for rel in scripts_and_their_folders_modules("factory/agent/worktrees.py", "factory/repo/orient.py"):
            (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, self.repo / rel)
        (self.repo / "factory/agent/progress_prune.py").write_text("", encoding="utf-8")  # nothing to prune here
        shutil.copy(ROOT / "factory/agent/housekeeping.py", self.repo / "factory/agent/housekeeping.py")
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        (bin_dir / "gh").write_text("#!/bin/sh\necho '[]'\n", encoding="utf-8")  # no PRs, open or merged
        (bin_dir / "gh").chmod(0o755)
        live = self.tree("agent-live", os.getpid())
        dead = self.tree("agent-dead", dead_pid())
        age(dead, 2 * 3600)
        age(live, 2 * 3600)
        with mock.patch.dict(os.environ, {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}):
            ok, lines = HK.tidy(self.repo, False)
        self.assertTrue(ok, lines)
        self.assertFalse(dead.exists(), lines)
        self.assertTrue(live.exists(), lines)
        self.assertIn("no stale claim line", lines)  # the drop-stale step ran from the copied orient.py


class Siblings(unittest.TestCase):
    def test_the_sweep_test_copies_each_module_the_scripts_import_from_their_folders(self) -> None:
        got = scripts_and_their_folders_modules("factory/agent/worktrees.py", "factory/repo/orient.py")
        self.assertLessEqual(
            {
                "factory/agent/worktree_rules.py",
                "factory/agent/worktree_busy.py",
                "factory/repo/orient_overlap.py",
                "factory/repo/orient_pages.py",
                "factory/agent/eta.py",
                "tools/hartlib/src/hartlib/__init__.py",
                "tools/hartlib/src/hartlib/root.py",
            },
            got,
        )
        self.assertNotIn("tools/ops/os.py", got)

    def test_an_import_from_neither_the_folder_nor_the_standard_library_fails_loudly(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / "tools") as d:
            (Path(d) / "s.py").write_text("import os\nimport not_a_module_here\n", encoding="utf-8")
            with self.assertRaisesRegex(ImportError, "imports not_a_module_here"):
                scripts_and_their_folders_modules(Path(d).relative_to(ROOT).as_posix() + "/s.py")

    def test_a_folder_given_to_hartlib_root_use_resolves_its_imports(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / "tools") as d:
            body = "import hartlib.root\n\ndef f():\n    hartlib.root.use('factory/status')\n    import summary\n"
            (Path(d) / "s.py").write_text(body, encoding="utf-8")
            # why: summary.py imports report_cards_page from factory/agent, which only a caller's use() supplies
            with self.assertRaisesRegex(ImportError, "summary.py imports report_cards_page"):
                scripts_and_their_folders_modules(Path(d).relative_to(ROOT).as_posix() + "/s.py")
            both = body.replace("'factory/status'", "'factory/agent', 'factory/status'")
            (Path(d) / "s.py").write_text(both, "utf-8")
            got = scripts_and_their_folders_modules(Path(d).relative_to(ROOT).as_posix() + "/s.py")
        self.assertIn("factory/status/summary.py", got)
        self.assertIn("factory/agent/report_cards_page.py", got)


class AfterLand(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(os.path.realpath(tmp.name))
        self.root = new_repo(self.base)
        self.locked = self.base / "wt-held"  # not agent-*: an agent lock is the sweep's to judge
        git("worktree", "add", "-q", "-b", "agent/claude/held", str(self.locked), cwd=self.root)
        git("worktree", "lock", "--reason", "claude agent wt-held (pid 1)", str(self.locked), cwd=self.root)
        self.lock = self.base / "cache/housekeeping.lock"
        self.stubs(0)
        patch = mock.patch.object(HK, "fast_forward_main", return_value=(True, []))
        patch.start()
        self.addCleanup(patch.stop)

    def stubs(self, code: int) -> None:
        for name in ("factory/agent/worktrees.py", "factory/agent/progress_prune.py", "factory/repo/orient.py"):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(STUB.format(code=code), encoding="utf-8")

    def calls(self) -> list[str]:
        path = self.root / "calls.txt"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def test_a_landed_branch_goes_to_the_sweep_as_landed(self) -> None:
        HK.after_land(self.root, lock=self.lock, landed="agent/claude/x")
        self.assertEqual(
            self.calls()[0],
            f"worktrees.py sweep --keep {self.root} --keep {self.locked} --landed agent/claude/x --json",
        )

    def test_runs_the_sweep_keeping_locked_worktrees_then_the_prune(self) -> None:
        lines = HK.after_land(self.root, lock=self.lock)
        self.assertEqual(
            self.calls(),
            [
                f"worktrees.py sweep --keep {self.root} --keep {self.locked} --json",
                "orient.py drop-stale",
                "progress_prune.py ",
            ],
        )
        self.assertEqual(
            lines,
            [
                "housekeeping after the merge:",
                "worktree sweep: 1 line(s)",
                "stub line from worktrees.py",
                "stale claims: 1 line(s)",
                "stub line from orient.py",
                "progress prune: 1 line(s)",
                "stub line from progress_prune.py",
            ],
        )

    def test_a_failing_step_is_a_line_and_the_next_still_runs(self) -> None:
        self.stubs(3)
        lines = HK.after_land(self.root, lock=self.lock)
        self.assertIn("worktree sweep: exit 3", lines)
        self.assertIn("progress prune: exit 3", lines)
        self.assertEqual(len(self.calls()), 3)

    def test_never_raises(self) -> None:
        lines = HK.after_land(self.base / "not-a-repo", lock=self.lock)
        self.assertIn("not run", lines[-1], lines)

    def test_a_held_lock_skips_the_run(self) -> None:
        with HK.held(self.lock) as got:
            self.assertTrue(got)
            lines = HK.after_land(self.root, lock=self.lock)
        self.assertEqual(lines, ["housekeeping: another run holds the lock; the hourly run takes the rest"])
        self.assertEqual(self.calls(), [])


class AfterWait(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(os.path.realpath(tmp.name))
        self.root = new_repo(self.base)
        self.landed = self.base / "wt-landed"  # why: the landing session's own worktree, as make land's ROOT
        git("worktree", "add", "-q", "-b", "agent/claude/x", str(self.landed), cwd=self.root)
        self.lock = self.base / "cache/housekeeping.lock"
        (self.root / "factory/agent").mkdir(parents=True)
        (self.root / "factory/agent/worktrees.py").write_text(STUB.format(code=0), encoding="utf-8")
        self.state = "MERGED"
        self.gh: list[list[str]] = []
        self.sweep_out: str | None = None  # why: when set, the sweep prints this in place of the stub's line

    def run_fake(self, args, cwd, timeout):
        if args[0] == "gh":
            self.gh.append(list(args))
            out = f'{{"state": "{self.state}", "headRefName": "agent/claude/x"}}'
            return subprocess.CompletedProcess(args, 0, out, "")
        if self.sweep_out is not None and str(args[1]).endswith("worktrees.py"):
            return subprocess.CompletedProcess(args, 0, self.sweep_out, "")
        return HK.run_cmd(args, cwd, timeout)

    def calls(self) -> list[str]:
        path = self.root / "calls.txt"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def test_the_landing_worktree_is_not_kept_when_the_caller_has_left_it(self) -> None:
        lines = HK.after_wait(5, [str(self.root)], root=self.landed, run=self.run_fake, lock=self.lock)
        self.assertEqual(self.gh, [["gh", "pr", "view", "5", "--json", "state,headRefName"]])
        self.assertEqual(
            self.calls(), [f"worktrees.py sweep --keep {self.root} --keep {self.root} --landed agent/claude/x"]
        )
        self.assertEqual(lines, ["landed sweep: 1 line(s)", "stub line from worktrees.py"])

    def test_a_caller_inside_the_landed_worktree_keeps_it_and_is_told(self) -> None:
        here = str(self.landed / "sub")
        lines = HK.after_wait(5, [here], root=self.landed, run=self.run_fake, lock=self.lock)
        self.assertEqual(self.calls(), [f"worktrees.py sweep --keep {self.root} --keep {here} --landed agent/claude/x"])
        self.assertIn(
            f"landed sweep: this shell is inside {self.landed}: cd out of it; make wt-sweep then removes it", lines
        )

    def test_the_cd_out_line_follows_a_keep_for_this_session(self) -> None:
        here = str(self.landed / "sub")
        self.sweep_out = f"waiting {self.landed} (agent/claude/x): in use by this session; a later sweep removes it\n"
        lines = HK.after_wait(5, [here], root=self.landed, run=self.run_fake, lock=self.lock)
        self.assertIn(
            f"landed sweep: this shell is inside {self.landed}: cd out of it; make wt-sweep then removes it", lines
        )

    def test_a_worktree_kept_for_another_reason_gets_no_cd_out_line(self) -> None:
        here = str(self.landed / "sub")
        for out in (
            f"waiting {self.landed} (agent/claude/x): locked",
            f"kept {self.landed} (agent/claude/x): merged, but has uncommitted or untracked changes",
            f"kept {self.landed}: git worktree remove refused",
        ):
            with self.subTest(out=out):
                self.sweep_out = out + "\n"
                lines = HK.after_wait(5, [here], root=self.landed, run=self.run_fake, lock=self.lock)
                self.assertEqual(lines, ["landed sweep: 1 line(s)", out])

    def test_a_pr_not_merged_sweeps_nothing(self) -> None:
        self.state = "CLOSED"
        lines = HK.after_wait(5, [str(self.root)], root=self.root, run=self.run_fake, lock=self.lock)
        self.assertEqual(self.calls(), [])
        self.assertIn("not merged", lines[0])

    def test_a_held_lock_skips_it(self) -> None:
        with HK.held(self.lock):
            lines = HK.after_wait(5, [str(self.root)], root=self.root, run=self.run_fake, lock=self.lock)
        self.assertEqual(self.calls(), [])
        self.assertIn("holds the lock", lines[0])

    def test_never_raises(self) -> None:
        lines = HK.after_wait(5, [str(self.root)], root=self.base / "not-a-repo", run=self.run_fake, lock=self.lock)
        self.assertIn("not run", lines[-1], lines)

    def test_make_land_wait_sweeps_only_after_a_merged_and_green_wait(self) -> None:
        for land in (1, 4, 5):
            with self.subTest(land=land):
                rc, calls = run_recipe(self, ["land-wait", "PR=5"], {"land.py": land})
                self.assertEqual(rc, land)
                self.assertEqual(calls, ["factory/agent/land.py 5 --wait"])
        rc, calls = run_recipe(self, ["land-wait", "PR=5"], {})
        self.assertEqual(rc, 0)
        self.assertEqual(
            calls,
            [
                "factory/agent/land.py 5 --wait",
                "factory/agent/housekeeping.py landed 5",
                f"factory/agent/reconcile.py --detach {os.environ['HOME']}/.cache/hart/housekeeping/reconcile-land-5.log",
            ],
        )

    def test_make_land_wait_keeps_the_sweep_code_when_reconcile_fails(self) -> None:
        for codes, want in (({"reconcile.py": 3}, 0), ({"housekeeping.py": 2, "reconcile.py": 3}, 2)):
            with self.subTest(codes=codes):
                rc, calls = run_recipe(self, ["land-wait", "PR=5"], codes)
                self.assertEqual(rc, want)
                self.assertTrue(calls[-1].startswith("factory/agent/reconcile.py --detach "), calls)


class FastForward(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(os.path.realpath(tmp.name))
        self.repo = new_repo(self.base)
        self.tree = self.base / "wt"
        git("worktree", "add", "-q", "-b", "agent/claude/wt", str(self.tree), cwd=self.repo)
        other = self.base / "other"
        git("clone", "-q", str(self.base / "origin.git"), str(other), cwd=self.base)
        for n in (1, 2):
            git(
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@example.invalid",
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                f"merged {n}",
                cwd=other,
            )
        git("push", "-q", "origin", "main", cwd=other)
        self.origin_head = git("rev-parse", "HEAD", cwd=other)
        self.start = git("rev-parse", "HEAD", cwd=self.repo)

    def head(self) -> str:
        return git("rev-parse", "HEAD", cwd=self.repo)

    def test_a_clean_main_checkout_is_fast_forwarded_from_a_worktree(self) -> None:
        self.assertEqual(
            HK.fast_forward_main(self.tree), (True, ["main checkout: fast-forwarded 2 commit(s) to origin/main"])
        )
        self.assertEqual(self.head(), self.origin_head)
        self.assertEqual(HK.fast_forward_main(self.tree), (True, ["main checkout: up to date with origin/main"]))

    def test_untracked_files_do_not_stop_it(self) -> None:
        (self.repo / "note.txt").write_text("x", encoding="utf-8")
        self.assertEqual(
            HK.fast_forward_main(self.tree)[1], ["main checkout: fast-forwarded 2 commit(s) to origin/main"]
        )
        self.assertEqual(self.head(), self.origin_head)

    def test_dry_run_names_the_count_and_moves_nothing(self) -> None:
        self.assertEqual(
            HK.fast_forward_main(self.tree, dry_run=True)[1],
            ["main checkout: would fast-forward 2 commit(s) to origin/main"],
        )
        self.assertEqual(self.head(), self.start)

    def test_a_dirty_checkout_is_left(self) -> None:
        (self.repo / "note.txt").write_text("x", encoding="utf-8")
        git("add", "note.txt", cwd=self.repo)
        self.assertEqual(
            HK.fast_forward_main(self.tree), (True, ["main checkout: not fast-forwarded: has changes to tracked files"])
        )
        self.assertEqual(self.head(), self.start)
        self.assertEqual(
            HK.main_state(self.tree),
            "main checkout: make land and housekeeping will not fast-forward it: has changes to tracked files",
        )

    def test_another_branch_is_left(self) -> None:
        git("checkout", "-q", "-b", "side", cwd=self.repo)
        self.assertEqual(HK.fast_forward_main(self.tree)[1], ["main checkout: not fast-forwarded: on side, not main"])
        self.assertEqual(self.head(), self.start)
        self.assertEqual(
            HK.main_state(self.tree),
            "main checkout: make land and housekeeping will not fast-forward it: on side, not main",
        )

    def test_a_diverged_checkout_is_left(self) -> None:
        git("commit", "-q", "--allow-empty", "-m", "local only", cwd=self.repo)
        local = self.head()
        self.assertEqual(
            HK.fast_forward_main(self.tree)[1],
            ["main checkout: not fast-forwarded: has 1 commit(s) not on origin/main"],
        )
        self.assertEqual(self.head(), local)
        self.assertTrue(HK.main_state(self.tree).endswith("has 1 commit(s) not on origin/main"))

    def test_a_merge_in_progress_is_left(self) -> None:
        merge_head = Path(git("rev-parse", "--absolute-git-dir", cwd=self.repo)) / "MERGE_HEAD"
        merge_head.write_text(self.origin_head + "\n", encoding="utf-8")
        self.assertIn("MERGE_HEAD is present", HK.fast_forward_main(self.tree)[1][0])
        self.assertEqual(self.head(), self.start)

    def test_a_failure_is_one_line_and_not_ok_never_an_exception(self) -> None:
        ok, lines = HK.fast_forward_main(self.base / "not-a-repo")
        self.assertFalse(ok)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("main checkout: not fast-forwarded"), lines)
        self.assertEqual(HK.main_state(self.base / "not-a-repo"), "")

    def test_main_state_counts_from_origin_main_as_last_fetched(self) -> None:
        self.assertEqual(HK.main_state(self.tree), "")
        git("fetch", "-q", "origin", "main", cwd=self.repo)
        self.assertEqual(
            HK.main_state(self.tree),
            "main checkout is 2 behind origin/main; hooks run from it (make land and housekeeping fast-forward it)",
        )

    def test_main_state_says_nothing_when_git_prints_no_count(self) -> None:
        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            if "rev-list" in cmd:
                return subprocess.CompletedProcess(cmd, 0, "garbage\n", "")
            return HK.run_cmd(cmd, cwd, timeout)

        self.assertEqual(HK.main_state(self.tree, run), "")

    def test_a_failed_fetch_makes_the_hourly_run_exit_1(self) -> None:
        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            if "fetch" in cmd:
                return subprocess.CompletedProcess(cmd, 128, "", "no network")
            if cmd[0] == "git":
                return HK.run_cmd(cmd, cwd, timeout)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = HK.run_all(self.tree, False, run, lock=self.base / "lock", log=self.base / "none.log")
        self.assertEqual(code, 1)
        self.assertIn(
            "main checkout: not fast-forwarded (GitCommandError: git fetch failed: no network)",
            out.getvalue().splitlines(),
        )
        self.assertEqual(self.head(), self.start)

    def test_after_land_fast_forwards_first(self) -> None:
        lines = HK.after_land(
            self.tree,
            lock=self.base / "cache/housekeeping.lock",
            run=lambda args, cwd, timeout: (
                HK.run_cmd(args, cwd, timeout) if args[0] == "git" else subprocess.CompletedProcess(args, 0, "", "")
            ),
        )
        self.assertEqual(lines[0], "main checkout: fast-forwarded 2 commit(s) to origin/main")
        self.assertEqual(self.head(), self.origin_head)


class BranchFailures(unittest.TestCase):
    def test_a_git_timeout_is_one_line_and_exit_1_and_the_sweep_lines_still_print(self) -> None:
        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            if cmd[:2] == ["git", "fetch"]:
                raise subprocess.TimeoutExpired(cmd, timeout)
            return subprocess.CompletedProcess(cmd, 0, "swept\n", "")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(os.path.realpath(tmp))
            repo = new_repo(base)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = HK.run_all(repo, False, run, lock=base / "lock", log=base / "none.log")
        lines = out.getvalue().splitlines()
        self.assertEqual(code, 1)
        self.assertIn("worktree sweep: 1 line(s)", lines)
        self.assertIn("progress prune: 1 line(s)", lines)
        self.assertTrue(lines[-5].startswith("branches: did not run: Command '['git', 'fetch'"), lines)
        self.assertEqual(lines[-4:], ["dependabot batch: 1 line(s)", "swept", "owner notices: 1 line(s)", "swept"])

    def test_the_owner_notices_run_last_and_a_dry_run_sends_none(self) -> None:
        calls: list[list[str]] = []

        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(os.path.realpath(tmp))
            repo = new_repo(base)
            for dry in (False, True):
                calls.clear()
                with contextlib.redirect_stdout(io.StringIO()):
                    HK.run_all(repo, dry, run, lock=base / "lock", log=base / "none.log")
                tail = ["--dry-run"] if dry else []
                self.assertEqual(calls[-1][1:], [str(repo / "factory/agent/owner_notify.py"), "check", *tail])
                batch = [] if dry else ["--land", "--log"]
                self.assertEqual(calls[-2][1:], [str(repo / "factory/agent/dependabot_batch.py"), "--due", *batch])

    def test_the_sweeps_json_prints_as_lines_and_its_entries_are_saved_for_the_notices(self) -> None:
        entry = {"action": "kept", "path": "/w/x", "reason": "stray", "since": "2026-12-01T00:00:00+00:00"}
        report = json.dumps({"lines": ["kept /w/x (stray): look", "removed /w/y (b, PR merged)"], "entries": [entry]})

        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            if "--json" in cmd:
                return subprocess.CompletedProcess(cmd, 0, report + "\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(os.path.realpath(tmp))
            repo = new_repo(base)
            for dry in (True, False):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    HK.run_all(repo, dry, run, lock=base / "lock", log=base / "none.log")
                lines = out.getvalue().splitlines()
                self.assertEqual(lines[:3], ["worktree sweep: 2 line(s)", "kept /w/x (stray): look", lines[2]])
                self.assertEqual((base / "sweep.json").exists(), not dry, "a dry run saves no report")
            self.assertEqual(json.loads((base / "sweep.json").read_text(encoding="utf-8")), [entry])

    def test_sweep_output_that_is_no_json_is_kept_as_lines(self) -> None:
        entries: list[dict] = []
        self.assertEqual(HK.unpack_sweep(["{broken", "plain line"], entries), ["{broken", "plain line"])
        self.assertEqual(entries, [])

    def test_branches_subcommand_exits_1_when_git_cannot_run(self) -> None:
        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            raise OSError("no git")

        ok, lines = HK.prune_branches(Path("/nowhere"), False, run)
        self.assertFalse(ok)
        self.assertEqual(lines, ["branches: did not run: no git"])


class Trim(unittest.TestCase):
    def test_a_long_log_keeps_its_last_half_whole_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "housekeeping.log"
            log.write_text("".join(f"line {i}\n" for i in range(100)), encoding="utf-8")
            HK.trim(log, limit=100)
            kept = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(kept[-1], "line 99")
            self.assertTrue(40 <= len(kept) <= 60, len(kept))
            self.assertTrue(all(line.startswith("line ") for line in kept))
            self.assertFalse((Path(tmp) / "housekeeping.log.trim").exists())

    def test_a_short_log_is_left(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "housekeeping.log"
            log.write_text("a\n", encoding="utf-8")
            HK.trim(log, limit=100)
            self.assertEqual(log.read_text(encoding="utf-8"), "a\n")


class Launchd(unittest.TestCase):
    def test_plist_runs_make_housekeeping_hourly_in_the_main_checkout(self) -> None:
        data = plistlib.loads(HK.plist(Path("/repo"), "/opt/bin:/usr/bin", Path("/home/u/.cache/hart/housekeeping")))
        self.assertEqual(data["Label"], HK.LABEL)
        self.assertEqual(data["ProgramArguments"], ["/usr/bin/make", "-C", "/repo", "housekeeping"])
        self.assertEqual(data["WorkingDirectory"], "/repo")
        self.assertEqual(data["StartInterval"], 3600)
        self.assertEqual(data["EnvironmentVariables"], {"PATH": "/opt/bin:/usr/bin"})
        self.assertEqual(data["StandardOutPath"], "/home/u/.cache/hart/housekeeping/housekeeping.log")
        self.assertEqual(data["StandardErrorPath"], data["StandardOutPath"])

    def test_install_and_uninstall_write_and_remove_the_file(self) -> None:
        calls: list[list[str]] = []

        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(os.path.realpath(tmp))
            repo = new_repo(base)
            agents, logs = base / "LaunchAgents", base / "logs"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(HK.install(repo, run, agents, logs), 0)
            target = agents / f"{HK.LABEL}.plist"
            self.assertEqual(plistlib.loads(target.read_bytes())["ProgramArguments"][2], str(repo))
            self.assertTrue(logs.is_dir())
            domain = f"gui/{os.getuid()}"
            self.assertEqual(
                calls,
                [["launchctl", "bootout", f"{domain}/{HK.LABEL}"], ["launchctl", "bootstrap", domain, str(target)]],
            )
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(HK.uninstall(repo, run, agents), 0)
            self.assertFalse(target.exists())
            self.assertEqual(calls[-1], ["launchctl", "bootout", f"{domain}/{HK.LABEL}"])

    def test_install_refuses_when_git_cannot_name_the_main_checkout(self) -> None:
        calls: list[list[str]] = []

        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(os.path.realpath(tmp))
            agents, err = base / "LaunchAgents", io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(HK.install(base / "not-a-repo", run, agents, base / "logs"), 1)
            self.assertFalse((agents / f"{HK.LABEL}.plist").exists())
        self.assertEqual(calls, [], "the loaded job stays as it was")
        self.assertIn("housekeeping install refused: cannot find the main checkout", err.getvalue())


class MakeTargets(unittest.TestCase):
    def dry(self, *args: str) -> str:
        return subprocess.run([*DRY_MAKE, *args], check=True, capture_output=True, text=True).stdout.strip()

    def test_housekeeping_runs_the_sweep_then_reconcile(self) -> None:
        for extra, flag in (([], ""), (["DRY=1"], " --dry-run")):
            with self.subTest(extra=extra):
                rc, calls = run_recipe(self, ["housekeeping", *extra], {})
                self.assertEqual(rc, 0)
                self.assertEqual(
                    calls, [f"factory/agent/housekeeping.py run{flag}", f"factory/agent/reconcile.py{flag}"]
                )

    def test_housekeeping_keeps_its_own_exit_code(self) -> None:
        for codes, want in (
            ({"housekeeping.py": 2}, 2),
            ({"reconcile.py": 3}, 0),
            ({"housekeeping.py": 2, "reconcile.py": 3}, 2),
        ):
            with self.subTest(codes=codes):
                rc, calls = run_recipe(self, ["housekeeping"], codes)
                self.assertEqual(rc, want)
                self.assertEqual(calls, ["factory/agent/housekeeping.py run", "factory/agent/reconcile.py"])

    def test_the_targets_call_housekeeping_py(self) -> None:
        self.assertEqual(self.dry("housekeeping-install"), "python3 factory/agent/housekeeping.py install")
        self.assertEqual(self.dry("housekeeping-uninstall"), "python3 factory/agent/housekeeping.py uninstall")


if __name__ == "__main__":
    unittest.main()
