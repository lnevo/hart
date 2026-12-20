from __future__ import annotations

import ast
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SPAWN = {"run", "Popen", "call", "check_call", "check_output", "system"}
# why: a file that sets HART_WIN_SSH to an .invalid name for its make remote call cannot reach a host
DEAD_HOST = re.compile(r"HART_WIN_SSH\W{1,6}[\w.@-]*\.invalid")
# why: make wt with an unknown PROJECT refuses before it makes a worktree (and the test skips in a subagent's own worktree)
WT_REFUSED = {"factory/audit/tests/test_lanes.py"}
STAND_IN_SSH = re.compile(r"/\s*[\"']ssh[\"']")


def words(node: ast.AST) -> list[str] | None:
    if not isinstance(node, ast.List | ast.Tuple):
        return None
    out: list[str] = []
    for el in node.elts:
        if isinstance(el, ast.Constant) and isinstance(el.value, str):
            out.append(el.value)
        else:
            out.append(
                "".join(
                    n.id if isinstance(n, ast.Name) else n.attr
                    for n in ast.walk(el)
                    if isinstance(n, ast.Name | ast.Attribute)
                )
                or "?"
            )
    return out


def real_call(argv: list[str], mocked_ssh: bool, dead_host: bool = False, wt_ok: bool = False) -> str:
    head = argv[0] if argv else ""
    named = [a for a in argv[1:] if a in ("wt", "remote") and not (a == "wt" and wt_ok or a == "remote" and dead_host)]
    if head == "make" and named and not {"-n", "--dry-run"} & set(argv):
        return "make " + " ".join(named)
    if head in ("ssh", "scp") and not mocked_ssh:
        return head
    runs_win_run = any("win_run" in a.lower() for a in argv)
    if runs_win_run and not {"--print-script", "--help", "-h"} & set(argv) and not mocked_ssh:
        return "win_run.sh"
    return ""


def ancestors(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> list[ast.AST]:
    out: list[ast.AST] = []
    while node in parents:
        node = parents[node]
        out.append(node)
    return out


def offenders(root: Path = ROOT, folders: tuple[str, ...] = ("factory", "tools")) -> list[str]:
    found: list[str] = []
    for folder in folders:
        for path in sorted((root / folder).rglob("test_*.py")):
            if path == Path(__file__).resolve():
                continue
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
            parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                # why: the stand-in ssh is written in the class (setUp); the dead host must be in the call's own function
                scope = [n for n in ancestors(node, parents) if isinstance(n, ast.FunctionDef | ast.ClassDef)]
                func = next((n for n in scope if isinstance(n, ast.FunctionDef)), None)
                klass = next((n for n in scope if isinstance(n, ast.ClassDef)), None)
                mocked = klass is not None and bool(STAND_IN_SSH.search(ast.get_source_segment(source, klass) or ""))
                dead = func is not None and bool(DEAD_HOST.search(ast.get_source_segment(source, func) or ""))
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                argv = words(node.args[0]) if name in SPAWN else None
                wt_ok = str(path.relative_to(root)) in WT_REFUSED and "PROJECT=nope" in (argv or [])
                if argv and (what := real_call(argv, mocked, dead, wt_ok)):
                    found.append(f"{path.relative_to(root)}:{node.lineno}: {what} ({' '.join(argv)[:80]})")
    return found


class NoRealRemote(unittest.TestCase):
    def test_no_test_runs_make_wt_make_remote_or_a_real_ssh(self) -> None:
        self.assertEqual(
            offenders(),
            [],
            "a test runs make wt, make remote, ssh or win_run.sh for real; give it a stand-in or a dry run",
        )


class Scope(unittest.TestCase):
    def scan(self, source: str, name: str = "test_x.py") -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "factory"
            folder.mkdir()
            (folder / name).write_text(source, encoding="utf-8")
            return offenders(Path(tmp), ("factory",))

    def test_a_dead_host_in_another_function_does_not_cover_a_new_call(self) -> None:
        source = (
            "import subprocess\n"
            "def old():\n    env = {'HART_WIN_SSH': 'a@b.invalid'}\n    subprocess.run(['make', 'remote'], env=env)\n"
            "def new():\n    subprocess.run(['make', 'remote'])\n"
        )
        found = self.scan(source)
        self.assertEqual(len(found), 1, found)
        self.assertIn("test_x.py:6", found[0])

    def test_wt_is_allowed_only_for_the_unknown_project_call(self) -> None:
        source = "import subprocess\nsubprocess.run(['make', 'wt', 'TOPIC=a'])\n"
        self.assertEqual(len(self.scan(source, "test_lanes.py")), 1)

    def test_a_stand_in_ssh_in_another_class_does_not_cover_a_call(self) -> None:
        source = (
            "import subprocess\n"
            "class A:\n    def setUp(self):\n        p = bin / 'ssh'\n"
            "class B:\n    def t(self):\n        subprocess.run(['ssh', 'h'])\n"
        )
        self.assertEqual(len(self.scan(source)), 1)


class RealCall(unittest.TestCase):
    def test_what_counts_as_real(self) -> None:
        self.assertEqual(real_call(["make", "-s", "remote"], False), "make remote")
        self.assertEqual(real_call(["make", "wt", "TOPIC=x"], False), "make wt")
        self.assertEqual(real_call(["ssh", "h"], False), "ssh")
        self.assertEqual(real_call(["bash", "win_run.sh", "--", "true"], False), "win_run.sh")

    def test_what_is_safe(self) -> None:
        self.assertEqual(real_call(["make", "-s", "remote"], False, dead_host=True), "")
        self.assertEqual(real_call(["make", "wt"], False, wt_ok=True), "")
        self.assertEqual(real_call(["ssh", "h"], True), "")
        self.assertEqual(real_call(["bash", "win_run.sh", "--print-script"], False), "")
        self.assertTrue(DEAD_HOST.search('HART_WIN_SSH="nobody@example.invalid"'))
        self.assertFalse(DEAD_HOST.search('HART_WIN_SSH="me@real.host"'))


if __name__ == "__main__":
    unittest.main()
