"""factory/repo/whois.py, lane P-L26 of wiki/projects/process-reset.md."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/repo")
import whois as W  # noqa: E402

hartlib.root.use("factory/audit/tests")
from host_case import fake_worktrees  # noqa: E402

GRAPH = {
    "nodes": [
        {"id": "src/a.py", "kind": "generator", "path": "src/a.py", "domain": "x", "desc": "makes b"},
        {"id": "out/b.xml", "kind": "output", "path": "out/b.xml", "domain": "y", "desc": "b"},
        {"id": "docs", "kind": "unstructured", "path": "docs", "domain": "z", "desc": "the docs folder"},
    ],
    "edges": [{"from": "src/a.py", "to": "out/b.xml", "label": "writes"}],
}


def claim(page: str, branch: str = "agent/claude/x") -> W.orient.Claim:
    return W.orient.Claim(page, 4, branch, "/tmp/wt", "2026-12-05 09:00")


class Paths(unittest.TestCase):
    def test_under(self) -> None:
        self.assertTrue(W.under("tools/ops/a.py", "tools/ops"))
        self.assertTrue(W.under("tools/ops/a.py", "tools/ops/"))
        self.assertTrue(W.under("tools/ops", "tools/ops"))
        self.assertTrue(W.under("anything", "."))
        self.assertFalse(W.under("tools/opsx/a.py", "tools/ops"))

    def test_folders_above(self) -> None:
        self.assertEqual(W.folders_above("tools/ops/a.py"), ["tools/ops", "tools"])
        self.assertEqual(W.folders_above("a.py"), [])

    def test_names_path(self) -> None:
        self.assertEqual(W.names_path("see `tools/ops/a.py`.", "tools/ops/a.py"), "tools/ops/a.py")
        self.assertEqual(W.names_path("work in tools/ops/ only", "tools/ops/a.py"), "tools/ops/")
        self.assertEqual(W.names_path("work in tools/ops, then", "tools/ops/a.py"), "tools/ops")
        self.assertEqual(W.names_path("www/ pages", "www/x.html"), "www/")
        self.assertIsNone(W.names_path("the tools we use", "tools/ops/a.py"))
        self.assertIsNone(W.names_path("tools/ops/b.py changed", "tools/ops/a.py"))
        self.assertIsNone(W.names_path("tools/ops/a.pyc", "tools/ops/a.py"))


class Claims(unittest.TestCase):
    def test_page_itself_and_pages_naming_it(self) -> None:
        pages = {"p.md": "Scope: tools/ops/", "q.md": "nothing here"}
        claims = [(claim("p.md"), "session running"), (claim("q.md", "agent/claude/y"), "worktree present")]
        got = W.claim_lines(claims, "tools/ops/a.py", lambda c: pages[c.page])
        self.assertEqual(
            got, ["  agent/claude/x, since 2026-12-05 09:00 (wiki/projects/p.md names tools/ops/; session running)"]
        )
        got = W.claim_lines(claims, "wiki/projects/q.md", lambda c: pages[c.page])
        self.assertEqual(got, ["  agent/claude/y, since 2026-12-05 09:00 (on this page; worktree present)"])

    def test_work_lines(self) -> None:
        places = {
            "tools/ops/a.py": ["agent/claude/x"],
            "tools/ops/b.py": ["agent/claude/x", "PR #9 (b)"],
            "www/c": ["z"],
        }
        self.assertEqual(W.work_lines(places, "tools/ops/a.py"), ["  agent/claude/x"])
        self.assertEqual(
            W.work_lines(places, "tools/ops"),
            ["  PR #9 (b): tools/ops/b.py", "  agent/claude/x: tools/ops/a.py, tools/ops/b.py"],
        )
        self.assertEqual(W.work_lines(places, "docs"), [])


class Prs(unittest.TestCase):
    PRS = [
        {"number": 12, "title": "two", "headRefName": "b", "files": [{"path": "tools/ops/a.py"}, {"path": "x"}]},
        {
            "number": 3,
            "title": "one",
            "headRefName": "a",
            "files": [{"path": "tools/ops/a.py"}, {"path": "tools/ops/b.py"}],
        },
        {"number": 5, "title": "none", "headRefName": "c", "files": [{"path": "www/x"}]},
    ]

    def test_file_and_folder(self) -> None:
        self.assertEqual(W.pr_lines(self.PRS, "tools/ops/a.py"), ["  #3 one [a]", "  #12 two [b]"])
        self.assertEqual(W.pr_lines(self.PRS, "tools/ops"), ["  #3 one [a] (2 files)", "  #12 two [b] (1 file)"])

    def test_not_checked(self) -> None:
        self.assertEqual(W.prs_part("x", None), ["Open PRs: not checked (--offline)"])
        self.assertEqual(
            W.prs_part("x", "gh pr list failed (auth)"), ["Open PRs: not checked (gh pr list failed (auth))"]
        )
        self.assertEqual(W.prs_part("x", []), ["Open PRs touching it:", "  none"])


class Pipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.g = W.pipeline_query.Graph(GRAPH, root=Path("/repo"))

    def test_box(self) -> None:
        lines, domain = W.pipeline_part(self.g, "out/b.xml")
        self.assertEqual(domain, "y")
        self.assertEqual(lines[0], "Pipeline (its map box):")
        self.assertIn("    src/a.py [writes] (generator, live)", lines)

    def test_folder_with_boxes_inside(self) -> None:
        lines, domain = W.pipeline_part(self.g, "src")
        self.assertEqual(lines[0], "Pipeline: no box for src; 1 box(es) inside it:")
        self.assertEqual(domain, "x")

    def test_folder_box_above(self) -> None:
        lines, domain = W.pipeline_part(self.g, "docs/page.md")
        self.assertIn("the box of the folder above it", lines[0])
        self.assertEqual(domain, "z")

    def test_none(self) -> None:
        lines, domain = W.pipeline_part(self.g, "other/file")
        self.assertIn("no map box", lines[0])
        self.assertEqual(domain, "")


class Rules(unittest.TestCase):
    def test_agents_docs_nearest_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for doc in ("AGENTS.md", "tools/AGENTS.md", "tools/x/AGENTS.md"):
                (root / doc).parent.mkdir(parents=True, exist_ok=True)
                (root / doc).write_text("rules\n")
            self.assertEqual(
                W.agents_docs("tools/x/y/z.py", root), ["tools/x/AGENTS.md", "tools/AGENTS.md", "AGENTS.md"]
            )
            self.assertEqual(W.agents_docs("tools/x", root), ["tools/x/AGENTS.md", "tools/AGENTS.md", "AGENTS.md"])
            self.assertEqual(W.agents_docs("www/a.html", root), ["AGENTS.md"])

    def test_owners(self) -> None:
        agents = [
            W.Agent("tool-fixer", "Fixes to tools (tools/ops/, jmri/). Use when no other named agent owns the paths."),
            W.Agent("schematic-builder", "Edits code under jmri/build/schematic/ and tools/hartlib/."),
            W.Agent("site-builder", "Builds pages under www/."),
            W.Agent("site-reviewer", "Read-only review of www/."),
        ]
        self.assertEqual(
            W.owners(agents, "jmri/build/schematic/a.py"), (["schematic-builder"], "jmri/build/schematic/")
        )
        self.assertEqual(W.owners(agents, "www/x.html"), (["site-builder"], "www/"))
        self.assertEqual(W.owners(agents, "jmri/x"), (["tool-fixer"], "jmri/"))
        self.assertEqual(W.owners(agents, "wiki/home.md"), (["tool-fixer"], ""))

    def test_a_named_file_or_pattern_outranks_a_folder(self) -> None:
        agents = [
            W.Agent("tool-fixer", "Fixes to factory/audit/ and www/. Use when no other named agent owns the paths."),
            W.Agent(
                "process-engineer",
                "Owns factory/ci/ and the Makefile, with tests (factory/audit/tests/test_guards*.py).",
            ),
        ]
        self.assertEqual(W.owners(agents, "Makefile"), (["process-engineer"], "Makefile"))
        self.assertEqual(
            W.owners(agents, "factory/audit/tests/test_guards_rules.py"),
            (["process-engineer"], "factory/audit/tests/test_guards*.py"),
        )
        self.assertEqual(W.owners(agents, "factory/audit/tests/test_whois.py"), (["tool-fixer"], "factory/audit/"))
        self.assertEqual(W.owners(agents, "www/index.html"), (["tool-fixer"], "www/"))
        self.assertEqual(W.owners(agents, "tools/Makefile.old"), (["tool-fixer"], ""))

    def test_read_agents_from_front_matter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".claude/agents").mkdir(parents=True)
            (root / ".claude/agents/one.md").write_text("---\nname: one\ndescription: Owns www/.\n---\nbody\n")
            (root / ".claude/agents/bad.md").write_text("no front matter\n")
            self.assertEqual(W.read_agents(root), [W.Agent("one", "Owns www/.")])


class Checks(unittest.TestCase):
    DECLS = {
        "runner": (W.manifest.Declared("runner", "tools/ops/a.py", ("x/y.csv",)),),
        "exact": (W.manifest.Declared("exact", "tools/c1.py", ("tools/ops/a.py",)),),
        "folder": (W.manifest.Declared("folder", "tools/c2.py", ("tools",)),),
        "deeper": (W.manifest.Declared("deeper", "tools/c3.py", ("tools/ops",)),),
        "scan": (W.manifest.Declared("scan", "tools/c4.py", ("**/*.py",)),),
        "other": (W.manifest.Declared("other", "tools/c5.py", ("www/x",)),),
    }

    def test_hits_in_order(self) -> None:
        hits = W.check_hits(self.DECLS, "tools/ops/a.py", {"scan"})
        self.assertEqual(
            [(h.job, h.how, h.pattern, h.guard) for h in hits],
            [
                ("runner", "runs it", "tools/ops/a.py", False),
                ("exact", "names it", "tools/ops/a.py", False),
                ("deeper", "names a folder above it", "tools/ops", False),
                ("folder", "names a folder above it", "tools", False),
                ("scan", "a glob covers it", "**/*.py", True),
            ],
        )

    def test_path_inside_a_folder_path(self) -> None:
        hits = W.check_hits(self.DECLS, "www", set())
        self.assertEqual([(h.job, h.how) for h in hits], [("other", "names a path inside it")])

    def run_part(self, path: str, decls: dict, guards: set[str] | str | None = None) -> list[str]:
        with (
            mock.patch.object(W.manifest, "declarations", return_value=decls),
            mock.patch.object(W, "guard_names", return_value=set() if guards is None else guards),
        ):
            return W.checks_part(path, "lane-x")

    def test_new_check_beside_specific_steps(self) -> None:
        out = self.run_part("tools/ops/a.py", self.DECLS, {"exact"})
        self.assertIn("  exact: tools/c1.py names it, a guard (factory/ci/guards.sh)", out)
        self.assertIn(
            "A new check on it: beside exact (a guard), deeper, folder, the steps that name it or its folder", out
        )

    def test_new_check_with_only_scanners(self) -> None:
        out = self.run_part("lib/b.py", {"scan": self.DECLS["scan"]}, "guards.sh failed")
        self.assertIn("  note: guards not read (guards.sh failed)", out)
        self.assertTrue(any(line.startswith("A new check on it: only scanners read it (scan)") for line in out))

    def test_new_check_with_no_step(self) -> None:
        out = self.run_part("lib/b.txt", {"scan": self.DECLS["scan"]})
        self.assertEqual(out[1], "  none")
        self.assertIn("A new check on it: a new [[step]] in factory/pipeline/checks.toml in lane 'lane-x'", out[2])

    def test_guard_names_ignore_check_only(self) -> None:
        with mock.patch.dict(os.environ, {"CHECK_ONLY": "^nothing$"}):
            names = W.guard_names()
        self.assertIsInstance(names, set)
        self.assertIn("ruff", names)


class CommandLine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # why: main() regenerates the real pipeline graph (about 5 s) on every call; the graph is read once per class
        loaded = W.pipeline_query.load_graph(W.pipeline_query.BUILD.GRAPH)
        patch = mock.patch.object(W.pipeline_query, "load_graph", return_value=loaded)
        patch.start()
        cls.addClassCleanup(patch.stop)

    def test_outside_the_repo(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(W.main(["/", "--offline"]), 2)
        self.assertIn("outside the repo", err.getvalue())

    def test_offline_report(self) -> None:
        out = io.StringIO()
        with mock.patch.object(W, "claims_part", return_value=["Claims: stub"]), redirect_stdout(out):
            self.assertEqual(W.main(["factory/repo/whois.py", "--offline"]), 0)
        text = out.getvalue()
        self.assertTrue(
            text.startswith("whois factory/repo/whois.py\nClaims: stub\nOpen PRs: not checked (--offline)\n")
        )
        self.assertIn("Owner: tool-fixer (its description names factory/repo/)", text)
        self.assertIn("Rules: factory/AGENTS.md (then AGENTS.md)", text)

    def test_a_path_not_in_this_checkout_is_said_on_the_first_line(self) -> None:
        out = io.StringIO()
        with mock.patch.object(W, "claims_part", return_value=[]), redirect_stdout(out):
            self.assertEqual(W.main(["it's 'x'", "--offline"]), 0)
        self.assertEqual(out.getvalue().splitlines()[0], "whois it's 'x' (not in this checkout)")


class ClaimsPart(unittest.TestCase):
    def test_claims_and_work_come_from_the_worktree_list_not_the_hosts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            main, agent = Path(tmp, "main"), Path(tmp, "agent-x")
            text = (
                f"# Paint\n\nStatus: active\nClaimed: agent/claude/x, {agent}, since 2026-12-05 09:00\n\ntools/ops/\n"
            )
            for repo in (main, agent):
                (repo / "wiki/projects").mkdir(parents=True)
                (repo / "wiki/projects/paint.md").write_text(text, encoding="utf-8")
            trees = [
                (str(main), "0" * 40, "main"),
                (str(agent), "0" * 40, "agent/claude/x", True, "claude agent (pid 7)"),
            ]
            with (
                fake_worktrees(W.orient, trees),
                mock.patch.object(
                    W.orient_overlap, "collect", return_value=({"tools/ops/a.py": ["agent/claude/x"]}, [])
                ),
            ):
                got = W.claims_part("tools/ops/a.py")
        self.assertEqual(
            got,
            [
                "Claims (a wiki/projects page that names it):",
                "  agent/claude/x, since 2026-12-05 09:00 (wiki/projects/paint.md names tools/ops/; session running)",
                "Worktrees changing it (commits since origin/main and uncommitted files):",
                "  agent/claude/x",
            ],
        )

    def test_a_worktree_list_that_cannot_be_read_is_one_line(self) -> None:
        with mock.patch.object(W.orient, "load_worktrees_module", side_effect=W.orient.OrientError("no git")):
            self.assertEqual(W.claims_part("x"), ["Claims and work: not read (no git)"])


def recorder(folder: Path, *names: str) -> Path:
    # why: a stand-in python under each name; it writes its arguments, one per line, to the returned file
    said = folder / "said"
    for name in names:
        (folder / name).write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{said}"\n', encoding="utf-8")
        (folder / name).chmod(0o755)
    return said


@unittest.skipUnless(shutil.which("make"), "make not installed")
class MakeTarget(unittest.TestCase):
    # why: a stand-in python receives the arguments; the real whois would read the host's worktrees and locks
    def run_make(self, path: str, py: Path) -> subprocess.CompletedProcess[str]:
        env = {k: v for k, v in os.environ.items() if k not in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL")}
        return subprocess.run(
            ["make", "--no-print-directory", "whois", f"FILE={path}", "OFFLINE=1", f"PY={py}"],
            cwd=hartlib.root.REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    def test_path_with_quotes_and_shell_characters_reaches_whois_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            said = recorder(Path(tmp), "py")
            for path in ("a'b", "it's 'x'", 'a"b $HOME `true` c,d;e'):
                with self.subTest(path=path):
                    done = self.run_make(path, Path(tmp, "py"))
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertEqual(said.read_text().splitlines(), ["factory/repo/whois.py", path, "--offline"])

    def test_the_recipe_keeps_the_callers_path_so_python3_is_found(self) -> None:
        version = (hartlib.root.REPO_ROOT / ".python-version").read_text(encoding="utf-8").strip()
        with tempfile.TemporaryDirectory() as tmp:
            said = recorder(Path(tmp), f"python{version}", "python3")
            env = {k: v for k, v in os.environ.items() if k not in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "PY")}
            env.update(PATH=f"{tmp}:/usr/bin:/bin", HART_VENV=str(Path(tmp, "no-venv")))
            done = subprocess.run(
                ["make", "--no-print-directory", "whois", "FILE=Makefile", "OFFLINE=1"],
                cwd=hartlib.root.REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(said.read_text().splitlines(), ["factory/repo/whois.py", "Makefile", "--offline"])

    def test_no_file_says_how_to_call_it(self) -> None:
        done = subprocess.run(
            ["make", "--no-print-directory", "whois"],
            cwd=hartlib.root.REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("set FILE=<path>", done.stderr)


if __name__ == "__main__":
    unittest.main()
