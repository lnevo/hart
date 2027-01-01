"""hartlib.layout.layer_files: one file per layer kind, a section per sheet, read and written in one format."""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")

import hartlib.root  # noqa: E402
from hartlib.layout import layer_files as L  # noqa: E402
from hartlib.layout import track_names as T  # noqa: E402

SHEETS = ["lower", "main_upper"]  # publish_draft.INPUTS' layer stems


class RepoFiles(unittest.TestCase):
    def test_every_kind_is_one_file_with_both_sheets_and_no_per_sheet_file(self) -> None:
        for kind in L.KINDS:
            self.assertEqual(L.sheets(kind), SHEETS, kind)
            text = L.path(kind).read_text(encoding="utf-8")
            self.assertEqual(text, L.dumps(json.loads(text)), kind)
        self.assertEqual(sorted(L.SCHEMATIC.glob("*.*.json")), [])

    def test_a_section_is_what_the_old_file_held(self) -> None:
        self.assertEqual(L.read("plan_overrides", "lower")["level"], 1)
        self.assertTrue(L.read("preferences", "main_upper")["revision"])
        self.assertIsInstance(L.read("signals", "lower")["signals"], list)

    def test_plugin_reads_the_same_sections(self) -> None:
        plugin = hartlib.root.REPO_ROOT / "external/model-railroad-skills/plugins/schematic-maps"
        if not (plugin / "schematic/layers.py").exists():
            self.skipTest("plugin submodule not checked out")
        with unittest.mock.patch.object(sys, "path", list(sys.path)):
            hartlib.root.use(".", root=plugin)
            from schematic import layers
        if not hasattr(layers, "read_layer"):
            self.skipTest("plugin older than 0.1.49")
        data = Path(tempfile.mkdtemp())  # the plugin knows no permanent numbers: it reads the files filled
        self.addCleanup(shutil.rmtree, data)
        for kind in L.KINDS:
            L.path(kind, data).write_text(L.dumps(L.read_file(kind)), encoding="utf-8")
            for sheet in SHEETS:
                self.assertEqual(layers.read_layer(sheet, kind, data), L.read(kind, sheet), (kind, sheet))


