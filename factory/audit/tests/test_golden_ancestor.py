"""Lane G1 of wiki/projects/ci-repeat-work.md: a base not cached starts from the nearest cached main build."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline", "factory/audit/tests")
import golden_reads as R  # noqa: E402
import snapshot_golden as G  # noqa: E402
import snapshot_outputs as S  # noqa: E402
import test_golden_reads as TR  # noqa: E402
import test_snapshot_golden as T  # noqa: E402

BUILT = r"^built \d+ s$"


class AncestorTest(unittest.TestCase):
    # why: ReuseTest's repo and helpers (not its tests), and FallbackTest's stamped base
    repo: Path
    base: str
    engine: Path
    cache: Path
    contract: S.Contract
    steps: tuple[S.BuildStep, ...]
    setUp = T.ReuseTest.setUp
    commit = T.ReuseTest.commit
    stamped = TR.FallbackTest.stamped

    def build(self) -> S.Build:
        return S.Build(self.steps, outputs=lambda copy: [])

    def cache_main(self) -> str:
        # why: a main build in the cache, as an earlier PR's make ready leaves it
        G.cached(self.repo, self.base, self.cache, self.build(), (self.engine,))
        return self.base

    def main_moves(self, files: dict[str, bytes]) -> None:
        self.commit(files)
        self.base = T.git(self.repo, "rev-parse", "HEAD")

    def golden(self) -> tuple[list[str], list[str], dict[str, str], dict[str, str]]:
        gate = G.Gate(self.cache, self.contract, (self.engine,), self.build())
        lines, notes = G.golden(self.repo, self.base, gate)

        def side(name: str) -> dict[str, str]:
            rows = (n.removeprefix(f"{name} ").split(": ", 1) for n in notes if n.startswith(f"{name} "))
            return {k: v for k, v in rows if k in {s.name for s in self.steps}}

        return lines, notes, side("base"), side("head")

    def test_a_cached_ancestor_with_an_unrelated_change_reuses_every_step(self) -> None:
        start = self.cache_main()
        self.main_moves({"wiki/w.md": b"main\n"})
        self.commit({"www/p.html": b"<p>two\n"})
        lines, notes, base, head = self.golden()
        self.assertRegex(notes[0], rf"^base \w+: built in \d+ s, from the cached {start[:12]}$")
        self.assertEqual({s.name: G.REUSED for s in self.steps}, base)
        self.assertEqual((G.REUSED, G.REUSED), (head["gen"], head["down"]))
        self.assertEqual(["changed site/p.html (bytes)"], lines)

    def test_a_changed_input_rebuilds_its_step_and_what_reads_its_output(self) -> None:
        self.cache_main()
        self.main_moves({"a/src.txt": b"main\n"})
        self.commit({"www/p.html": b"<p>two\n"})
        lines, _, base, head = self.golden()
        self.assertRegex(base["gen"], BUILT)
        self.assertRegex(base["down"], BUILT)
        self.assertEqual(G.REUSED, base["site"])
        self.assertEqual("main\n", (self.cache_of(self.base) / "outputs/out/b.txt").read_text())
        self.assertEqual((G.REUSED, G.REUSED), (head["gen"], head["down"]))
        self.assertEqual(["changed site/p.html (bytes)"], lines)

    def test_a_loose_file_main_changed_builds_the_fallback_step(self) -> None:
        self.cache_main()
        self.main_moves({"lib/x.py": b"main\n"})
        self.commit({"www/p.html": b"<p>two\n"})
        _, _, base, _ = self.golden()
        self.assertRegex(base["gen"], BUILT)
        self.assertEqual(G.REUSED, base["site"])

    def test_no_cached_ancestor_builds_fully(self) -> None:
        self.main_moves({"wiki/w.md": b"main\n"})
        self.commit({"www/p.html": b"<p>two\n"})
        _, notes, base, _ = self.golden()
        self.assertRegex(notes[0], r"^base \w+: built in \d+ s$")
        self.assertEqual([], [n for n, how in base.items() if how == G.REUSED])

    def test_an_ancestor_of_another_engine_or_past_the_bound_is_not_used(self) -> None:
        self.cache_main()
        self.main_moves({"wiki/w.md": b"one\n"})
        self.main_moves({"wiki/w.md": b"two\n"})
        with mock.patch.object(G, "ANCESTORS", 1):
            self.assertIsNone(G.nearest(self.repo, self.base, self.cache, (self.engine,)))
        self.assertIsNotNone(G.nearest(self.repo, self.base, self.cache, (self.engine,)))
        self.engine.write_text("v2\n")
        self.assertIsNone(G.nearest(self.repo, self.base, self.cache, (self.engine,)))

    def test_a_cached_entry_with_a_failed_step_is_not_used(self) -> None:
        start = self.cache_main()
        manifest = self.cache_of(start) / S.MANIFEST_NAME
        manifest.write_text(manifest.read_text().replace('"status": "ok"', '"status": "failed"', 1))
        self.main_moves({"wiki/w.md": b"main\n"})
        self.assertIsNone(G.nearest(self.repo, self.base, self.cache, (self.engine,)))

    def test_a_reused_step_carries_its_stamps_so_the_head_can_reuse_it(self) -> None:
        self.stamped(("a/src.txt",))
        self.cache_main()
        self.main_moves({"lib/x.py": b"main\n"})
        self.commit({"lib/x.py": b"head\n"})
        lines, _, base, head = self.golden()
        self.assertEqual((G.REUSED, G.REUSED), (base["gen"], head["gen"]))
        self.assertTrue((R.folder(self.cache_of(self.base) / S.LOGS, "gen") / "gen.json").is_file())
        self.assertEqual([], lines)

    def cache_of(self, commit: str) -> Path:
        return next(p for p in self.cache.iterdir() if p.name.startswith(f"{commit}-"))


if __name__ == "__main__":
    unittest.main()
