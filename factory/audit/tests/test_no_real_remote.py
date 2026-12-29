from __future__ import annotations

import ast
import re
import shlex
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
# why: a call whose env= sets HART_WIN_SSH to an .invalid name for its make remote cannot reach a host
DEAD_HOST = re.compile(r"HART_WIN_SSH\W{1,6}[\w.@-]*\.invalid")
# why: make wt with an unknown PROJECT refuses before it makes a worktree (and the test skips in a subagent's own worktree)
WT_REFUSED = {"factory/audit/tests/test_lanes.py"}
STAND_IN_SSH = re.compile(r"/\s*[\"']ssh[\"']")
SEPARATORS = (";", "&&", "||", "|")
REMOTE_WORDS = ("make", "ssh", "scp", "win_run")


def words(node: ast.AST) -> list[str] | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        return ["".join(str(v.value) if isinstance(v, ast.Constant) else "?" for v in node.values)]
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


# why: words that start a command but are not the program: env, sudo, timeout and the like
WRAPPERS = {"env", "sudo", "nohup", "time", "exec", "command", "xargs", "timeout", "nice"}


def commands(argv: list[str]) -> list[list[str]]:
    # why: only a string command or the payload after -c is shell text; a list element is one argument, so a commit
    # why: message holding "; make remote" is not a command
    flat: list[tuple[str, bool]] = []
    for i, word in enumerate(argv):
        shell_text = len(argv) == 1 or (i > 0 and argv[i - 1].startswith("-") and argv[i - 1].endswith("c"))
        if not shell_text:
            flat.append((word, False))
            continue
        try:
            parts = shlex.split(word)
        except ValueError:
            parts = word.split()
        flat.extend((part, True) for part in parts)
    out: list[list[str]] = [[]]
    for word, shell in flat:
        for part in re.split(r"(;|&&|\|\||\|)", word) if shell else [word]:
            if shell and part in SEPARATORS:
                out.append([])
            elif part:
                out[-1].append(part)
    result = []
    for cmd in out:
        while cmd and (re.match(r"[A-Za-z_]\w*=", cmd[0]) or Path(cmd[0]).name in WRAPPERS or cmd[0].isdigit()):
            cmd = cmd[1:]
        if cmd:
            result.append(cmd)
    return result


def real_call(argv: list[str], mocked_ssh: bool, dead_host: bool = False, wt_ok: bool = False) -> str:
    for cmd in commands(argv):
        head = Path(cmd[0]).name
        named = [
            a for a in cmd[1:] if a in ("wt", "remote") and not (a == "wt" and wt_ok or a == "remote" and dead_host)
        ]
        if head == "make" and named and not {"-n", "--dry-run"} & set(cmd):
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


def has_dead_host(call: ast.Call, top: ast.AST | None, source: str) -> bool:
    # why: only the call's own env= counts; a call with none inherits the real HART_WIN_SSH
    env = next((k.value for k in call.keywords if k.arg == "env"), None)
    if top is None or env is None:
        return False
    if not isinstance(env, ast.Name):
        return bool(DEAD_HOST.search(ast.get_source_segment(source, env) or ""))
    # why: the last statement before the call that sets HART_WIN_SSH in that variable decides; a plain re-assignment resets
    dead = False
    simple = [
        n for n in ast.walk(top) if isinstance(n, ast.Assign | ast.AugAssign | ast.Expr) and n.lineno < call.lineno
    ]
    for stmt in sorted(simple, key=lambda n: (n.lineno, n.col_offset)):
        text = ast.get_source_segment(source, stmt) or ""
        if isinstance(stmt, ast.Expr):
            if re.match(rf"{env.id}\.update\(", text) and "HART_WIN_SSH" in text:
                dead = bool(DEAD_HOST.search(text))
            continue
        targets: list[ast.expr] = list(stmt.targets) if isinstance(stmt, ast.Assign) else [stmt.target]
        if env.id not in {n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name)}:
            continue
        if "HART_WIN_SSH" in text:
            dead = bool(DEAD_HOST.search(text))
        elif any(isinstance(t, ast.Name) for t in targets):
            dead = False
    return dead


