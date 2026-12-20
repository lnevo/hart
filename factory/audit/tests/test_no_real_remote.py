"""No test under factory/ or tools/ runs make wt, make remote, a real ssh or win_run.sh for real (JOB 11, DO NOT MERGE).

A scan of every test file's subprocess calls. A call counts when its argv is a literal list that starts with make and
names wt or remote without -n, starts with ssh or scp, or runs win_run.sh without --print-script or --help. A file that
writes its own stand-in ssh on PATH (a line with / "ssh") is treated as mocked, as test_win_run.py does. A failure names
file:line and the argv, so the offender is the message."""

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
STAND_IN_SSH = re.compile(r"/\s*[\"']ssh[\"']")


def words(node: ast.AST) -> list[str] | None:
    """The argv of a literal list or tuple, each element its string, a name or call as its identifier; else None."""
    if not isinstance(node, ast.List | ast.Tuple):
        return None
    out: list[str] = []
    for el in node.elts:
        if isinstance(el, ast.Constant) and isinstance(el.value, str):
            out.append(el.value)
        else:
            out.append("".join(n.id if isinstance(n, ast.Name) else n.attr for n in ast.walk(el)
                               if isinstance(n, ast.Name | ast.Attribute)) or "?")
    return out


def real_call(argv: list[str], mocked_ssh: bool) -> str:
    head = argv[0] if argv else ""
    if head == "make" and ("wt" in argv or "remote" in argv) and not {"-n", "--dry-run", "-s -n"} & set(argv):
        return "make " + " ".join(a for a in argv[1:] if a in ("wt", "remote"))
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
            for node in ast.walk(ast.parse(source)):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                argv = words(node.args[0]) if name in SPAWN else None
                if argv and (what := real_call(argv, mocked)):
                    found.append(f"{path.relative_to(ROOT)}:{node.lineno}: {what} ({' '.join(argv)[:80]})")
    return found


class NoRealRemote(unittest.TestCase):
    def test_no_test_runs_make_wt_make_remote_or_a_real_ssh(self) -> None:
        self.assertEqual(
            offenders(),
            [],
            "a test runs make wt, make remote, ssh or win_run.sh for real; give it a stand-in or a dry run",
        )


if __name__ == "__main__":
    unittest.main()