class Temp(unittest.TestCase):
    def setUp(self) -> None:
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.data)
        self.put("plan_overrides", {"_sections": True, "_note": "n", "lower": {"a": 1}, "main_upper": {"b": [2]}})

    def put(self, kind: str, whole) -> Path:
        p = self.data / f"{kind}.json"
        p.write_text(json.dumps(whole) if not isinstance(whole, str) else whole, encoding="utf-8")
        return p

    def fails(self, call, pattern: str) -> None:
        with self.assertRaisesRegex(L.LayerFileError, pattern):
            call()

    def test_read_and_sheets(self) -> None:
        self.assertEqual(L.read("plan_overrides", "main_upper", self.data), {"b": [2]})
        self.assertEqual(L.sheets("plan_overrides", self.data), SHEETS)
        self.assertEqual(L.Section("plan_overrides", "lower", self.data).read(), {"a": 1})
        self.assertEqual(L.Section("plan_overrides", "lower", self.data).name, "plan_overrides.json[lower]")

    def test_texts_replace_one_section_and_keep_the_rest(self) -> None:
        got = L.texts({("plan_overrides", "lower"): {"a": 3}}, self.data)
        p = self.data / "plan_overrides.json"
        self.assertEqual(list(got), [p])
        self.assertEqual(
            got[p], L.dumps({"_sections": True, "_note": "n", "lower": {"a": 3}, "main_upper": {"b": [2]}})
        )
        self.assertEqual(
            got[p],
            '{\n "_sections": true,\n "_note": "n",\n "lower": {\n  "a": 3\n },\n'
            ' "main_upper": {\n  "b": [\n   2\n  ]\n }\n}\n',
        )

    def test_write_two_sections_at_once_and_only_when_changed(self) -> None:
        p = self.data / "plan_overrides.json"
        self.assertEqual(
            L.write({("plan_overrides", "lower"): {"a": 4}, ("plan_overrides", "main_upper"): {"é": 5}}, self.data),
            [p],
        )
        self.assertEqual(json.loads(p.read_text(encoding="utf-8"))["main_upper"], {"é": 5})
        self.assertIn("é", p.read_text(encoding="utf-8"))  # written as UTF-8, not escaped
        before = p.stat().st_mtime_ns
        self.assertEqual(L.write({("plan_overrides", "lower"): {"a": 4}}, self.data), [])
        self.assertEqual(p.stat().st_mtime_ns, before)
        self.assertFalse(L.Section("plan_overrides", "lower", self.data).write({"a": 4}))
        self.assertTrue(L.Section("plan_overrides", "lower", self.data).write({"a": 5}))

    def test_section_of_text(self) -> None:
        s = L.Section("plan_overrides", "main_upper", self.data)
        self.assertEqual(s.of(L.dumps({"_sections": True, "main_upper": {"r": 7}}), "x@main"), {"r": 7})
        self.fails(lambda: s.of('{"revision": 7}', "x@main"), r"x@main: not a layer file of sections")
        self.assertIn('"x": 1', s.text_with({"x": 1}))

    def test_unknown_kind(self) -> None:
        self.fails(lambda: L.path("hints", self.data), "layer kind 'hints': the layer files are plan_overrides")
        self.fails(lambda: L.read("overrides", "lower", self.data), "layer kind 'overrides'")

    def test_missing_file(self) -> None:
        self.fails(lambda: L.read("preferences", "lower", self.data), r"preferences.json: cannot be read")

    def test_bad_json_and_not_sections(self) -> None:
        self.put("plan_overrides", "{")
        self.fails(lambda: L.read("plan_overrides", "lower", self.data), "plan_overrides.json: not JSON")
        self.put("plan_overrides", {"lower": {}})
        self.fails(lambda: L.read("plan_overrides", "lower", self.data), '"_sections": true')
        self.put("plan_overrides", {"_sections": "yes", "lower": {}})
        self.fails(lambda: L.read("plan_overrides", "lower", self.data), '"_sections": true')
        self.put("plan_overrides", [1])
        self.fails(lambda: L.read("plan_overrides", "lower", self.data), "not a layer file of sections")

    def test_a_section_that_is_not_an_object(self) -> None:
        self.put("plan_overrides", {"_sections": True, "lower": [], "main_upper": {}, "_n": "notes may be text"})
        self.fails(lambda: L.read("plan_overrides", "main_upper", self.data), r"section\(s\) lower are not objects")

    def test_missing_section_is_an_error_not_empty(self) -> None:
        self.fails(lambda: L.read("plan_overrides", "upper", self.data), "no section 'upper' .it has lower, main_upper")
        self.fails(lambda: L.texts({("plan_overrides", "upper"): {}}, self.data), "no section 'upper'")

    def test_a_note_key_is_no_sheet(self) -> None:
        self.fails(lambda: L.read("plan_overrides", "_note", self.data), "'_note' is no sheet name")
        self.fails(lambda: L.texts({("plan_overrides", "_note"): {}}, self.data), "is no sheet name")

    def test_a_new_section_must_be_an_object(self) -> None:
        self.fails(
            lambda: L.texts({("plan_overrides", "lower"): [1]}, self.data),
            "section 'lower': must be an object, not list",
        )

    def test_an_old_per_sheet_file_beside_it_stops(self) -> None:
        (self.data / "staging.plan_overrides.json").write_text("{}", encoding="utf-8")
        self.fails(
            lambda: L.read("plan_overrides", "main_upper", self.data),
            "staging.plan_overrides.json beside plan_overrides.json: move each into its section",
        )
        self.fails(lambda: L.write({("plan_overrides", "main_upper"): {}}, self.data), "beside plan_overrides.json")


