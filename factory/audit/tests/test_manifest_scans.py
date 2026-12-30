"""The inputs golden.toml declares cover what each golden step and the remote profile zip read."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit", "factory/pipeline", "factory/agent", "tools/hosts/remote")
import build_remote_profile as brp  # noqa: E402
import snapshot_golden as G  # noqa: E402
import snapshot_outputs as S  # noqa: E402
from hartlib.layout import level_masts  # noqa: E402
from hartlib.core import paths  # noqa: E402


# what the site build's own views read (site_views: the LCOS mast sheets,
# docs/wiring/scripts/lcos_head_rules.py, read masts.csv, the SML snapshot and the lower level plan)
PORTAL_VIEWS = tuple(
    p.relative_to(paths.REPO_ROOT).as_posix()
    for p in (level_masts.PATH, level_masts.SML_SNAPSHOT, paths.REPO_ROOT / "docs/wiring/lcos-lower-plan.json")
) + (
    # why: the site's industries (ops/hart-ops/publications/build_industries_json.py)
    "ops/hart-ops/data/industries.csv",
    "ops/hart-ops/data/HART_Spot_Waybills.csv",
    # why: the rule page's data (site_views) and the counts on behind/agents.html (agents_page)
    "wiki/rulings.toml",
    "archive/rulings-withdrawn.toml",
    ".claude/agents/*.md",
    ".claude/skills/*/SKILL.md",
    ".claude/commands/done.md",
    ".claude/workflows/*.js",
    ".claude/settings.json",
    "factory/pipeline/checks.toml",
    "factory/ci/guards.sh",
)


# what each golden step reads of PORTAL_VIEWS: site_views.py builds the site data, prepare_site.py all of it
GOLDEN_VIEWS = {
    "site": PORTAL_VIEWS,
    "site-data": tuple(p for p in PORTAL_VIEWS if not p.startswith((".claude/", "factory/"))),
}
# the modules each golden step's script imports, check_rulings.py included, which the builders import when called
GOLDEN_SCRIPTS = {"site": "prepare_site", "site-data": "site_views"}
LOADED = """import sys, hartlib.root
hartlib.root.use("www/scripts", "factory/audit")
import {script}, check_rulings
files = (getattr(m, "__file__", None) or "" for m in list(sys.modules.values()))
print("\\n".join(sorted(f for f in files if f.startswith(str(hartlib.root.REPO_ROOT)))))
"""


def git_list(*globs: str) -> set[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--", *(f":(glob){g}" for g in globs)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {p for p in out.split("\0") if p}


class GoldenInputsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.inputs = {s.name: s.inputs for s in S.contract_build(S.default_contract()).steps}

    def uncovered(self, step: str, files: set[str]) -> list[str]:
        return sorted(p for p in files if not G.covers(self.inputs[step], p))

    def test_each_golden_step_declares_the_portal_views_it_reads(self) -> None:
        for step, globs in GOLDEN_VIEWS.items():
            for g in globs:
                with self.subTest(step=step, glob=g):
                    files = git_list(g)
                    self.assertTrue(files, g)
                    self.assertEqual([], self.uncovered(step, files), f"add to the inputs of {step} in {S.GOLDEN_TOML}")

    def test_each_golden_step_declares_the_modules_it_loads(self) -> None:
        env = {**os.environ, "PYTHONPATH": str(ROOT / "tools/hartlib/src")}
        for step, script in GOLDEN_SCRIPTS.items():
            with self.subTest(step=step):
                code = [sys.executable, "-c", LOADED.format(script=script)]
                out = subprocess.run(code, cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout
                files = {Path(p).relative_to(ROOT).as_posix() for p in out.split("\n") if p} & git_list("**")
                self.assertIn("factory/audit/check_rulings.py", files)
                self.assertEqual([], self.uncovered(step, files), f"add to the inputs of {step} in {S.GOLDEN_TOML}")

    def test_the_remote_profile_zip_names_the_files_its_builder_reads(self) -> None:
        read: set[Path] = {Path(brp.__file__).resolve()}
        opened = Path.open

        def spy(path: Path, *args: Any, **kw: Any) -> Any:
            read.add(path)
            return opened(path, *args, **kw)

        with mock.patch.object(Path, "open", spy):
            brp.entries()
        files = {p.relative_to(ROOT).as_posix() for p in read}
        source = S.default_contract().kind_of("site/remote/HART_Remote_JMRI.zip").source
        self.assertEqual([], sorted(p for p in files if not G.covers(source, p)))
        self.assertEqual([], [g for g in source if not any(G.covers((g,), p) for p in files)])


if __name__ == "__main__":
    unittest.main()
