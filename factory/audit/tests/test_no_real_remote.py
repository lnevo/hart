from __future__ import annotations

import ast
import re
import sys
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
    if head == "make" and named and not {"-n", "--dry-run", "-s -n"} & set(argv):
        return "make " + " ".join(named)
    if head in ("ssh", "scp") and not mocked_ssh:
        return head
    runs_win_run = any("win_run" in a.lower() for a in argv)
    if runs_win_run and not {"--print-script", "--help", "-h"} & set(argv) and not mocked_ssh:
        return "win_run.sh"
    return ""


def offenders() -> list[str]:
    found: list[str] = []
    for folder in ("factory", "tools"):
        for path in sorted((ROOT / folder).rglob("test_*.py")):
            if path == Path(__file__).resolve():
                continue
            source = path.read_text(encoding="utf-8")
            mocked = bool(STAND_IN_SSH.search(source))
            dead = bool(DEAD_HOST.search(source))
            wt_ok = str(path.relative_to(ROOT)) in WT_REFUSED
            for node in ast.walk(ast.parse(source)):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                argv = words(node.args[0]) if name in SPAWN else None
                if argv and (what := real_call(argv, mocked, dead, wt_ok)):
                    found.append(f"{path.relative_to(ROOT)}:{node.lineno}: {what} ({' '.join(argv)[:80]})")
    return found


class NoRealRemote(unittest.TestCase):
    def test_no_test_runs_make_wt_make_remote_or_a_real_ssh(self) -> None:
        self.assertEqual(
            offenders(),
            [],
            "a test runs make wt, make remote, ssh or win_run.sh for real; give it a stand-in or a dry run",
        )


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