# what the three builders write (T6b): the keys that moved out of plan_overrides.json into plan_generated.json
MOVED = {
    "lower": ["stations", "control_points", "station_tracks", "_control_points", "milepost_route", "_main_lines"],
    "main_upper": ["control_points", "stations", "_control_points", "main_route"],
}


def split_one_file(whole: dict) -> tuple[dict, dict]:
    """The one-file plan_overrides of before T6b as (hand, generated), the way the migration cut it."""
    hand, gen = json.loads(json.dumps(whole)), {"_sections": True, "lower": {}, "main_upper": {}}
    for sheet, keys in MOVED.items():
        for k in keys:
            gen[sheet][k] = hand[sheet].pop(k)
    return hand, gen  # the main flags stayed on its `name` edit then; the name store makes that edit now


class PlanGenerated(unittest.TestCase):
    ONE_FILE = Path(__file__).resolve().parent / "fixtures" / "plan_overrides_one_file.json"

    def test_the_merged_view_is_the_one_file_it_was_cut_from(self) -> None:
        whole = json.loads(self.ONE_FILE.read_text(encoding="utf-8"))
        hand, gen = split_one_file(whole)
        self.assertFalse(set(gen["lower"]) & set(hand["lower"]))
        self.assertEqual(L.merge(hand, gen), whole)

    def test_a_hand_value_wins_and_a_generated_key_is_never_taken_from_the_hand_file(self) -> None:
        merged = L.merge(
            {"_sections": True, "lower": {"a": 1, "edits": []}}, {"_sections": True, "lower": {"a": 2, "b": 3}}
        )
        self.assertEqual(merged["lower"], {"a": 1, "edits": [], "b": 3})

    def test_a_generated_section_with_no_hand_section_is_its_own(self) -> None:
        self.assertEqual(
            L.merge({"_sections": True}, {"_sections": True, "main_upper": {"a": 1}})["main_upper"], {"a": 1}
        )
        self.assertNotIn(
            L.NAME_MAIN, L.merge({"_sections": True}, {"_sections": True, "lower": {L.NAME_MAIN: []}})["lower"]
        )

    def test_the_repo_files_merge_to_a_whole_view_and_the_hand_file_has_no_generated_key(self) -> None:
        hand = L.read_file("plan_overrides")
        for sheet, keys in MOVED.items():
            self.assertEqual([k for k in keys if k in hand[sheet]], [], sheet)
        merged = L.merged()
        self.assertEqual(L.merged_section("lower"), merged["lower"])
        self.assertIn("main_route", merged["main_upper"])
        self.assertIn("milepost_route", merged["lower"])

    def test_a_generated_write_replaces_its_keys_only_and_never_touches_the_hand_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            hand, gen = split_one_file(json.loads(self.ONE_FILE.read_text(encoding="utf-8")))
            (data / "plan_overrides.json").write_text(L.dumps(hand), encoding="utf-8")
            (data / "plan_generated.json").write_text(L.dumps(gen), encoding="utf-8")
            before = (data / "plan_overrides.json").read_bytes()
            changed = L.write_generated({"main_upper": {"main_route": [["a", "b", "direct"]]}}, data)
            self.assertEqual([p.name for p in changed], ["plan_generated.json"])
            self.assertEqual((data / "plan_overrides.json").read_bytes(), before)
            now = L.read("plan_generated", "main_upper", data)
            self.assertEqual(now["main_route"], [["a", "b", "direct"]])
            self.assertEqual(now["control_points"], gen["main_upper"]["control_points"])
            self.assertEqual(L.read("plan_generated", "lower", data), gen["lower"])
            with self.assertRaisesRegex(L.LayerFileError, "written key by key"):
                L.texts({("plan_generated", "lower"): {}}, data)

    def test_a_folder_without_a_generated_file_has_nothing_generated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            whole = {"_sections": True, "lower": {"a": 1}}
            (Path(tmp) / "plan_overrides.json").write_text(L.dumps(whole), encoding="utf-8")
            self.assertEqual(L.merged(Path(tmp)), whole)
            self.assertEqual(L.view(Path(tmp)), Path(tmp).resolve())

    def test_the_plugin_folder_holds_the_merged_file_and_is_left_alone_when_nothing_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as cache:
            data = Path(tmp) / "schematic"
            data.mkdir()
            T.repo_inputs(data)  # the name store's plan graphs and owner rows: the repo's, by opt-in
            # today's own files: the track names are the name store's (hartlib.layout.track_names)
            for kind in ("plan_overrides", "plan_generated"):
                (data / f"{kind}.json").write_text(L.dumps(L.read_file(kind)), encoding="utf-8")
            (data / "preferences.json").write_text("{}", encoding="utf-8")
            with unittest.mock.patch.dict("os.environ", {"HART_CACHE_DIR": cache}):
                folder = L.view(data)
                self.assertEqual(
                    json.loads((folder / "plan_overrides.json").read_text(encoding="utf-8")),
                    L.plugin_view("plan_overrides", L.merged(data)),
                )
                self.assertTrue((folder / "preferences.json").is_symlink())
                self.assertFalse((folder / "plan_generated.json").exists())
                stamp = (folder / "plan_overrides.json").stat().st_mtime_ns
                self.assertEqual(L.view(data), folder)
                self.assertEqual((folder / "plan_overrides.json").stat().st_mtime_ns, stamp)


