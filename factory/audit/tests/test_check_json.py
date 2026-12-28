"""factory/repo/check_json.py: the repo's hand-kept JSON files pass their schemas, and a missing required key or a
wrong type fails with the file and the key path named; the panel_items schema keeps panel_items.py's field lists."""

from __future__ import annotations

import copy
import importlib.util
import json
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
SPEC = importlib.util.spec_from_file_location("check_json", ROOT / "factory/repo/check_json.py")
J = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(J)

PLAN, PREFS, ITEMS = J.PLAN_OVERRIDES_FILE, J.PREFERENCES_FILE, J.PANEL_ITEMS_FILE
PUBLISHED = "www/scripts/published-files.json"
GALLERY, INVITES = "www/data/gallery.json", "www/data/invites.json"
SHARE, PROVENANCE = "www/scripts/share-cards.json", "www/scripts/provenance.json"
PARTIES = "ops/hart-ops/operator_logos/party_logo_map.json"


def load(rel: str):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


class RepoFiles(unittest.TestCase):
    def test_main_checks_them_all(self):
        self.assertEqual(J.main([]), 0)


class ShapeSteps(unittest.TestCase):
    """Each schema node type's step of problems(), on plain values."""

    def test_numbers_and_constants(self) -> None:
        self.assertEqual(J.problems(5, J.whole(1, 3)), ["top level: 5 is not from 1 to 3"])
        self.assertEqual(J.problems(0, J.whole(lo=1)), ["top level: 0 is below 1"])
        self.assertEqual(J.problems(True, J.whole()), ["top level: must be a whole number, not true or false"])
        self.assertEqual(J.problems(0, J.number(above=0)), ["top level: 0 is not above 0"])
        self.assertEqual(J.problems(1, J.const(True)), ["top level: must be true, not 1"])
        self.assertEqual(J.problems(True, J.const(True)), [])

    def test_text_array_and_object(self) -> None:
        self.assertEqual(
            J.problems(" ", J.text(nonempty=True, values=["a"])),
            ["top level: is empty", "top level: ' ' is not one of a"],
        )
        self.assertEqual(
            J.problems([{"id": 1}, {"id": 1}], J.arr(J.obj({"id": J.whole()}), unique="id")),
            ["[1].id: 1 is given twice"],
        )
        self.assertEqual(J.problems([], J.arr(min=1, max=1)), ["top level: has 0 items, needs 1"])
        self.assertEqual(
            J.problems({"b": 1}, J.obj({"a": J.whole()}, required=["a"], closed=True)),
            ["a: is required", "b: is not a key here (keys: a)"],
        )

    def test_cross_field_rule_runs_only_after_the_shape_passes(self) -> None:
        rule = J.with_rule(J.obj({"a": J.whole()}), lambda v: "a must be 2" if v.get("a") != 2 else None)
        self.assertEqual(J.problems({"a": 1}, rule), ["top level: a must be 2"])
        self.assertEqual(J.problems({"a": "x"}, rule), ["a: must be a whole number, not text"])

    def test_with_rule_copies_the_node_of_any_type(self) -> None:
        even = J.with_rule(J.whole(0), lambda v: "is odd" if v % 2 else None)
        self.assertEqual(J.problems(3, even), ["top level: is odd"])
        self.assertEqual(J.problems(-1, even), ["top level: -1 is below 0"])
        self.assertEqual(J.problems(3, J.whole(0)), [])
        self.assertNotIn("check", J.ANY)
        self.assertEqual(J.problems(1, J.with_rule(J.ANY, lambda v: "no")), ["top level: no"])
        self.assertNotIn("check", J.ANY)

    def test_unknown_node_type_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "schema node type 'blob'"):
            J.problems(1, {"type": "blob"})

    def test_every_repo_schema_node_has_the_keys_of_its_typed_node(self) -> None:
        typed = {
            "object": J.ObjectNode,
            "array": J.ArrayNode,
            "str": J.StrNode,
            "int": J.IntNode,
            "number": J.NumberNode,
            "bool": J.BoolNode,
            "any": J.AnyNode,
            "const": J.ConstNode,
        }

        def walk(node, at: str):
            yield node, at
            if node["type"] == "object":
                for k, sub in node["keys"].items():
                    yield from walk(sub, f"{at}.{k}")
                for name in ("other", "key"):
                    if node[name] is not None:
                        yield from walk(node[name], f"{at}<{name}>")
            elif node["type"] == "array":
                yield from walk(node["items"], f"{at}[]")
                for i, sub in enumerate(node["prefix"]):
                    yield from walk(sub, f"{at}[{i}]")

        seen = 0
        for rel, schema in J.SCHEMAS.items():
            for node, at in walk(schema, rel):
                td = typed[node["type"]]
                with self.subTest(at):
                    self.assertLessEqual(td.__required_keys__, set(node))
                    self.assertLessEqual(set(node), td.__required_keys__ | td.__optional_keys__)
                seen += 1
        self.assertGreater(seen, 50)


