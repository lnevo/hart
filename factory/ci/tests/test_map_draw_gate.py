from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root

ROOT = root.REPO_ROOT


def load(name: str, rel: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GATE = load("map_draw_gate_under_test", "factory/ci/map_draw_gate.py")


def decide(
    env: dict[str, str], paths: list[str] | Exception, differs: bool = False, asked: list[bool] | None = None
) -> tuple[bool, str]:
    def listing(_root: Path) -> list[str]:
        if isinstance(paths, Exception):
            raise paths
        return paths

    def compare(_root: Path, ci: bool) -> tuple[bool, str]:
        if asked is not None:
            asked.append(ci)
        return differs, "graph differs" if differs else "graph equal"

    return GATE.decide(env, ROOT, local=listing, pr=listing, compare=compare)


class GateTest(unittest.TestCase):
    def test_a_change_outside_the_page_code_skips(self) -> None:
        for env in ({}, {"CI": "true", "GITHUB_EVENT_NAME": "pull_request"}):
            with self.subTest(env=env):
                run, why = decide(env, ["README.md", "tools/hosts/x.sh", "docs/ops/x.pdf"])
                self.assertFalse(run, why)

    def test_each_page_file_runs_them(self) -> None:
        for path in (
            "factory/repo/build_pipeline_map.py",
            "factory/repo/pipeline_map_layout.js",
            "factory/repo/pipeline_map_page.html",
            "factory/repo/pipeline_map_folds.csv",
            "factory/audit/tests/pipeline_map_fixtures.py",
            "factory/audit/tests/test_pipeline_map_draw.py",
            "factory/ci/map_draw_gate.py",
            "factory/ci/map_draw_code.csv",
            "www/scripts/prepare_site.py",
            "www/scripts/portal_common.py",
        ):
            with self.subTest(path=path):
                run, why = decide({}, ["README.md", path])
                self.assertTrue(run)
                self.assertIn(path, why)

    def test_the_real_page_code_is_all_listed(self) -> None:
        listed = {p.relative_to(ROOT).as_posix() for p in (ROOT / "factory/repo").glob("pipeline_map*")}
        listed |= {"factory/repo/build_pipeline_map.py"}
        self.assertEqual(GATE.hits(sorted(listed)), sorted(listed))

    def test_every_script_and_stylesheet_the_page_inlines_is_listed(self) -> None:
        bpm = load("bpm_under_test", "factory/repo/build_pipeline_map.py")
        inlined = [p.relative_to(ROOT).as_posix() for p in (*bpm.SCRIPTS, bpm.TEMPLATE)]
        self.assertEqual(GATE.hits(inlined), inlined)

    def test_a_scheduled_or_dispatched_run_runs_them(self) -> None:
        for event in ("schedule", "workflow_dispatch", ""):
            with self.subTest(event=event):
                run, _ = decide({"CI": "true", "GITHUB_EVENT_NAME": event}, ["wiki/home.md"])
                self.assertTrue(run)

    def test_a_push_uses_the_path_rule(self) -> None:
        env = {"CI": "true", "GITHUB_EVENT_NAME": "push"}
        self.assertFalse(decide(env, ["README.md"])[0])
        self.assertTrue(decide(env, ["factory/repo/pipeline_map_layout.js"])[0])

    def test_a_run_that_asks_for_something_runs_them(self) -> None:
        for env in ({"FULL": "1"}, {"MAP_DRAW": "1"}, {"CHECK_ONLY": "x"}, {"CHECK_ONLY": "0"}):
            with self.subTest(env=env):
                run, why = decide(env, ["tools/hosts/x.sh"])
                self.assertTrue(run)
                self.assertIn(next(iter(env)), why)

    def test_full_and_map_draw_count_only_when_one(self) -> None:
        for env in ({"FULL": "0"}, {"FULL": ""}, {"MAP_DRAW": "0"}, {"MAP_DRAW": "yes"}):
            with self.subTest(env=env):
                run, _ = decide(env, ["tools/hosts/x.sh"])
                self.assertFalse(run)

    def test_the_wide_rows_no_longer_run_them(self) -> None:
        for path in (
            "factory/pipeline/map/core.toml",
            "factory/pipeline/map_imports.py",
            "factory/pipeline/map_imports_drawn.csv",
            "factory/pipeline/checks.toml",
            "factory/pipeline/domains.py",
            "factory/repo/agent_docs_map.py",
            "factory/audit/check_agent_docs.py",
            "factory/ci/unit_extra.csv",
            ".gitmodules",
            "wiki/home.md",
            "wiki/rulings.toml",
            "wiki/decisions/README.md",
            "docs/INDEX.md",
            "docs/pipeline-map/timings.json",
            "ops/hart-ops/AGENTS.md",
            "ops/hart-ops/card_pipeline/x.py",
            ".claude/skills/deploy/SKILL.md",
            ".claude/agents/tool-fixer.md",
            "www/scripts/build_x.py",
            "www/scripts/timeline.py",
            "www/scripts/tests/test_site_views.py",
            "AGENTS.md",
            "jmri/AGENTS.md",
            ".claude/commands/done.md",
            ".claude/settings.json",
            "tools/hartlib/src/hartlib/root.py",
        ):
            with self.subTest(path=path):
                self.assertFalse(decide({}, [path])[0], path)

    def test_a_graph_input_runs_them_only_when_the_derived_graph_differs(self) -> None:
        for differs in (False, True):
            for env in ({}, {"CI": "true", "GITHUB_EVENT_NAME": "pull_request"}):
                with self.subTest(differs=differs, env=env):
                    asked: list[bool] = []
                    run, why = decide(env, ["wiki/projects/ci-trim.md"], differs, asked)
                    self.assertEqual(run, differs, why)
                    self.assertEqual(asked, [bool(env)])

    def test_a_path_the_graph_does_not_read_skips_without_deriving_it(self) -> None:
        asked: list[bool] = []
        run, _ = decide({}, ["README.md", "tools/hosts/x.sh", "wiki/rulings.toml"], True, asked)
        self.assertFalse(run)
        self.assertEqual(asked, [])

    def test_a_submodule_move_runs_them(self) -> None:
        run, why = decide({}, ["external/sts-helpers"])
        self.assertTrue(run)
        self.assertIn("external/sts-helpers", why)

    def test_a_base_that_cannot_be_derived_runs_them(self) -> None:
        with mock.patch.object(GATE, "base_rev", return_value="0" * 40):
            run, why = GATE.graph_changed(ROOT, False)
        self.assertTrue(run)
        self.assertIn("cannot derive", why)

    def test_the_base_and_head_graphs_hash_alike_on_one_commit(self) -> None:
        with mock.patch.object(GATE, "base_rev", return_value="HEAD"):
            run, why = GATE.graph_changed(ROOT, False)
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        if not dirty:
            self.assertFalse(run, why)

    def test_every_file_the_real_graph_reads_is_listed(self) -> None:
        script = r"""
import importlib.util, json, os, sys
from pathlib import Path
root = Path(sys.argv[1]).resolve()
seen = set()
def hook(ev, args):
    if ev == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        seen.add(os.fsdecode(args[0]))
sys.path.insert(0, str(root / "tools/hartlib/src"))
spec = importlib.util.spec_from_file_location("bpm", root / "factory/repo/build_pipeline_map.py")
m = importlib.util.module_from_spec(spec)
sys.addaudithook(hook)
spec.loader.exec_module(m)
m.graph()
out = set()
for p in seen:
    q = Path(p).resolve()
    if q.is_file() and q.is_relative_to(root) and "__pycache__" not in q.parts:
        out.add(q.relative_to(root).as_posix())
print(json.dumps(sorted(out)))
"""
        done = subprocess.run(
            [sys.executable, "-c", script, str(ROOT)], capture_output=True, text=True, timeout=300, check=True
        )
        listed = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        tracked = set(listed.split())
        read = [f for f in json.loads(done.stdout.splitlines()[-1]) if f in tracked]
        self.assertGreater(len(read), 100)
        self.assertEqual(sorted(set(read) - set(GATE.graph_inputs(read))), [], "add them to map_graph_inputs.csv")
        decls = load("unit_decls_for_trace", "factory/ci/unit_decls.py")
        globs = load("docs_unit_tests_for_trace", "factory/ci/docs_unit_tests.py")
        pats = decls.declared("unit-guards test_pipeline_map_draw")
        missed = [f for f in read if not any(globs.glob_match(f, p) for p in pats)]
        self.assertEqual(missed, [], "add these to the drawing job's rows in factory/ci/unit_extra.csv")

    def test_main_exits_0_to_run_and_no_change_to_skip(self) -> None:
        for verdict, code in ((True, 0), (False, GATE.NO_CHANGE)):
            with self.subTest(verdict=verdict), mock.patch.object(GATE, "decide", return_value=(verdict, "why")):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(GATE.main(), code)
                self.assertEqual(out.getvalue(), "why\n")

    def test_check_sh_queues_the_skipped_job_on_the_no_change_exit(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        self.assertIn('  draw_why="$("$PY" factory/ci/map_draw_gate.py)"\n  draw_rc=$?', text)
        want = (
            f'if [[ "$f" == test_pipeline_map_draw.py && "$draw_rc" -eq {GATE.NO_CHANGE} ]]; then\n'
            '    later "unit-guards test_pipeline_map_draw skipped: $draw_why (MAP_DRAW=1 runs it)" true\n'
            "    continue\n"
        )
        self.assertIn(want, text)

    def test_the_docs_path_runs_them_when_the_gate_says_so(self) -> None:
        text = (ROOT / "factory/ci/docs_checks.sh").read_text(encoding="utf-8")
        self.assertIn('draw_why="$("$PY" factory/ci/map_draw_gate.py)"\ndraw_rc=$?\n', text)
        self.assertIn(f"if (( draw_rc == {GATE.NO_CHANGE} )); then", text)
        self.assertIn('units="$(grep -v \'^unit-guards-test_pipeline_map_draw \' <<<"$units")"', text)
        self.assertLess(text.index("draw_rc=$?"), text.rindex('run_lines "$units"'))
        units = subprocess.run(
            [sys.executable, "factory/ci/docs_unit_tests.py"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout
        self.assertIn("unit-guards-test_pipeline_map_draw ", units)

    def test_git_that_cannot_say_runs_them(self) -> None:
        run, why = decide({}, GATE.ChangedFilesError("no merge base with origin/main"))
        self.assertTrue(run)
        self.assertIn("cannot tell what changed", why)

    def test_the_drawing_job_declares_what_the_graph_job_reads(self) -> None:
        decls = load("unit_decls_under_test", "factory/ci/unit_decls.py")
        graph = decls.EXTRA["unit-guards test_pipeline_map"]
        self.assertEqual(sorted(decls.EXTRA["unit-guards test_pipeline_map_draw"]), sorted(graph))

    def test_exit_codes(self) -> None:
        self.assertEqual(GATE.NO_CHANGE, 3)


if __name__ == "__main__":
    unittest.main()
