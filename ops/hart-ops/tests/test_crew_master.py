"""The crew master ops/hart-ops/data/crew.json: its schema check (ADR-039, L5)."""

import copy
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

PUB = REPO_ROOT / "ops/hart-ops/publications"
use("ops/hart-ops/publications")

import build_crew_json  # noqa: E402
import crew_master as cm  # noqa: E402
from crew_schema import problems  # noqa: E402

MASTER = cm.load()
INDUSTRIES = cm.read_industries()


class Schema(unittest.TestCase):
    def broken(self, edit) -> list[str]:
        m = copy.deepcopy(MASTER)
        edit(m)
        return problems(m, INDUSTRIES)

    def test_duplicate_color_id(self):
        out = self.broken(lambda m: m["colors"].append(dict(m["colors"][0])))
        self.assertIn("colors: id 'blue' is given twice", out)

    def test_job_names_a_missing_color_and_map(self):
        def edit(m):
            cm.job(m, "d749")["colors"].append("teal")
            cm.job(m, "d749")["maps"].append("nowhere")

        out = self.broken(edit)
        self.assertIn("job 'd749': color 'teal' is no color", out)
        self.assertIn("job 'd749': map 'nowhere' is no map", out)

    def test_spot_sheet_industry_must_be_in_industries_csv(self):
        out = self.broken(lambda m: m["spotsheet"]["industries"][0].update(industry_id="acme"))
        self.assertIn("spot sheet industry 'acme': not in ops/hart-ops/data/industries.csv", out)

    def test_spot_sheet_industry_needs_served(self):
        out = self.broken(lambda m: m["spotsheet"]["industries"][0].pop("served"))
        self.assertIn(
            "spot sheet industry 'aristech': no served (the site adds the history, traffic and spots after it)", out
        )
        out = self.broken(lambda m: m["spotsheet"]["industries"][0].update(served=" "))
        self.assertIn(
            "spot sheet industry 'aristech': no served (the site adds the history, traffic and spots after it)", out
        )

    def test_every_industry_has_a_spot_sheet_entry(self):
        out = self.broken(lambda m: m["spotsheet"]["industries"].pop(0))
        self.assertIn("spot sheet: industries.csv industry 'aristech' (sheet_order 0) has no entry", out)

    def test_spot_sheet_name_comes_from_industries_csv(self):
        out = self.broken(lambda m: m["spotsheet"]["industries"][0].update(name="Aristech"))
        self.assertIn("spot sheet industry 'aristech': name must come from industries.csv, not the crew master", out)

    def test_site_note_must_be_a_sentence(self):
        self.assertEqual(
            self.broken(lambda m: m["jobs"][0].update(site_note=" ")),
            ["job 'd749': site_note must be a non-empty sentence"],
        )

    def test_docx_object_holds_only_known_fields(self):
        out = self.broken(lambda m: cm.job(m, "d749").setdefault("docx", {}).update(intorduction="x"))
        self.assertTrue(any("job 'd749': docx holds intorduction" in p for p in out), out)

    def test_schematic_revision_stays_out(self):
        out = self.broken(lambda m: m["schematic"].update(revision="1"))
        self.assertTrue(any(p.startswith("schematic: revision and effective") for p in out), out)

    def test_every_map_needs_its_tracks(self):
        out = self.broken(lambda m: m["maps"][0].pop("tracks"))
        self.assertIn(f"map {MASTER['maps'][0]['id']!r}: no tracks (the map page lists them)", out)
        out = self.broken(lambda m: m["maps"][1]["tracks"][0].update(purpose="", map="nowhere"))
        mid, track = MASTER["maps"][1]["id"], MASTER["maps"][1]["tracks"][0]["track"]
        self.assertIn(f"map {mid!r}: track row 1 has no purpose", out)
        self.assertIn(f"map {mid!r}: track {track!r} links map 'nowhere', which is no map", out)

    def test_spot_sheet_needs_its_desk_notes(self):
        out = self.broken(lambda m: m["spotsheet"].pop("desk"))
        self.assertEqual(out, ["spot sheet: no desk notes (the spot sheet page ends with them)"])
        did = MASTER["spotsheet"]["desk"][0]["id"]
        out = self.broken(lambda m: m["spotsheet"]["desk"][0].update(tag="", lists=[{"label": "Jobs"}]))
        self.assertIn(f"spot sheet desk {did!r}: no tag", out)
        self.assertIn(f"spot sheet desk {did!r}: list 1 needs a label and items", out)
        out = self.broken(lambda m: m["spotsheet"]["desk"].append(dict(m["spotsheet"]["desk"][0])))
        self.assertIn(f"spot sheet: desk id {did!r} is given twice", out)

    def test_lineup_row_needs_a_route(self):
        out = self.broken(lambda m: cm.job(m, "dispatcher")["lineup"][0].update(route=""))
        self.assertIn("job 'dispatcher' row '1': a lineup row needs route and action", out)

    def test_jobs_need_what_their_docx_prints(self):
        out = self.broken(lambda m: (cm.job(m, "d749").pop("steps"), cm.job(m, "dispatcher").pop("priority")))
        self.assertIn("job 'd749': a crew job needs steps (its docx prints it)", out)
        self.assertIn("job 'dispatcher': a dispatcher job needs priority (its docx prints it)", out)

    def test_colors_and_timetable_hold_no_docx_object(self):
        out = self.broken(
            lambda m: (m["colors"][0].update(docx={"key_label": "x"}), m["timetable"].update(docx={"note": "x"}))
        )
        self.assertIn("color 'blue': a color holds no docx object (the sheet prints the site wording)", out)
        self.assertIn("timetable: holds no docx object (the sheet prints the site wording)", out)

    def test_legend_extra_rows_need_their_fields(self):
        def edit(m):
            cm.job(m, "yardmaster")["legend_extra"][0].update(hex="white")
            del cm.job(m, "yardmaster")["legend_extra"][0]["dest"]

        out = self.broken(edit)
        self.assertIn("job 'yardmaster': legend_extra row 1 has no dest", out)
        self.assertIn("job 'yardmaster': legend_extra row 1: hex 'white' is not #rgb or #rrggbb", out)

    def test_legend_extra_rows_are_objects_with_known_fields_and_new_labels(self):
        ym = lambda m: cm.job(m, "yardmaster")
        self.assertIn(
            "job 'yardmaster': legend_extra row 1 must be an object",
            self.broken(lambda m: ym(m).update(legend_extra=["NONE"])),
        )
        self.assertIn(
            "job 'yardmaster': legend_extra row 1: unknown field 'fill'",
            self.broken(lambda m: ym(m)["legend_extra"][0].update(fill="FFFFFF")),
        )
        self.assertIn(
            "job 'yardmaster': blocking list label 'NONE' is given twice",
            self.broken(lambda m: ym(m)["legend_extra"].append(dict(ym(m)["legend_extra"][0]))),
        )

    def test_yardmaster_lists_every_color(self):
        out = self.broken(lambda m: cm.job(m, "yardmaster")["colors"].remove("black"))
        self.assertTrue(any("colors must list every color" in p and "missing black" in p for p in out), out)

    def test_only_the_yardmaster_job_holds_legend_extra(self):
        out = self.broken(lambda m: cm.job(m, "d749").update(legend_extra=[]))
        self.assertIn("job 'd749': only a yardmaster job holds legend_extra", out)

    def test_build_stops_on_a_problem(self):
        bad = copy.deepcopy(MASTER)
        bad["colors"].append(dict(bad["colors"][0]))
        orig = cm.load
        cm.load = lambda path=cm.MASTER: bad
        try:
            with self.assertRaises(SystemExit):
                build_crew_json.build()
        finally:
            cm.load = orig


if __name__ == "__main__":
    unittest.main()
