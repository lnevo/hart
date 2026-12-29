"""jmri/build/anyrail/plan_shape.py on a made-up plan: three decks, none at 0, a helix and a plain climb."""

import math
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/anyrail")
import plan_shape  # noqa: E402


def track(plan, points, headings, zs):
    """Add straight pieces end to end through `points`, each joined to the last."""
    links = []
    for k, (a, b) in enumerate(zip(points, points[1:])):
        i = len(plan)
        # an end's heading points out of the piece, counted the other way round from x and y
        ends = [
            dict(x=a[0], y=a[1], z=zs[k], a=-math.radians(headings[k] + 180)),
            dict(x=b[0], y=b[1], z=zs[k + 1], a=-math.radians(headings[k + 1])),
        ]
        plan.append(dict(index=i, ends=ends, curve=None, cm=math.dist(a, b)))
        if k:
            links.append((i - 1, 1, i, 0))
    return links


class MadeUpPlan(unittest.TestCase):
    def test_a_helix_parts_two_levels_and_a_plain_climb_joins_two_decks(self) -> None:
        plan: list[dict] = []
        lead = [(k * 100.0, 0.0) for k in range(4)]
        links = track(plan, lead, [0] * 4, [40.0] * 4)
        turn = range(0, 901, 30)  # two and a half turns of radius 60 cm, from 40 cm up to 80 cm
        ring = [(300 + 60 * math.sin(math.radians(d)), 60 - 60 * math.cos(math.radians(d))) for d in turn]
        links += [(2, 1, 3, 0), *track(plan, ring, list(turn), [40 + 40 * d / 900 for d in turn])]
        x, y = ring[-1]
        away = [(x - 100.0 * k, y) for k in range(8)]
        links += [(len(plan) - 1, 1, len(plan), 0), *track(plan, away, [180] * 8, [80] * 4 + [85, 90, 90, 90])]
        found = plan_shape.shape(plan, links)

        self.assertEqual([d.cm for d in found.decks], [40, 80, 90])
        self.assertEqual(found.levels, ((0,), (1, 2)))
        self.assertEqual([(c.foot_cm, c.top_cm, c.helix) for c in found.climbs], [(40, 80, True), (80, 90, False)])
        helix, climb = found.climbs
        self.assertAlmostEqual(helix.turn_deg, 900)
        self.assertEqual((round(climb.cm), round(climb.grade_pct)), (200, 5))
        self.assertEqual(found.cut_cm(helix), 75)
        self.assertEqual(
            plan_shape.level_names(found, {"yard": 38, "town": 80, "attic": None}), ["yard", "town", "town"]
        )


if __name__ == "__main__":
    unittest.main()
