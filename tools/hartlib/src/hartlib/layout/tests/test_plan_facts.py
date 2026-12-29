import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import railroad_facts as rf  # noqa: E402
import hartlib.layout.plan_facts as plan_facts  # noqa: E402
from hartlib.core.errors import FactsError  # noqa: E402

PATH = Path("plan_overrides.json")


def ends(*found: object) -> dict:
    return {"edits": [{"op": "relabel", "places": []}, {"op": "end", "ends": list(found)}]}


class HelixTracks(unittest.TestCase):
    def test_railroad_facts_gives_the_same_names(self) -> None:
        names = (
            "TRACK_LABELS",
            "HelixTrack",
            "PlanOverrides",
            "read_helix_tracks",
            "read_plan_overrides",
            "track_labels",
        )
        for name in names:
            self.assertIs(getattr(rf, name), getattr(plan_facts, name), name)

    def test_the_staging_helix_ends(self) -> None:
        lower_level = ends(
            [7, "thrown", "Up", "helix", "x"],
            [9, "closed", "Yard", "track"],
            "text",
            [11, "closed", "Down", "helix", "y"],
        )
        self.assertEqual(plan_facts._helix_feet(lower_level, PATH), {"Up": "7", "Down": "11"})
        self.assertEqual(plan_facts._helix_feet({}, PATH), {})

    def test_what_stops_the_staging_helix_ends(self) -> None:
        cases = {
            "is not [switch, leg, name, helix, to]": ends([7, "thrown", "Up", "helix"]),
            "helix end at Switch 7 is named ''": ends([7, "thrown", "", "helix", "x"]),
            "helix end at Switch 9 is named 'Up'": ends(
                [7, "thrown", "Up", "helix", "x"], [9, "closed", "Up", "helix", "y"]
            ),
        }
        for message, lower_level in cases.items():
            with self.subTest(message=message):
                with self.assertRaises(FactsError) as ctx:
                    plan_facts._helix_feet(lower_level, PATH)
                self.assertIn("plan_overrides.json[lower]:", str(ctx.exception))
                self.assertIn(message, str(ctx.exception))

    def test_the_main_upper_helix_map(self) -> None:
        self.assertEqual(
            plan_facts._helix_tops({"helix": {"131A": "Up", 233: "Down"}}, PATH), {"Up": "131A", "Down": "233"}
        )
        cases: dict[str, dict[str, object]] = {
            "`helix` is a map of switch to helix track name, not None": {},
            "`helix` is a map of switch to helix track name, not ['Up']": {"helix": ["Up"]},
            "helix entry 131A is named ''": {"helix": {"131A": ""}},
            "helix entry 233 is named 'Up'": {"helix": {"131A": "Up", "233": "Up"}},
        }
        for message, upper in cases.items():
            with self.subTest(message=message):
                with self.assertRaises(FactsError) as ctx:
                    plan_facts._helix_tops(upper, PATH)
                self.assertIn("plan_overrides.json[main_upper]: " + message, str(ctx.exception))

    def test_track_labels(self) -> None:
        self.assertEqual(plan_facts.track_labels({}), {})
        self.assertEqual(plan_facts.track_labels({plan_facts.TRACK_LABELS: {"Up": "Helix Up"}}), {"Up": "Helix Up"})
        for bad in (["Up"], {"Up": " "}, {"": "x"}, {"Up": 1}):
            with self.subTest(bad=bad), self.assertRaisesRegex(FactsError, "is not an object of plan name to label"):
                plan_facts.track_labels({plan_facts.TRACK_LABELS: bad})


if __name__ == "__main__":
    unittest.main()