class Broken(unittest.TestCase):
    """A copy of a repo file with one edit, written under a temporary root, checked with the file's schema."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def broken(self, rel: str, edit) -> list[str]:
        data = copy.deepcopy(load(rel))
        edit(data)
        out = self.root / Path(rel).name
        out.write_text(json.dumps(data), encoding="utf-8")
        return J.check_file(rel, path=out)  # a published source is looked up in the repo

    def assertNamed(self, found: list[str], rel: str, path: str, words: str) -> None:
        hits = [p for p in found if p.startswith(f"{rel}: {path}: ") and words in p]
        self.assertTrue(hits, f"no problem '{rel}: {path}: ...{words}...' in {found}")

    def test_each_edit_is_a_named_problem(self) -> None:
        def unknown_and_twice(d):
            d["items"][0]["colour"] = "red"
            d["items"].append(copy.deepcopy(d["items"][1]))

        def no_places(d):
            next(e for e in d["staging"]["edits"] if e["op"] == "relabel").pop("places")

        whole, index = "must be a whole number, not text", 'rules["index.html"]'
        last, page = len(load(ITEMS)["items"]), "roster/index.html"
        card, row = f"cards[{json.dumps(page)}]", len(load(SHARE)["cards"][page]["rows"])
        size, bands = [1920, "1080"], "main_upper.levels.bands[0].level"
        logo = {"Nobody Co": "operator_logos/parties/no.png"}
        cases = (
            (PLAN, lambda d: d["staging"].pop("scale_ratio"), "staging.scale_ratio", "is required"),
            (PLAN, lambda d: d["main_upper"]["levels"]["bands"][0].update(level="2"), bands, whole),
            (PLAN, lambda d: d.pop("_sections"), "_sections", "is required"),
            (PLAN, no_places, "staging.edits[0]", "needs places"),
            (PREFS, lambda d: d["main_upper"].pop("revision"), "main_upper.revision", "is required"),
            (
                PREFS,
                lambda d: d["main_upper"]["host_screen"].update(size=size),
                "main_upper.host_screen.size[1]",
                whole,
            ),
            (PREFS, lambda d: d["main_upper"].update(revision=True), "main_upper.revision", "not true or false"),
            (PREFS, lambda d: d["staging"].update(detail_sheets={}), "staging.detail_sheets", "is generated"),
            (PREFS, lambda d: d["staging"].update(le_window=[1, 1]), "staging", "le_window is set from host_screen"),
            (ITEMS, lambda d: d["items"][0].pop("anchor"), "items[0].anchor", "is required"),
            (
                ITEMS,
                lambda d: d["items"][0]["anchor"].update(dx="9"),
                "items[0].anchor.dx",
                "must be a number, not text",
            ),
            (ITEMS, unknown_and_twice, "items[0].colour", "is not a key here"),
            (ITEMS, unknown_and_twice, f"items[{last}].id", "is given twice"),
            (
                ITEMS,
                lambda d: d["attributes"].update(panelwidth="9"),
                "attributes",
                "panelwidth are the build's to set",
            ),
            (
                PUBLISHED,
                lambda d: d.update({"assets/x.png": "docs/no/such/file.png"}),
                '"assets/x.png"',
                "is not a file in the repo",
            ),
            (
                PUBLISHED,
                lambda d: d.update({"assets/x.png": ["docs/ops"]}),
                '"assets/x.png"',
                "must be text, not an array",
            ),
            (
                PUBLISHED,
                lambda d: d.update({"../x.png": next(iter(d.values()))}),
                '"../x.png" (the key)',
                "not a path inside the site",
            ),
            (
                GALLERY,
                lambda d: d["albums"][0].update(count=d["albums"][0]["count"] + 1),
                "top level",
                "album count is not its items",
            ),
            (GALLERY, lambda d: d["items"][0].update(album="nowhere"), "top level", "which albums does not list"),
            (GALLERY, lambda d: d["items"][0].update(colour="red"), "items[0].colour", "is not a key here"),
            (GALLERY, lambda d: d["items"].append(dict(d["items"][1], id="new-one")), "items", "src given twice"),
            (GALLERY, lambda d: d["items"][0].update(id="Has Space"), "items[0].id", "does not match"),
            (INVITES, lambda d: d["sessions"][0].pop("when"), "sessions[0].when", "is required"),
            (INVITES, lambda d: d["sessions"][1].update(id=d["sessions"][0]["id"]), "sessions[1].id", "is given twice"),
            (
                SHARE,
                lambda d: d["cards"][page].update(image="assets/share/none.jpg"),
                f"{card}.image",
                "is not a file under www/",
            ),
            (
                SHARE,
                lambda d: d["cards"][page]["rows"].append({"kind": "block"}),
                f"{card}.rows[{row}].name",
                "is required",
            ),
            (PROVENANCE, lambda d: d["rules"]["index.html"].pop("parts"), index, "a mixed rule names its parts"),
            (
                PROVENANCE,
                lambda d: d["rules"]["index.html"].update({"class": "myth"}),
                f"{index}.class",
                "is not one of",
            ),
            (PROVENANCE, lambda d: d["classes"].pop("hobby"), "classes.hobby", "is required"),
            (
                PARTIES,
                lambda d: d["by_party"].update(logo),
                'by_party["Nobody Co"]',
                "is not a file under ops/hart-ops/",
            ),
        )
        for rel, edit, path, words in cases:
            with self.subTest(rel=rel, path=path, words=words):
                self.assertNamed(self.broken(rel, edit), rel, path, words)


class Checker(unittest.TestCase):
    def test_missing_file_and_bad_json_name_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIn("x.json: cannot read it", J.check_file("x.json", root, J.PANEL_ITEMS)[0])
            (root / "x.json").write_text("{", encoding="utf-8")
            self.assertIn("x.json: not JSON", J.check_file("x.json", root, J.PANEL_ITEMS)[0])

    def test_notes_are_free_unless_closed(self):
        open_obj, shut = J.obj({"a": J.whole()}), J.obj({"a": J.whole()}, closed=True)
        self.assertEqual(J.problems({"a": 1, "_note": 3}, open_obj), [])
        self.assertEqual(J.problems({"a": 1, "_note": 3}, shut), ["_note: is not a key here (keys: a)"])

    def test_unknown_file_is_refused(self):
        self.assertEqual(J.main(["www/data/crew.json"]), 2)


class PanelItemsAgree(unittest.TestCase):
    """The schema's field lists are panel_items.py's, so the two cannot drift apart."""

    def test_field_lists(self):
        with mock.patch.object(sys, "path", list(sys.path)):
            hartlib.root.use("jmri/build/schematic")
            import panel_items as pi
        self.assertEqual(set(J.ITEM["keys"]), pi.ITEM_FIELDS)
        self.assertEqual(set(J.MEMBER["keys"]), pi.MEMBER_FIELDS)
        self.assertEqual(set(J.ANCHOR["keys"]), pi.ANCHOR_FIELDS)
        self.assertEqual(set(J.PANEL_ITEMS["keys"]), pi.FILE_FIELDS)
        self.assertEqual(set(J.SET_BY_BUILD), pi.SET_BY_BUILD)
        self.assertEqual(J.POINTS, tuple(pi.POINTS))


if __name__ == "__main__":
    unittest.main()
