"""The golden check's fingerprint kind and Office source files (D1222-9106), lane golden-fix of wiki/projects/timings.md."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.layout.devices  # noqa: E402
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/pipeline")
import golden_counts as GC  # noqa: E402
import golden_fingerprint as GF  # noqa: E402
import snapshot_outputs as S  # noqa: E402

FP = "outputs/docs/ops/schematic-system-draft.fingerprint.json"
SVG = "outputs/docs/ops/schematic-system-draft.svg"
DATA = "jmri/layouts/hart/data/schematic"
PRIMER = "outputs/docs/ops/Neville_Island_New_Operator_Primer.docx"
TABLES = "jmri/layouts/hart/output/tables.xml"
PRIMER_JSON = "ops/hart-ops/publications/data/operator_primer.json"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fingerprint(**inputs: str) -> dict[str, Any]:
    base = {"plugin": "p1", "script": "s1", "inputs/main.json": "m1", "preferences.json": "f1"}
    return {"_note": "n", "version": 1, "inputs": base | inputs, "sheets": {"schematic-system-draft.svg": sha(b"svg")}}


def docx(member: bytes, stamp: tuple[int, ...]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("word/document.xml", date_time=stamp), member)
    return out.getvalue()


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        self.runs = 0

    def diffed(
        self, a: dict[str, bytes], b: dict[str, bytes], changed: tuple[str, ...] | None
    ) -> tuple[list[str], list[str]]:
        # why: the HART contract and the PR's diff, as snapshot_golden.golden passes them; None: no diff (the CLI)
        self.runs += 1
        sides = self.tmp / str(self.runs) / "a", self.tmp / str(self.runs) / "b"
        for side, files in zip(sides, (a, b), strict=True):
            side.mkdir(parents=True)
            for rel, data in files.items():
                (side / rel).parent.mkdir(parents=True, exist_ok=True)
                (side / rel).write_bytes(data)
        notes: list[str] = []
        explain = None if changed is None else GC.Explain(None, GC.Counts(()), changed)
        return S.compare(*sides, notes, self.contract, explain), notes


class FingerprintTest(Case):
    def pair(self, old: dict[str, Any], new: dict[str, Any], changed: tuple[str, ...] | None, svg: bytes = b"svg"):
        enc = [json.dumps(x, indent=2, sort_keys=True).encode() for x in (old, new)]
        return self.diffed({FP: enc[0], SVG: b"svg"}, {FP: enc[1], SVG: svg}, changed)

    def test_the_hart_contract_follows_the_fingerprint(self) -> None:
        kind = self.contract.kind_of(FP)
        self.assertEqual("fingerprint", kind.name)
        self.assertEqual(("external/model-railroad-skills",), GF.followed_by(kind.follow, "plugin"))
        self.assertEqual((f"{DATA}/inputs/main.json",), GF.followed_by(kind.follow, "inputs/main.json"))
        self.assertIn(f"{DATA}/**", GF.followed_by(kind.follow, "preferences.json"))
        self.assertEqual((), GF.followed_by(kind.follow, "odd/name.json"))

    def test_a_view_entry_follows_the_devices_csvs_and_the_naming_code(self) -> None:
        new = fingerprint(**{"preferences.json": "f2"})
        for path in (
            hartlib.layout.devices.field_path().relative_to(ROOT).as_posix(),
            "tools/hartlib/src/hartlib/layout/track_names.py",
        ):
            lines, _ = self.pair(fingerprint(), new, (path,))
            self.assertEqual([], lines, path)

    def test_version_and_note_follow_the_script(self) -> None:
        new = fingerprint() | {"version": 2, "_note": "reworded"}
        lines, notes = self.pair(fingerprint(), new, ("jmri/build/schematic/publish_draft.py",))
        self.assertEqual([], lines)
        self.assertTrue(any("_note, version (jmri/build/schematic/publish_draft.py)" in n for n in notes), notes)

    def test_an_added_or_removed_fingerprint_follows_its_source_globs(self) -> None:
        enc = json.dumps(fingerprint()).encode()
        lines, notes = self.diffed({}, {FP: enc}, ("jmri/build/schematic/publish_draft.py",))
        self.assertEqual([], lines)
        self.assertTrue(any(f"added {FP}" in n for n in notes), notes)
        lines, _ = self.diffed({FP: enc}, {}, (f"{DATA}/preferences.json",))
        self.assertEqual([f"removed {FP}"], lines)

    def test_an_input_entry_may_differ_when_the_diff_touches_its_file(self) -> None:
        lines, notes = self.pair(
            fingerprint(), fingerprint(**{"preferences.json": "f2"}), (f"{DATA}/preferences.json",)
        )
        self.assertEqual([], lines)
        self.assertTrue(any("the fingerprint follows its inputs: preferences.json" in n for n in notes), notes)

    def test_an_input_entry_without_its_file_in_the_diff_needs_the_same_sheets(self) -> None:
        refused = f"changed {FP} (fingerprint): inputs entry plugin differs and the PR changes no file it follows"
        new = fingerprint(plugin="p2", script="s2")
        lines, notes = self.pair(fingerprint(), new, ("wiki/home.md",))
        self.assertEqual([], lines)
        self.assertTrue(any("plugin (no sheet changed), script (no sheet changed)" in n for n in notes), notes)
        lines, _ = self.pair(fingerprint(), new, ("wiki/home.md",), svg=b"svg2")
        self.assertIn(refused, lines)
        new["sheets"]["schematic-system-draft.svg"] = sha(b"svg2")
        lines, _ = self.pair(fingerprint(), new, ("wiki/home.md",), svg=b"svg2")
        self.assertIn(refused, lines)
        lines, _ = self.pair(fingerprint(), fingerprint(**{"preferences.json": "f2"}), None)
        self.assertEqual(1, len(lines))

    def test_added_and_removed_input_entries_follow_their_files(self) -> None:
        new = fingerprint()
        new["inputs"].pop("preferences.json")
        new["inputs"]["main_upper.signals.json"] = "x"
        lines, _ = self.pair(fingerprint(), new, (f"{DATA}/main_upper.signals.json",))
        self.assertEqual([], lines)
        new["inputs"]["odd/name.json"] = "y"
        lines, _ = self.pair(fingerprint(), new, (f"{DATA}/main_upper.signals.json",))
        self.assertIn("inputs entry odd/name.json differs", lines[0])

    def test_a_sheet_entry_may_differ_only_to_the_heads_sheet(self) -> None:
        new = fingerprint()
        new["sheets"]["schematic-system-draft.svg"] = sha(b"svg2")
        lines, notes = self.pair(fingerprint(), new, (TABLES,), svg=b"svg2")  # why: the SVG follows the tables file
        self.assertEqual([], lines)
        self.assertTrue(any("schematic-system-draft.svg (the head's sheet)" in n for n in notes), notes)
        lines, _ = self.pair(fingerprint(), new, (TABLES,), svg=b"other")
        self.assertEqual(
            [f"changed {FP} (fingerprint): sheets entry schematic-system-draft.svg differs from the head's"], lines
        )

    def test_a_sheet_entry_outside_the_folder_fails(self) -> None:
        new = fingerprint()
        new["sheets"]["../../x.svg"] = sha(b"svg")
        lines, _ = self.pair(fingerprint(), new, ())
        self.assertIn("leaves the fingerprint's folder", lines[0])

    def test_other_keys_and_unreadable_files_fail(self) -> None:
        new = fingerprint() | {"version": 2}
        lines, _ = self.pair(fingerprint(), new, (f"{DATA}/preferences.json",))
        self.assertEqual(
            [f"changed {FP} (fingerprint): version differ and the PR changes no file the script entry follows"], lines
        )
        lines, _ = self.diffed({FP: b"{}"}, {FP: b"not json"}, (f"{DATA}/preferences.json",))
        self.assertTrue(lines and "cannot read the fingerprint" in lines[0], lines)
        lines, _ = self.diffed({FP: b"{}"}, {FP: b'{"inputs": []}'}, (f"{DATA}/preferences.json",))
        self.assertTrue(lines and "cannot read the fingerprint" in lines[0], lines)

    def test_follow_globs_belong_to_a_fingerprint_kind_only(self) -> None:
        bad = self.tmp / "golden.toml"
        for text in (
            '[[kind]]\nname = "fingerprint"\npaths = ["x.json"]\n',
            '[[kind]]\nname = "bytes"\npaths = ["x"]\n[kind.follow]\n"*" = ["a"]\n',
            '[[kind]]\nname = "fingerprint"\npaths = ["x.json"]\n[kind.follow]\n"*" = []\n',
        ):
            bad.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(S.SnapshotError, "follow"):
                S.read_contract(bad)


class OfficeSourceTest(Case):
    def test_the_primer_compares_by_zip_members(self) -> None:
        self.assertEqual("source", self.contract.kind_of(PRIMER).name)
        old, new = docx(b"<w/>", (2000, 1, 1, 0, 0, 0)), docx(b"<w/>", (2026, 12, 22, 9, 0, 0))
        self.assertNotEqual(old, new)
        lines, notes = self.diffed({PRIMER: old}, {PRIMER: new}, ())
        self.assertEqual([], lines)
        self.assertIn(f"same content (zip timestamps differ) {PRIMER} (source)", notes)

    def test_a_primer_member_change_needs_its_source_in_the_diff(self) -> None:
        stamp = time.localtime()[:6]
        old, new = docx(b"<w/>", stamp), docx(b"<w>2</w>", stamp)
        lines, _ = self.diffed({PRIMER: old}, {PRIMER: new}, ("wiki/home.md",))
        self.assertEqual([f"changed {PRIMER} (source)"], lines)
        lines, _ = self.diffed({PRIMER: old}, {PRIMER: new}, (PRIMER_JSON,))
        self.assertEqual([], lines)


if __name__ == "__main__":
    unittest.main()