class PreferencesGenerated(unittest.TestCase):
    """preferences_generated.json: merged under preferences.json by the plan_generated rule (hand values win)."""

    def setUp(self) -> None:
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.data)
        self.hand = {
            "_sections": True,
            "_note": "hand",
            "lower": {"title": "S", "capacity": 1},
            "main_upper": {"detail_sheets": {"Main level": ["1"]}},
        }
        self.gen = {"_sections": True, "_note": "gen", "lower": {"detail_sheets": {"Barn": ["7", "9"]}}}
        (self.data / "preferences.json").write_text(L.dumps(self.hand), encoding="utf-8")
        (self.data / "preferences_generated.json").write_text(L.dumps(self.gen), encoding="utf-8")
        (self.data / "plan_overrides.json").write_text(
            L.dumps({"_sections": True, "lower": {"a": 1}}), encoding="utf-8"
        )

    def test_the_view_is_the_hand_keys_then_the_generated_ones(self) -> None:
        merged = L.merged(self.data, "preferences")
        self.assertEqual(list(merged["lower"]), ["title", "capacity", "detail_sheets"])
        self.assertEqual(merged["lower"]["detail_sheets"], {"Barn": ["7", "9"]})
        self.assertEqual(merged["main_upper"], self.hand["main_upper"])
        self.assertEqual(merged["_note"], "hand")
        self.assertEqual(L.merged(self.data), L.read_file("plan_overrides", self.data))  # no plan_generated here

    def test_a_hand_value_wins_as_in_plan_generated(self) -> None:
        self.hand["lower"]["detail_sheets"] = {"Hand": ["1"]}
        (self.data / "preferences.json").write_text(L.dumps(self.hand), encoding="utf-8")
        self.assertEqual(L.merged(self.data, "preferences")["lower"]["detail_sheets"], {"Hand": ["1"]})

    def test_a_generated_write_goes_to_its_own_file_and_never_the_hand_file(self) -> None:
        before = (self.data / "preferences.json").read_bytes()
        changed = L.write_generated({"lower": {"detail_sheets": {"Barn": ["7"]}}}, self.data, L.PREFS_GENERATED)
        self.assertEqual([p.name for p in changed], ["preferences_generated.json"])
        self.assertEqual((self.data / "preferences.json").read_bytes(), before)
        self.assertEqual(L.read(L.PREFS_GENERATED, "lower", self.data), {"detail_sheets": {"Barn": ["7"]}})
        self.assertEqual(
            L.write_generated({"lower": {"detail_sheets": {"Barn": ["7"]}}}, self.data, L.PREFS_GENERATED), []
        )

    def test_errors_name_the_file(self) -> None:
        with self.assertRaisesRegex(L.LayerFileError, "written key by key"):
            L.texts({(L.PREFS_GENERATED, "lower"): {}}, self.data)
        with self.assertRaisesRegex(L.LayerFileError, "'preferences' is no generated layer"):
            L.generated_texts({"lower": {}}, self.data, "preferences")
        with self.assertRaisesRegex(L.LayerFileError, "'signals' has no generated layer"):
            L.merged(self.data, "signals")
        with self.assertRaisesRegex(L.LayerFileError, r"preferences_generated.json: no section 'main_upper'"):
            L.generated_texts({"main_upper": {"x": 1}}, self.data, L.PREFS_GENERATED)
        self.gen["lower"][L.NAME_MAIN] = [0]
        (self.data / "preferences_generated.json").write_text(L.dumps(self.gen), encoding="utf-8")
        with self.assertRaisesRegex(
            L.LayerFileError,
            r"preferences_generated.json\[lower\]: name_main belongs in "
            "plan_generated.json",
        ):
            L.merged(self.data, "preferences")
        (self.data / "preferences_generated.json").write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(L.LayerFileError, "preferences_generated.json: not a layer file"):
            L.merged(self.data, "preferences")

    def test_the_plugin_folder_holds_the_merged_preferences(self) -> None:
        with tempfile.TemporaryDirectory() as cache, unittest.mock.patch.dict("os.environ", {"HART_CACHE_DIR": cache}):
            folder = L.view(self.data)
            self.assertNotEqual(folder, self.data.resolve())
            self.assertFalse((folder / "preferences.json").is_symlink())
            self.assertEqual(
                json.loads((folder / "preferences.json").read_text(encoding="utf-8")),
                L.merged(self.data, "preferences"),
            )
            self.assertTrue((folder / "plan_overrides.json").is_symlink())  # nothing generated for the plan here
            self.assertFalse((folder / "preferences_generated.json").exists())
            stamp = (folder / "preferences.json").stat().st_mtime_ns
            self.assertEqual(L.view(self.data), folder)
            self.assertEqual((folder / "preferences.json").stat().st_mtime_ns, stamp)
            (self.data / "preferences_generated.json").unlink()  # nothing generated: the folder itself
            self.assertEqual(L.view(self.data), self.data.resolve())

    def test_the_plugin_folder_never_holds_harts_own_keys_even_with_nothing_generated(self) -> None:
        whole = {"_sections": True, "lower": {"a": 1, "direction_breaks": ["1C-5A"]}}
        with (
            tempfile.TemporaryDirectory() as data,
            tempfile.TemporaryDirectory() as cache,
            unittest.mock.patch.dict("os.environ", {"HART_CACHE_DIR": cache}),
        ):
            (Path(data) / "plan_overrides.json").write_text(json.dumps(whole), encoding="utf-8")
            folder = L.view(Path(data))
            self.assertNotEqual(folder, Path(data).resolve())
            got = json.loads((folder / "plan_overrides.json").read_text(encoding="utf-8"))
            self.assertEqual(got, {"_sections": True, "lower": {"a": 1}})

    def test_the_desk_runs_are_in_the_desks_folder_only(self) -> None:
        path = self.data / "preferences.json"
        whole = json.loads(path.read_text(encoding="utf-8"))
        whole["lower"].update(
            min_cells=[["1", "3", 4], ["1", "5", 9], ["1", "bumper", 6, {"leg": "B"}]],
            desk_min_cells=[["5", "7", 2], ["1", "5", 7]],
            column_offset={"1": 2, "3": 1},
            desk_column_offset={"1": None, "5": -1},
            desk_row_offset={"7": 1},
            desk_band_shift={"Staging": 3},
            station_side={"Brick": "top", "Plane": "top"},
            desk_station_side={"Brick": "bottom"},
            desk_helix_run=1,
            desk_link_run=2,
        )
        path.write_text(json.dumps(whole), encoding="utf-8")
        with tempfile.TemporaryDirectory() as cache, unittest.mock.patch.dict("os.environ", {"HART_CACHE_DIR": cache}):
            folders = L.view(self.data), L.view(self.data, desk=True)
            self.assertNotEqual(*folders)
            sheet, desk = (json.loads((f / "preferences.json").read_text())["lower"] for f in folders)
        self.assertEqual([h[:3] for h in sheet["min_cells"]], [["1", "3", 4], ["1", "5", 9], ["1", "bumper", 6]])
        # a desk entry stands in place of the sheet's for the same run, and no other
        self.assertEqual(
            [h[:3] for h in desk["min_cells"]], [["1", "3", 4], ["1", "bumper", 6], ["5", "7", 2], ["1", "5", 7]]
        )
        self.assertEqual(sheet["station_side"], {"Brick": "top", "Plane": "top"})
        self.assertEqual(desk["station_side"], {"Brick": "bottom", "Plane": "top"})
        self.assertEqual(sheet["column_offset"], {"1": 2, "3": 1})
        self.assertEqual(desk["column_offset"], {"3": 1, "5": -1})
        self.assertEqual((sheet.get("row_offset"), desk["row_offset"]), (None, {"7": 1}))
        self.assertFalse(set(L.DESK_KEYS) & (sheet.keys() | desk.keys()))

    def test_an_older_view_with_a_linked_preferences_file_gets_the_merged_one(self) -> None:
        with tempfile.TemporaryDirectory() as cache, unittest.mock.patch.dict("os.environ", {"HART_CACHE_DIR": cache}):
            folder = L.view(self.data)
            (folder / "preferences.json").unlink()
            (folder / "preferences.json").symlink_to(self.data / "preferences.json")
            self.assertEqual(L.view(self.data), folder)
            self.assertFalse((folder / "preferences.json").is_symlink())
            self.assertIn("detail_sheets", json.loads((folder / "preferences.json").read_text())["lower"])

    def test_the_view_cache_keeps_the_newest_views_and_any_used_in_the_grace_time(self) -> None:
        with tempfile.TemporaryDirectory() as cache, unittest.mock.patch.dict("os.environ", {"HART_CACHE_DIR": cache}):
            base = Path(cache) / "plan-merged"
            now = time.time()
            old = [base / f"{n:012x}" for n in range(25)]
            for n, folder in enumerate(old):
                folder.mkdir(parents=True)
                (folder / "plan_overrides.json").write_text("{}", encoding="utf-8")
                os.utime(folder, (now - 3600 - n, now - 3600 - n))
            recent = [base / "aaaaaaaaaaa0", base / "aaaaaaaaaaa1"]
            for folder in recent:
                folder.mkdir()
            (base / "not-a-view").mkdir()
            current = L.view(self.data)
            self.assertEqual(current.parent, base)
            kept = sorted(p.name for p in base.iterdir())
            expected = old[: L.VIEWS_KEPT - 1 - len(recent)] + recent + [current, base / "not-a-view"]
            self.assertEqual(kept, sorted(p.name for p in expected))
            os.utime(current, (now - 3600 * 24, now - 3600 * 24))
            self.assertEqual(L.view(self.data), current)
            self.assertGreater(current.stat().st_mtime, now - 60)

    def test_the_repo_files_split_detail_sheets_out_of_the_hand_file(self) -> None:
        self.assertNotIn("detail_sheets", L.read("preferences", "lower"))
        self.assertIn("detail_sheets", L.read(L.PREFS_GENERATED, "lower"))
        self.assertIn("detail_sheets", L.merged(kind="preferences")["lower"])


if __name__ == "__main__":
    unittest.main()