def offenders(root: Path = ROOT, folders: tuple[str, ...] = ("factory", "tools")) -> list[str]:
    found: list[str] = []
    for folder in folders:
        for path in sorted((root / folder).rglob("test_*.py")):
            if path == Path(__file__).resolve():
                continue
            source = path.read_text(encoding="utf-8")
            # why: a call is flagged only by a word make, ssh, scp or win_run among its arguments, so a file whose text
            # has none of them has nothing to flag and need not be parsed (about a third of the test files have one)
            if not any(word in source.lower() for word in REMOTE_WORDS):
                continue
            rel = str(path.relative_to(root))
            tree = ast.parse(source)
            # why: one walk gives both the nodes, in ast.walk's order, and each node's parent
            nodes: list[ast.AST] = [tree]
            parents: dict[ast.AST, ast.AST] = {}
            for parent in nodes:
                for child in ast.iter_child_nodes(parent):
                    parents[child] = parent
                    nodes.append(child)
            stand_in: dict[ast.ClassDef, bool] = {}  # why: get_source_segment re-splits the file, so once per class
            for node in nodes:
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                arg = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == "args"), None)
                argv = words(arg) if name in SPAWN and arg is not None else None
                # why: self.run("...") or parser.call("...") is not a process; a string command is subprocess's or os.system's
                is_text = isinstance(arg, ast.Constant | ast.JoinedStr)
                if is_text and not (
                    isinstance(fn, ast.Attribute) and getattr(fn.value, "id", "") in ("subprocess", "os")
                ):
                    argv = None
                if not argv:
                    continue
                # why: the stand-in ssh is written in the class (setUp); the dead host must be in the call's own env=
                scope = [n for n in ancestors(node, parents) if isinstance(n, ast.FunctionDef | ast.ClassDef)]
                funcs = [n for n in scope if isinstance(n, ast.FunctionDef)]
                klass = next((n for n in scope if isinstance(n, ast.ClassDef)), None)
                if klass is not None and klass not in stand_in:
                    stand_in[klass] = bool(STAND_IN_SSH.search(ast.get_source_segment(source, klass) or ""))
                mocked = klass is not None and stand_in[klass]
                dead = has_dead_host(node, funcs[-1] if funcs else None, source)
                wt_ok = rel in WT_REFUSED and "PROJECT=nope" in argv
                if what := real_call(argv, mocked, dead, wt_ok):
                    found.append(f"{rel}:{node.lineno}: {what} ({' '.join(argv)[:80]})")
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
            target = Path(tmp) / "factory" / name
            target.parent.mkdir(parents=True)
            target.write_text(source, encoding="utf-8")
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

    def test_the_dead_host_must_be_in_the_calls_own_env(self) -> None:
        dead = "{'HART_WIN_SSH': 'a@b.invalid'}"
        named = f"import subprocess\ndef t():\n    env = {dead}\n    subprocess.run(['make', 'remote'], env=env)\n"
        self.assertEqual(self.scan(named), [])
        inline = f"import subprocess\ndef t():\n    subprocess.run(['make', 'remote'], env={dead})\n"
        self.assertEqual(self.scan(inline), [])
        other = f"import subprocess\ndef t():\n    env = {dead}\n    subprocess.run(['make', 'remote'], env={{}})\n"
        self.assertEqual(len(self.scan(other)), 1)

    def test_a_bare_call_is_not_covered_by_another_calls_dead_host(self) -> None:
        source = (
            "import subprocess\ndef t():\n"
            "    subprocess.run(['make', 'remote'], env={'HART_WIN_SSH': 'u@x.invalid'})\n"
            "    subprocess.run(['make', 'remote'])\n"
        )
        found = self.scan(source)
        self.assertEqual(len(found), 1, found)
        self.assertIn("test_x.py:4", found[0])

    def test_a_later_assignment_or_update_ends_the_dead_host(self) -> None:
        head = "import subprocess\ndef t():\n    env = {'HART_WIN_SSH': 'a@b.invalid'}\n"
        run = "    subprocess.run(['make', 'remote'], env=env)\n"
        self.assertEqual(self.scan(head + run), [])
        self.assertEqual(len(self.scan(head + "    env['HART_WIN_SSH'] = 'me@real.host'\n" + run)), 1)
        self.assertEqual(len(self.scan(head + "    env.update(HART_WIN_SSH='me@real.host')\n" + run)), 1)
        self.assertEqual(len(self.scan(head + "    env = {}\n" + run)), 1)
        bare = "import subprocess\ndef t():\n    env = {}\n    env.update(HART_WIN_SSH='a@b.invalid')\n"
        self.assertEqual(self.scan(bare + run), [])

    def test_prefixes_and_non_processes(self) -> None:
        for call in (
            "subprocess.run('HART_X=1 make remote', shell=True)",
            "os.system('env make wt TOPIC=a')",
            "subprocess.run(['sudo', 'ssh', 'h'])",
            "subprocess.run(['timeout', '5', 'ssh', 'h'])",
        ):
            with self.subTest(call=call):
                self.assertEqual(len(self.scan(f"import os, subprocess\n{call}\n")), 1)
        for call in (
            "subprocess.run(['git', 'commit', '-m', 'fix; make remote'])",
            "self.run('make remote output is checked')",
            "parser.call('x | ssh')",
        ):
            with self.subTest(call=call):
                self.assertEqual(self.scan(f"import subprocess\n{call}\n"), [])

    def test_wt_is_allowed_only_for_the_unknown_project_call(self) -> None:
        name = "audit/tests/test_lanes.py"
        self.assertEqual(len(self.scan("import subprocess\nsubprocess.run(['make', 'wt', 'TOPIC=a'])\n", name)), 1)
        self.assertEqual(self.scan("import subprocess\nsubprocess.run(['make', 'wt', 'PROJECT=nope'])\n", name), [])
        self.assertEqual(len(self.scan("import subprocess\nsubprocess.run(['make', 'wt', 'PROJECT=nope'])\n")), 1)

    def test_string_commands_and_the_args_keyword_are_scanned(self) -> None:
        for call in (
            "os.system('make remote')",
            "subprocess.run('cd x && make wt TOPIC=a', shell=True)",
            "subprocess.run(['bash', '-c', 'echo hi; ssh host true'])",
            "subprocess.run(['/usr/bin/make', 'remote'])",
            "subprocess.run(args=['make', 'remote'])",
            "subprocess.run(f'scp {a} host:/x', shell=True)",
        ):
            with self.subTest(call=call):
                self.assertEqual(len(self.scan(f"import os, subprocess\n{call}\n")), 1)
        self.assertEqual(self.scan("import os\nos.system('echo make remote')\n"), [])

    def test_a_stand_in_ssh_in_another_class_does_not_cover_a_call(self) -> None:
        source = (
            "import subprocess\n"
            "class A:\n    def setUp(self):\n        p = bin / 'ssh'\n"
            "class B:\n    def t(self):\n        subprocess.run(['ssh', 'h'])\n"
        )
        self.assertEqual(len(self.scan(source)), 1)

    def test_a_planted_real_remote_is_caught_among_many_clean_calls(self) -> None:
        filler = "".join(f"        subprocess.run(['git', 'status', '{n}'])\n" for n in range(300))
        source = (
            "import subprocess\n"
            "class Mocked:\n    def setUp(self):\n        p = bin / 'ssh'\n    def t(self):\n"
            "        subprocess.run(['ssh', 'h'])\n"
            f"class Clean:\n    def t(self):\n{filler}"
            "class Planted:\n    def t(self):\n        subprocess.run(['ssh', 'h'])\n"
            "        subprocess.run(['make', 'remote'])\n"
        )
        found = self.scan(source)
        self.assertEqual(
            [f.split(":", 2)[1] for f in found], [str(len(source.splitlines()) - 1), str(len(source.splitlines()))]
        )
        self.assertIn("ssh", found[0])
        self.assertIn("make remote", found[1])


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
