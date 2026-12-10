from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType
from typing import ClassVar

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HAS_AUDIO = all(importlib.util.find_spec(m) is not None for m in ("numpy", "scipy"))


@unittest.skipUnless(HAS_AUDIO, "numpy and scipy are not installed (requirements.txt)")
class Arranger(unittest.TestCase):
    S: ClassVar[ModuleType]

    @classmethod
    def setUpClass(cls) -> None:
        spec = importlib.util.spec_from_file_location("soundtrack_test", ROOT / "tools/promo/soundtrack.py")
        assert spec is not None and spec.loader is not None
        cls.S = importlib.util.module_from_spec(spec)
        sys.modules["soundtrack_test"] = cls.S
        spec.loader.exec_module(cls.S)

    def tracks(self, seconds: float = 4.0):
        import numpy as np

        n = int(seconds * self.S.SR)
        return self.S.Tracks(*(np.zeros(n) for _ in range(7)))

    def kit(self):
        import numpy as np

        return self.S.Kit(*(np.ones(10) for _ in range(4)))

    def beat(self, kind: str, pos: int = 0, hit: bool = False):
        return self.S.Beat(number=4 + pos, t=1.0, length=0.6, kind=kind, pos=pos, chord=1, hit=hit)

    def test_a_render_is_the_same_every_time_and_as_long_as_the_cue(self) -> None:
        cue = self.S.CUES["site"]
        one, two = self.S.render("site"), self.S.render("site")
        self.assertEqual(one.shape, (int(cue.beats * 60.0 / cue.bpm * self.S.SR), 2))
        self.assertTrue((one == two).all())

    def test_drums_kick_on_rise_and_full_beats_only(self) -> None:
        for kind, kicked in (("intro", False), ("rise", True), ("full", True)):
            tr = self.tracks()
            kicks: list[float] = []
            self.S._drums(tr, self.kit(), self.beat(kind), kicks)
            self.assertEqual(kicks, [1.0] if kicked else [], kind)

    def test_a_full_beat_off_a_hit_claps_on_two_and_four(self) -> None:
        sr = self.S.SR
        for pos, clap in ((0, False), (1, True)):
            tr = self.tracks()
            kit = self.S.Kit(
                kick=self.kit().kick * 0, clap=self.kit().clap, hat=self.kit().hat * 0, open_hat=self.kit().open_hat * 0
            )
            self.S._drums(tr, kit, self.beat("full", pos=pos), [])
            self.assertEqual(bool(tr.drums[sr : sr + 10].any()), clap, pos)

    def test_bass_plays_on_a_hit_and_on_full_beats_not_in_the_intro(self) -> None:
        for at, plays in ((self.beat("intro"), False), (self.beat("intro", hit=True), True), (self.beat("full"), True)):
            tr = self.tracks()
            self.S._bass(tr, at)
            self.assertEqual(bool(tr.bass.any()), plays, at)

    def test_the_pad_changes_chord_on_the_first_beat_of_a_bar(self) -> None:
        for pos, plays in ((0, True), (2, False)):
            tr = self.tracks(8.0)
            self.S._pad(tr, self.beat("full", pos=pos))
            self.assertEqual(bool(tr.pad_l.any() and tr.pad_r.any()), plays, pos)

    def test_the_sidechain_ducks_the_bass_under_a_kick(self) -> None:
        tr = self.tracks()
        tr.bass[:] = 1.0
        self.S._sidechain(tr, [1.0])
        sr = self.S.SR
        self.assertAlmostEqual(tr.bass[sr], 0.4)
        self.assertEqual(tr.bass[0], 1.0)
        self.assertEqual(tr.drums.any(), False)


if __name__ == "__main__":
    unittest.main()
