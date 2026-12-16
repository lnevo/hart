from __future__ import annotations

import csv
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/pipeline", "factory/agent", "factory/audit/tests")
import snapshot_golden as G  # noqa: E402
import snapshot_outputs as S  # noqa: E402
import ready_tools  # noqa: E402
from test_snapshot_golden import git, write  # noqa: E402


class AncestorReuseTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        self.commit({"a/src.txt": b"one\n", "www/p.html": b"<p>\n"})
        self.ancestor = git(self.repo, "rev-parse", "HEAD")
        self.engine = self.tmp / "engine.py"
        self.engine.write_text("v1\n")
        self.steps = (
            S.BuildStep("gen", ("sh", "-c", "mkdir -p out && cp a/src.txt out/a.txt"), inputs=("a/**",)),
            S.BuildStep(
                "site",
                ("sh", "-c", "mkdir -p {snapshot}/site && cp www/p.html {snapshot}/site/"),
                keep="site",
                inputs=("www/**",),
            ),
        )
        self.build = S.Build(self.steps, outputs=lambda copy: [])
        self.gate = G.Gate(self.tmp / "cache", S.Contract(ignored=("wiki/**",)), (self.engine,), self.build)

    def commit(self, files: dict[str, bytes]) -> str:
        write(self.repo, files)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "c")
        return git(self.repo, "rev-parse", "HEAD")

    def cache_ancestor(self, commit: str | None = None) -> Path:
        return G.cached(self.repo, commit or self.ancestor, self.gate.cache, self.build, (self.engine,))[0]

    def base_steps(self, base: str) -> dict[str, str]:
        folder = self.gate.cache / G.cache_key(base, (self.engine,))
        return {s.name: s.why for s in S.read_manifest(folder / S.MANIFEST_NAME).steps}

    def run_golden(self, base: str) -> list[str]:
        return G.golden(self.repo, base, self.gate, self.commit({"wiki/h.md": b"h\n"}))[1]

    def test_an_ancestor_with_unchanged_inputs_is_reused_for_that_step(self) -> None:
        self.cache_ancestor()
        base = self.commit({"www/p.html": b"<p>two\n"})
        notes = self.run_golden(base)
        self.assertEqual({"gen": G.REUSED}, {k: v for k, v in self.base_steps(base).items() if v})
        self.assertIn(f"base built from cached ancestor {self.ancestor[:12]}, reused steps: gen", notes)

    def test_a_changed_input_builds_the_step(self) -> None:
        self.cache_ancestor()
        base = self.commit({"a/src.txt": b"two\n"})
        self.run_golden(base)
        self.assertEqual({"gen": "", "site": G.REUSED}, self.base_steps(base))
        folder = self.gate.cache / G.cache_key(base, (self.engine,))
        self.assertEqual("two\n", (folder / "outputs/out/a.txt").read_text())

    def test_an_entry_with_a_failed_step_is_never_the_ancestor(self) -> None:
        failing = S.Build((S.BuildStep("bad", ("false",), inputs=("a/**",)),), outputs=lambda copy: [])
        G.cached(self.repo, self.ancestor, self.gate.cache, failing, (self.engine,))
        base = self.commit({"www/p.html": b"<p>two\n"})
        notes = self.run_golden(base)
        self.assertFalse(any("cached ancestor" in n for n in notes))
        self.assertNotIn(G.REUSED, self.base_steps(base).values())

    def test_a_cached_commit_that_is_not_an_ancestor_is_never_used(self) -> None:
        git(self.repo, "checkout", "-q", "-b", "side")
        side = self.commit({"a/other.txt": b"x\n"})
        git(self.repo, "checkout", "-q", "main")
        self.cache_ancestor(side)
        base = self.commit({"www/p.html": b"<p>two\n"})
        self.assertIsNone(G.newest_ancestor(self.repo, base, self.gate.cache, (self.engine,)))

    def test_an_entry_from_another_engine_is_never_used(self) -> None:
        self.cache_ancestor()
        self.engine.write_text("v2\n")
        base = self.commit({"www/p.html": b"<p>two\n"})
        self.assertIsNone(G.newest_ancestor(self.repo, base, self.gate.cache, (self.engine,)))

    def test_the_newest_cached_ancestor_wins(self) -> None:
        self.cache_ancestor()
        mid = self.commit({"www/p.html": b"<p>mid\n"})
        self.cache_ancestor(mid)
        base = self.commit({"a/src.txt": b"two\n"})
        found = G.newest_ancestor(self.repo, base, self.gate.cache, (self.engine,))
        self.assertTrue(found and found.name.startswith(mid))

    def test_a_cached_base_is_not_rebuilt_from_an_ancestor(self) -> None:
        self.cache_ancestor()
        base = self.commit({"www/p.html": b"<p>two\n"})
        self.cache_ancestor(base)
        _, old = G.from_ancestor(self.repo, base, self.build, self.gate, S.Contract())
        self.assertEqual("", old)
        shutil.rmtree(self.gate.cache)
        self.assertEqual("", G.from_ancestor(self.repo, base, self.build, self.gate, S.Contract())[1])


class GateTriggerTest(unittest.TestCase):
    def runs(self, *paths: str) -> bool:
        with mock.patch.object(G, "changed_files", return_value=paths):
            return ready_tools.panels_changed(G, ROOT, "b" * 40)

    def test_a_data_file_runs_golden(self) -> None:
        self.assertTrue(self.runs("jmri/layouts/hart/data/x.csv"))

    def test_a_note_alone_skips(self) -> None:
        self.assertFalse(self.runs("jmri/AGENTS.md"))

    def test_runner_plumbing_alone_skips(self) -> None:
        self.assertFalse(self.runs("tools/hosts/x.sh"))

    def test_a_kept_script_runs(self) -> None:
        self.assertTrue(self.runs("jmri/layouts/hart/scripts/layout_facts.py"))

    def test_an_unused_script_skips(self) -> None:
        self.assertFalse(self.runs("jmri/layouts/hart/scripts/diagnose_x.py"))

    def test_one_consequential_file_among_skipped_ones_runs(self) -> None:
        self.assertTrue(self.runs("jmri/AGENTS.md", "tools/hosts/x.sh", "jmri/layouts/hart/data/x.csv"))

    def test_a_test_file_under_a_panels_input_skips(self) -> None:
        self.assertFalse(self.runs("jmri/build/schematic/test_x.py", "cats/tests/t.py"))

    def test_every_script_a_panels_step_runs_is_kept(self) -> None:
        contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        with (ROOT / "jmri/build/schematic/panel_code.csv").open() as f:
            patterns = [r["pattern"] for r in csv.DictReader(f)]
        scripts = [p for p in patterns if p.startswith("jmri/layouts/hart/scripts/")]
        self.assertTrue(scripts)
        self.assertEqual([], [p for p in scripts if p not in contract.gate_keep])

    def test_a_gate_table_must_hold_lists_of_strings(self) -> None:
        bad = Path(tempfile.mkdtemp()) / "g.toml"
        self.addCleanup(shutil.rmtree, bad.parent)
        bad.write_text('[gate]\nskip = "x"\n')
        with self.assertRaisesRegex(S.SnapshotError, "skip must be a list of strings"):
            S.read_contract(bad)


if __name__ == "__main__":
    unittest.main()
