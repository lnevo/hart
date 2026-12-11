"""Report cards v2, scored by script: wiki/projects/kpi-v2.md."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit")

import report_cards_v2 as v2  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402
import report_cards_v2_table as tables  # noqa: E402

RUBRIC = {
    "data": {
        "Drift": {"drift_clean_share": [[1, 10], [0.5, 5]]},
        "Keys": {"kinds_with_key_share": [[1, 10], [0.5, 5]], "retired_key_problems": [[0, 10], [5, 5]]},
    }
}


class Score(unittest.TestCase):
    def test_an_area_is_the_mean_of_its_measures_and_the_card_the_mean_of_its_areas(self) -> None:
        got = v2.score({"drift_clean_share": 0.75, "kinds_with_key_share": 1.0, "retired_key_problems": 5}, RUBRIC)
        self.assertEqual([a["score"] for a in got["data"]["areas"]], [7.5, 7.5])
        self.assertEqual(got["data"]["value"], 7.5)

    def test_a_measure_that_did_not_run_leaves_the_card_unscored(self) -> None:
        got = v2.score({"drift_clean_share": 1.0, "kinds_with_key_share": 1.0}, RUBRIC)
        self.assertIsNone(got["data"]["value"])
        self.assertEqual(got["data"]["incomplete"], ["retired_key_problems"])
        self.assertEqual(got["data"]["letter"], "incomplete")

    def test_a_table_holds_between_0_and_10(self) -> None:
        self.assertEqual(v2.table_score(-3, [[0, 0], [4, 10]]), 0.0)
        self.assertEqual(v2.table_score(9, [[0, 0], [4, 10]]), 10.0)

    def test_the_rubric_file_has_a_table_of_two_points_or_more_for_every_measure(self) -> None:
        rubric, digest = v2.load()
        self.assertEqual(len(digest), 12)
        for card in v2.CARDS:
            for area, spec in rubric[card].items():
                for measure, points in spec.items():
                    self.assertGreaterEqual(len(points), 2, f"{card} / {area} / {measure}")

    def test_the_same_measures_give_the_same_provenance(self) -> None:
        got = {"commit": "a" * 40, "measures": {"tree": {"x": 1.0}, "window": {}, "machine": {}}}
        self.assertEqual(v2.provenance(got, "r"), v2.provenance(dict(got), "r"))


class Verify(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.kept = Path(tmp.name)
        rubric_file = self.kept / "r.toml"
        rubric_file.write_text("[data.Drift]\ndrift_clean_share = [[1, 10], [0.5, 5]]\n", encoding="utf-8")
        self.got = {"commit": "c" * 40, "window": None, "measures": {"tree": {"drift_clean_share": 0.9}}}
        _, digest = v2.load(rubric_file)
        self.prov = v2.provenance(self.got, digest)
        v2.keep(self.got, rubric_file, self.prov, self.kept)

    def scores(self, value: float) -> dict:
        point = {"date": "2026-12-09", "value": value, "method": "v2", "provenance": self.prov}
        return {"categories": [{"id": "data", "scores": [{"date": "2026-12-08", "value": 9.1}, point]}]}

    def test_a_score_that_its_kept_measures_give_passes(self) -> None:
        self.assertEqual(v2.verify(self.scores(9.0), self.kept), [])

    def test_a_score_changed_by_hand_fails(self) -> None:
        self.assertIn("stored 9.2", v2.verify(self.scores(9.2), self.kept)[0])

    def test_changed_measures_fail(self) -> None:
        path = self.kept / "measures" / f"{self.prov['commit']}-{self.prov['measures']}.json"
        path.write_text(path.read_text().replace("0.9", "1.0"), encoding="utf-8")
        self.assertIn("do not match", v2.verify(self.scores(9.0), self.kept)[0])

    def scaled(self, value: float, was: float, factor: float = 0.9478) -> dict:
        got = self.scores(value)
        got["categories"][0]["scores"][-1]["scaled"] = {"factor": factor, "from": was}
        return got

    def test_a_scaled_point_is_verified_from_its_kept_measures_times_its_factor(self) -> None:
        self.assertEqual(v2.verify(self.scaled(8.53, 9.0), self.kept), [])

    def test_a_scaled_point_whose_value_is_not_from_times_factor_fails(self) -> None:
        self.assertIn("scaled from 9.0 by 0.9478 gives 8.53", v2.verify(self.scaled(8.6, 9.0), self.kept)[0])

    def test_a_scaled_point_whose_from_the_kept_measures_do_not_give_fails(self) -> None:
        self.assertIn("stored 9.1", v2.verify(self.scaled(8.625, 9.1), self.kept)[0])

    def test_a_scaled_v1_point_is_checked_for_its_arithmetic_only(self) -> None:
        good = {"date": "2026-12-07", "value": 7.582, "scaled": {"factor": 0.9478, "from": 8.0}}
        bad = {**good, "value": 8.0}
        no_factor = {"date": "2026-12-07", "value": 8.0, "scaled": {"from": 8.0}}
        cats = [{"id": "ux", "scores": [good, bad, no_factor]}]
        got = v2.verify({"categories": cats}, self.kept)
        self.assertEqual(2, len(got))
        self.assertIn("ux 2026-12-07: stored 8.0, scaled from 8.0", got[0])
        self.assertIn("needs a factor", got[1])

    def test_a_point_is_added_at_the_end_of_its_card(self) -> None:
        text = '{"categories": [\n    {\n      "id": "data",\n      "scores": [\n        {"value": 1}\n      ],\n'
        got = v2.append(text, "data", {"value": 2})
        self.assertIn('{"value": 1},\n        {"value": 2}\n      ],', got)


class UxRuns(unittest.TestCase):
    def test_the_card_reads_the_newest_run_of_its_own_ux_rubric(self) -> None:
        rubric, _ = v2.load()
        self.assertEqual("ux-2", rubric["options"]["ux_rubric"])
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            area = [{"key": "links", "score": 9.0}]
            old = {"areas": [{"key": "links", "score": 10.0}], "pages": {}, "slices": {"1": []}}
            (cache / "ux-old.json").write_text(json.dumps(old))
            new = {"rubric": "ux-2", "areas": area, "pages": {"/a/": {}}, "slices": {"1": ["/a/"]}}
            (cache / "ux2-new.json").write_text(json.dumps(new))
            self.assertEqual({"ux_links": 9.0, "ux_pages": 1}, m2.ux(cache, "ux2", "ux-2"))
            self.assertEqual({"ux_links": 10.0, "ux_pages": 0}, m2.ux(cache, "ux", "ux-1"))
            self.assertEqual({}, m2.ux(cache, "ux", "ux-2"))

    def test_a_run_of_named_pages_only_is_passed_over_for_the_newest_full_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            full = {"rubric": "ux-2", "areas": [{"key": "links", "score": 9.0}], "pages": {}, "slices": {"1": []}}
            part = {**full, "areas": [{"key": "links", "score": 10.0}], "slices": {"0": ["/a/"]}}
            (cache / "ux2-full.json").write_text(json.dumps(full))
            (cache / "ux2-part.json").write_text(json.dumps(part))
            os.utime(cache / "ux2-full.json", (1, 1))
            self.assertEqual(9.0, m2.ux(cache, "ux2", "ux-2")["ux_links"])
            (cache / "ux2-full.json").unlink()
            self.assertEqual({}, m2.ux(cache, "ux2", "ux-2"))

    def test_a_named_ux_file_is_read_even_when_a_newer_run_is_in_the_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            named = {"rubric": "ux-2", "areas": [{"key": "links", "score": 8.0}], "pages": {}, "slices": {"1": []}}
            (cache / "ux2-named.json").write_text(json.dumps(named))
            os.utime(cache / "ux2-named.json", (1, 1))
            (cache / "ux2-newer.json").write_text(json.dumps({**named, "areas": [{"key": "links", "score": 10.0}]}))
            args = argparse.Namespace(ux_file=str(cache / "ux2-named.json"))
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual({"ux_links": 8.0, "ux_pages": 0}, v2.ux_measures(args, "ux-2"))

    def test_a_ux_file_with_no_full_run_of_the_rubric_behind_it_stops_the_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            full = {"rubric": "ux-2", "areas": [{"key": "links", "score": 9.0}], "pages": {}, "slices": {"1": []}}
            bad = {
                "missing": None,
                "not json": "{",
                "no areas": json.dumps({"rubric": "ux-2", "pages": {}}),
                "area without score": json.dumps({**full, "areas": [{"key": "links"}]}),
                "named pages": json.dumps({**full, "slices": {"0": ["/a/"]}}),
                "null slices": json.dumps({**full, "slices": None}),
                "no slices": json.dumps({k: v for k, v in full.items() if k != "slices"}),
                "other rubric": json.dumps({**full, "rubric": "ux-1"}),
            }
            for why, text in bad.items():
                with self.subTest(why):
                    path = cache / f"ux2-{why.replace(' ', '-')}.json"
                    if text is not None:
                        path.write_text(text)
                    with self.assertRaises(m2.UxFileError) as stop:
                        v2.ux_measures(argparse.Namespace(ux_file=str(path)), "ux-2")
                    self.assertIn(str(path), str(stop.exception))

    def test_record_with_a_ux_file_not_on_this_machine_exits_2_and_says_so(self) -> None:
        err = io.StringIO()
        with (
            mock.patch.object(v2, "tree_measures", return_value={}),
            mock.patch.object(m2, "machine", return_value={}),
            contextlib.redirect_stderr(err),
        ):
            code = v2.main(["record", "--label", "x", "--skip-window", "--ux-file", "/nowhere/ux2-a.json"])
        self.assertEqual(2, code)
        self.assertIn(
            "report_cards_v2: --ux-file /nowhere/ux2-a.json: no ux-measure result on this machine", err.getvalue()
        )

    def test_record_with_card_adds_points_to_that_card_only(self) -> None:
        rec = {
            "commit": "c",
            "window": None,
            "measures": {},
            "provenance": {},
            "cards": {"ux": {"value": 9.5}, "ax": {"value": 9.9}, "code": {"value": 9.9}},
        }
        seen: list[list[str]] = []

        def fake(got: object, cards: dict[str, object], prov: object, label: str) -> v2.Recorded:
            seen.append(sorted(cards))
            return v2.Recorded([], [])

        with mock.patch.object(v2, "record_points", fake), contextlib.redirect_stdout(io.StringIO()):
            v2.record(rec, "x", None, ["ux"])
            v2.record(rec, "x", None)
        self.assertEqual([["ux"], ["ax", "code", "ux"]], seen)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            v2.main(["record", "--label", "x", "--card", "nope"])

    def test_ux_file_with_skip_machine_is_refused(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            v2.main(["record", "--label", "x", "--ux-file", "/nowhere/ux2-a.json", "--skip-machine"])
        self.assertEqual(2, stop.exception.code)


class Outcomes(unittest.TestCase):
    def test_a_source_agent_outcomes_did_not_read_is_left_out_with_its_reason(self) -> None:
        import contextlib
        import io

        why = "gh pr list: more than 500 PRs closed on 2026-12-09; a day's search holds 500"
        got = {"reviews": {"confirmed_share": 0.5}, "not_measured": {"land": why}}
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            shares = m2.outcome_shares(got)
        self.assertEqual(shares, {"findings_confirmed_share": 0.5})
        self.assertEqual(err.getvalue(), f"lane_first_time_share: not measured: {why}\n")

    def test_a_share_of_nothing_is_left_out_with_its_reason(self) -> None:
        import contextlib
        import io

        got = {"land": {"first_time_share": 0.9}, "reviews": {"confirmed_share": None}, "not_measured": {}}
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            shares = m2.outcome_shares(got)
        self.assertEqual(shares, {"lane_first_time_share": 0.9})
        self.assertEqual(err.getvalue(), "findings_confirmed_share: not measured: no review findings in the window\n")


class Security(unittest.TestCase):
    def test_an_action_not_pinned_to_a_commit_hash_counts(self) -> None:
        text = (
            "steps:\n  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7\n"
            "  - uses: actions/setup-python@v5\n  - uses: ./.github/actions/local\n"
        )
        self.assertEqual(m2.unpinned_actions([text]), 1)

    def test_comments_text_quotes_and_docker_digests_are_read_as_written(self) -> None:
        sha, digest = "a" * 40, "b" * 64
        text = (
            '# uses: actions/x@v1\n      run: echo "uses: foo"\n'
            f'      - uses: "actions/checkout@{sha}"\n      - uses: docker://alpine@sha256:{digest}\n'
            "      - uses: actions/y@v2\n"
        )
        self.assertEqual(m2.unpinned_actions([text]), 1)

    def test_a_check_that_crashes_is_not_measured_and_a_finding_counts(self) -> None:
        self.assertEqual(m2.check_found(0, "OK"), 0)
        self.assertEqual(m2.check_found(1, "FAIL: private name in docs/x.md"), 1)
        self.assertIsNone(m2.check_found(1, "Traceback (most recent call last):"))
        self.assertEqual(m2.unittest_found(1, "FAILED (failures=1)"), 1)
        self.assertIsNone(m2.unittest_found(1, "FAILED (errors=1)"))

    def test_alert_counts_sum_the_pages_and_a_failed_call_is_left_out(self) -> None:
        import subprocess
        from unittest import mock

        def fake(argv, **_kw):
            ok = "dependabot" in " ".join(argv)
            return subprocess.CompletedProcess(argv, 0 if ok else 1, "100\n2\n" if ok else "", "" if ok else "HTTP 403")

        with mock.patch.object(m2.subprocess, "run", fake):
            self.assertEqual(m2.alerts(Path(".")), {"dependabot_open_alerts": 102})


class Drift(unittest.TestCase):
    CLEAN = {"not_compared": 0, "duplicates": 0, "missing": 0, "extra": 0, "mismatches": 0}

    def test_a_kind_with_extra_rows_is_not_clean(self) -> None:
        got = {"loco": self.CLEAN, "car": {**self.CLEAN, "extra": 4}, "live": [{"name": "STS"}]}
        self.assertEqual(m2.drift_clean(got), {"drift_kinds": 2, "drift_clean_share": 0.5})

    def test_a_side_that_cannot_hold_the_kind_is_not_a_gap(self) -> None:
        got = {"loco": {**self.CLEAN, "not_compared": 1}, "live": [{"name": "Pi roster.xml"}]}
        self.assertEqual(m2.drift_clean(got)["drift_clean_share"], 1.0)

    def test_a_run_without_the_live_copies_is_no_measure(self) -> None:
        self.assertEqual(m2.drift_clean({"loco": self.CLEAN, "live": []}), {})


class ToolsInTheMeasuredTree(unittest.TestCase):
    # why: the gate measures main's tree with the branch's code; W5 moved these tools from tools/ to factory/
    def test_a_tool_is_found_where_the_measured_tree_holds_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools/ops").mkdir(parents=True)
            (root / "tools/ops/check_json.py").write_text("")
            self.assertEqual(m2.in_tree(root, "factory/repo/check_json.py"), "tools/ops/check_json.py")
            (root / "factory/repo").mkdir(parents=True)
            (root / "factory/repo/check_json.py").write_text("")
            self.assertEqual(m2.in_tree(root, "factory/repo/check_json.py"), "factory/repo/check_json.py")
            self.assertEqual(m2.in_tree(root, "factory/audit/gone.py"), "factory/audit/gone.py")


class AreaTables(unittest.TestCase):
    CARD = {
        "areas": [
            {"area": "A", "score": 9.5, "parts": {"x_share": 9.5}, "not_measured": []},
            {"area": "New", "score": 8.0, "parts": {"n": 8.0}, "not_measured": []},
        ]
    }
    OLD = {"areas": [{"area": "A", "score": 9.0, "parts": {"x_share": 9.0}, "not_measured": []}]}

    def point(self, day: str, **extra: object) -> dict:
        return {
            "date": day,
            "value": 9,
            "method": "v2",
            "provenance": {"commit": day.replace("-", "") + "abc"},
            **extra,
        }

    def test_the_newest_points_give_the_columns_and_an_area_new_in_the_rubric_is_blank_before(self) -> None:
        points = [
            {"date": "2026-12-01", "value": 8},
            self.point("2026-12-08", scaled={"factor": 1, "from": 9}),
            self.point("2026-12-08"),
            self.point("2026-12-09"),
        ]
        cards = {"2026-12-08": self.OLD, "2026-12-09": self.CARD}
        t = tables.table("p", points, lambda p: ({"x_share": 0.25, "n": 3}, cards[p["date"]]))
        assert t is not None
        self.assertEqual(["Area", "8 Dec", "9 Dec", "Measured at 20261209a"], t["columns"])
        self.assertEqual(["A", 9.0, 9.5, "x_share 25.0% (9.5)"], t["rows"][0])
        self.assertEqual(["New", "", 8.0, "n 3 (8.0)"], t["rows"][1])

    def test_code_breakdown_rows_follow_the_areas_and_are_blank_before_their_measure(self) -> None:
        points = [self.point("2026-12-08"), self.point("2026-12-09")]
        card = {"areas": [{"area": "Line-weighted grade", "score": 9.5, "parts": {"code_grade_point": 9.5},
                           "not_measured": []}]}  # fmt: skip
        old = {"code_grade_point": 3.8, "code_files": 530.0}
        new = {"code_grade_point": 3.8, "code_files": 534.0, "code_cost_size": 0.1234, "code_a_range_files": 400.0}
        t = tables.table("code", points, lambda p: (new if p["date"] == "2026-12-09" else old, card))
        assert t is not None
        self.assertEqual("Line-weighted grade", t["rows"][0][0])
        self.assertEqual(
            [
                ["Size: files over their limit", "", 9.01, "code_cost_size 0.123 (9.0)"],
                ["A-range files", "", 400, "code_a_range_files 400"],
                ["Files graded", 530, 534, "code_files 534"],
            ],
            t["rows"][1:],
        )
        self.assertEqual(9.0, tables.cost_score(0.125, 8))
        self.assertEqual(0.0, tables.cost_score(2.0, 8))
        unchanged = tables.table("p", points, lambda p: (new, card))
        assert unchanged is not None
        self.assertEqual(1, len(unchanged["rows"]))

    def test_a_card_whose_kept_files_are_missing_keeps_its_old_table(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "scores.json"
            p.write_text(
                '{"categories": [{"id": "a", "scores": [{"date": "2026-12-09", "method": "v2", "provenance": {"commit": "c"}}]}]}'
            )

            def missing(card: str) -> object:
                def scored(point: object) -> tuple[dict, dict]:
                    raise FileNotFoundError("kept measures")

                return scored

            self.assertEqual([], tables.refresh(p, missing))

    def test_no_v2_point_gives_no_table(self) -> None:
        self.assertIsNone(tables.table("p", [{"date": "2026-12-01", "value": 8}], lambda p: ({}, {})))

    def test_a_table_is_replaced_in_place_and_the_rest_of_the_file_is_untouched(self) -> None:
        text = (
            '{\n  "categories": [\n    {\n      "id": "a",\n      "scores": [\n        {"v": 1}\n      ],\n'
            '      "table": {"columns": ["x"], "rows": [["y"]]},\n      "after": 1\n    },\n'
            '    {\n      "id": "b",\n      "scores": [\n        {"v": 2}\n      ],\n      "z": 2\n    }\n  ]\n}\n'
        )
        new = {"columns": ["Area"], "rows": [["A"]]}
        out = tables.put(tables.put(text, "a", new), "b", new)
        d = json.loads(out)
        self.assertEqual([new, new], [c["table"] for c in d["categories"]])
        self.assertEqual((1, 2), (d["categories"][0]["after"], d["categories"][1]["z"]))


class Content(unittest.TestCase):
    # why: the checklist's ids, not the CSV's rows, are what each share is taken over (UC-L4 fix-up)
    LISTED = {"conflict": ["a"], "claim": ["b", "c"], "question": ["q1", "q2", "q3"]}

    def answers(self, rows: list[str], listed: dict[str, list[str]] | None = None) -> dict[str, float]:
        listed = self.LISTED if listed is None else listed
        toml = "".join(f'[[{kind}]]\nid = "{i}"\n' for kind, ids in listed.items() for i in ids)
        with tempfile.TemporaryDirectory() as tmp:
            path, checklist = Path(tmp) / "a.csv", Path(tmp) / "c.toml"
            path.write_text("id,kind,answer,checked\n" + "".join(f"{r}\n" for r in rows), encoding="utf-8")
            checklist.write_text(toml, encoding="utf-8")
            return m2.content(path, checklist)

    ALL = ["a,conflict,fixed,d", "b,claim,partly,d", "c,claim,contradicted,d"]
    QS = ["q1,question,yes,d", "q2,question,partly,d", "q3,question,no,d"]

    def test_facts_sourced_counts_the_checklists_conflicts_and_claims(self) -> None:
        got = self.answers([*self.ALL, *self.QS, "x,note,fixed,d"])
        self.assertEqual(got["content_answered_share"], 0.5 / 3)
        self.assertEqual(got["content_items"], 3)

    def test_value_to_readers_is_yes_1_partly_half_no_0_over_the_questions(self) -> None:
        got = self.answers([*self.ALL, *self.QS])
        self.assertEqual(got["audience_answered_share"], 0.5)
        self.assertEqual(got["audience_items"], 3)

    def test_a_checklist_id_with_no_row_leaves_its_share_absent(self) -> None:
        got = self.answers([*self.ALL[:2], *self.QS])
        self.assertNotIn("content_answered_share", got)
        self.assertEqual(got["content_items"], 3)
        self.assertEqual(got["audience_answered_share"], 0.5)
        got = self.answers([*self.ALL, *self.QS[:2]])
        self.assertNotIn("audience_answered_share", got)
        self.assertEqual(got["audience_items"], 3)
        self.assertIn("content_answered_share", got)

    def test_rows_for_ids_not_on_the_checklist_are_ignored(self) -> None:
        extra = ["z,claim,contradicted,d", "q9,question,yes,d", "q8,question,yes,d"]
        got = self.answers([*self.ALL, *self.QS, *extra])
        self.assertEqual(got["content_answered_share"], 0.5 / 3)
        self.assertEqual(got["audience_answered_share"], 0.5)
        self.assertEqual((got["content_items"], got["audience_items"]), (3, 3))

    def test_the_question_denominator_is_the_checklists_count(self) -> None:
        # why: one answered yes of four listed would be 1.0 over the rows; over the checklist it is absent, never 1.0
        listed = {**self.LISTED, "question": ["q1", "q2", "q3", "q4"]}
        got = self.answers([*self.ALL, *self.QS], listed)
        self.assertNotIn("audience_answered_share", got)
        self.assertEqual(got["audience_items"], 4)
        got = self.answers([*self.ALL, *self.QS, "q4,question,yes,d"], listed)
        self.assertEqual(got["audience_answered_share"], 2.5 / 4)

    def test_no_question_rows_leave_value_to_readers_not_measured(self) -> None:
        got = self.answers(self.ALL)
        self.assertNotIn("audience_answered_share", got)
        card = v2.score(got, {"ux": v2.load()[0]["ux"]})["ux"]
        self.assertIn("audience_answered_share", card["incomplete"])

    def test_the_repo_checklist_and_answers_read_without_error(self) -> None:
        got = m2.content(v2.CONTENT, v2.CHECKLIST)
        self.assertGreater(got["content_items"], 0)
        self.assertGreater(got["audience_items"], 0)

    def test_the_rubric_scores_each_area_by_its_own_measure(self) -> None:
        ux = v2.load()[0]["ux"]
        self.assertEqual(list(ux["Facts sourced"]), ["content_answered_share"])
        self.assertEqual(list(ux["Value to readers"]), ["audience_answered_share"])
        self.assertNotIn("Content and value", ux)


class Checklist(unittest.TestCase):
    ROOT = hartlib.root.REPO_ROOT

    def setUp(self) -> None:
        import tomllib

        self.toml = tomllib.loads((self.ROOT / "factory/agent/ux_content.toml").read_text(encoding="utf-8"))

    def test_ids_are_unique_across_every_kind(self) -> None:
        ids = [e["id"] for kind in ("conflict", "claim", "question") for e in self.toml[kind]]
        self.assertEqual(len(ids), len(set(ids)), sorted(i for i in ids if ids.count(i) > 1))

    def test_every_question_names_its_audience_and_a_page_on_the_site(self) -> None:
        audiences = self.toml["audiences"]
        for q in self.toml["question"]:
            with self.subTest(q=q["id"]):
                self.assertTrue(q["question"].strip())
                self.assertIn(q["audience"], audiences)
                page = q["page"].lstrip("/")
                path = self.ROOT / "www" / (page + "index.html" if not page or page.endswith("/") else page)
                self.assertTrue(path.is_file(), f"{q['page']} is not under www/")

    def test_each_audience_has_three_or_four_questions(self) -> None:
        for audience in self.toml["audiences"]:
            with self.subTest(audience=audience):
                n = sum(q["audience"] == audience for q in self.toml["question"])
                self.assertIn(n, (3, 4))

    def test_question_answers_are_the_ones_the_measure_reads(self) -> None:
        self.assertEqual(self.toml["question_answers"], ["yes", "partly", "no"])


if __name__ == "__main__":
    unittest.main()
