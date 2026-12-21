from __future__ import annotations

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
        self.gate = G.Gate(self.tmp / "cache", S.Contract(), (self.engine,), self.build)

    def commit(self, files: dict[str, bytes]) -> str:
        write(self.repo, files)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "c")
        return git(self.repo, "rev-parse", "HEAD")

    def cache_ancestor(self, commit: str | None = None) -> Path:
        return G.cached(self.repo, commit or self.ancestor, self.gate.cache, self.build, (self.engine,))[0]

    def base_steps(self, base: str) -> dict[str, str]:
        folder = G.entry(self.repo, base, self.gate.cache, (self.engine,))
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
        folder = G.entry(self.repo, base, self.gate.cache, (self.engine,))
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
        self.assertTrue(found and found[1] == mid)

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
        with (
            mock.patch.object(G, "has_contract", return_value=True),
            mock.patch.object(G, "changed_files", return_value=paths),
        ):
            return not ready_tools.golden_skip(G, ROOT, "b" * 40)

    def test_a_data_csv_runs_golden_and_its_panels_outputs_are_not_compared(self) -> None:
        self.assertTrue(self.runs("jmri/layouts/hart/data/x.csv"))
        with (
            mock.patch.object(S, "publication_outputs", return_value=[]),
            mock.patch.object(S, "site_view_outputs", return_value=[]),
        ):
            self.assertEqual(list(S.PARKED), S.output_paths(ROOT))

    def test_the_site_inputs_cover_a_schematic_build_script_so_it_runs_golden(self) -> None:
        self.assertTrue(self.runs("jmri/build/schematic/build_masts.py"))

    def test_a_factory_agent_script_alone_does_not_run_golden(self) -> None:
        self.assertFalse(self.runs("factory/agent/x.py"))

    def test_a_note_under_no_input_does_not_run_golden(self) -> None:
        self.assertFalse(self.runs("wiki/x.md", "factory/audit/y.py"))

    def test_parked_ctc_alone_runs_golden(self) -> None:
        self.assertTrue(self.runs(S.PARKED[0] + "/x.xml"))

    def test_the_hart_contract_names_no_panels_build_fallback_or_gate(self) -> None:
        contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        self.assertNotIn("panels", [s.name for s in S.contract_build(contract).steps])
        self.assertNotIn("panels", dict(contract.inputs))
        self.assertFalse(hasattr(contract, "fallback"))


if __name__ == "__main__":
    unittest.main()
