"""Report card points rebaselined when a measure's method changes: wiki/projects/repo-trim.md R1b."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit")

import report_cards_page as page  # noqa: E402
import report_cards_ratchet as ratchet  # noqa: E402
import report_cards_rebaseline as rb  # noqa: E402
import report_cards_v2 as v2  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402

OLD = "[ax.Instructions]\nagents_md_words = [[1500, 10], [2100, 9]]\n\n[ax.Memory]\nmemory_words = [[0, 10], [10000, 0]]\n"
NEW = (
    "[ax.Instructions]\nagents_md_words = [[800, 10], [950, 9]]\n\n[ax.Memory]\nmemory_words = [[0, 10], [10000, 0]]\n"
)
WHY = "agents_md_words: root plus the longest chain"


class Rebaseline(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.kept = Path(tmp.name)
        self.change = rb.Change("ax", "agents_md_words", NEW, WHY)
        # why: 2100 summed words give Instructions 9 under the old band; the chain at the same commit is 950, also 9
        self.old = self.point(OLD, {"agents_md_words": 2100, "memory_words": 2000}, "2026-12-10", "a")
        self.new = rb.rebaseline(self.old, 950, self.change, self.kept)

    def point(self, rubric: str, tree: dict, day: str, name: str) -> dict:
        path = self.kept / f"{name}.toml"
        path.write_text(rubric, encoding="utf-8")
        got = {"commit": name * 40, "window": None, "measures": {"tree": tree}}
        rules, digest = v2.load(path)
        prov = v2.provenance(got, digest)
        v2.keep(got, path, prov, self.kept)
        value = round(v2.score(v2.flat(got), rules)["ax"]["value"], 3)
        return {"date": day, "value": value, "label": name, "method": "v2", "provenance": prov}

    def test_only_the_changed_measure_and_its_band_move_and_the_first_value_is_kept(self) -> None:
        self.assertEqual(8.5, self.old["value"])
        self.assertEqual(8.5, self.new["value"])
        self.assertEqual({"from": 8.5, "provenance": self.old["provenance"], "method": WHY}, self.new["rebaseline"])
        self.assertEqual((self.old["date"], self.old["label"]), (self.new["date"], self.new["label"]))
        prov = self.new["provenance"]
        got = json.loads((self.kept / "measures" / f"{prov['commit']}-{prov['measures']}.json").read_text())
        self.assertEqual({"agents_md_words": 950, "memory_words": 2000}, got["measures"]["tree"])
        self.assertEqual(NEW, (self.kept / "rubrics" / f"{prov['rubric']}.toml").read_text())

    def test_verify_checks_both_the_rebaselined_value_and_the_value_it_came_from(self) -> None:
        cats = lambda p: {"categories": [{"id": "ax", "scores": [p]}]}  # noqa: E731
        self.assertEqual([], v2.verify(cats(self.new), self.kept))
        wrong_from = {**self.new, "rebaseline": {**self.new["rebaseline"], "from": 9.9}}
        self.assertIn(
            "rebaselined from 9.9, its first measures and rubric give 8.5", v2.verify(cats(wrong_from), self.kept)[0]
        )
        no_method = {**self.new, "rebaseline": {"from": 8.5, "provenance": self.old["provenance"]}}
        self.assertIn("names no method", v2.verify(cats(no_method), self.kept)[0])
        no_prov = {**self.new, "rebaseline": {"from": 8.5, "method": WHY}}
        self.assertIn("rebaseline needs from", v2.verify(cats(no_prov), self.kept)[0])

    def test_a_rebaseline_is_no_ratchet_step(self) -> None:
        # why: the old method scored this commit 9.5; the new one 9.0: a run at the same tree is no drop against the rebaseline
        old = self.point(OLD, {"agents_md_words": 1800, "memory_words": 1000}, "2026-12-10", "b")
        new = rb.rebaseline(old, 950, self.change, self.kept)
        self.assertTrue(rb.is_rebaseline(new))
        ledger = ratchet.Ledger([], date(2026, 12, 11))
        self.assertIsNone(ratchet.decide(ratchet.Measured("ax", new["value"], (), True), new, ledger, "daily"))
        before = ratchet.decide(ratchet.Measured("ax", new["value"], (), True), old, ledger, "daily")
        self.assertIsInstance(before, ratchet.Drop, "without the rebaseline the method change alone is a drop")

    def test_a_rebaseline_is_not_progress_and_a_real_cut_still_is(self) -> None:
        # why: 1800 summed words under the new band read as a fall; the chain then (950) to the chain now (800) is the gain
        old = self.point(OLD, {"agents_md_words": 1800, "memory_words": 1000}, "2026-12-10", "b")
        new = rb.rebaseline(old, 950, self.change, self.kept)
        cut = self.point(NEW, {"agents_md_words": 800, "memory_words": 1000}, "2026-12-11", "c")
        same = self.point(NEW, {"agents_md_words": 950, "memory_words": 1000}, "2026-12-11", "d")

        def line(before: dict, now: dict) -> str:
            return page.slippage(
                {"categories": [{"id": "ax", "title": "AX", "scale": 10, "scores": [before, now]}]}, self.kept
            )[0]

        self.assertIn("(+0)", line(new, same))
        self.assertIn("(+0.5)", line(new, cut))
        # why: 1800 under the new band scores 4.33 against the chain's 9, which slippage would read as progress
        self.assertIn("both score: +2.833", line(old, same), "without the rebaseline the method reads as a gain")

    def test_a_second_rebaseline_keeps_the_first_from(self) -> None:
        again = rb.rebaseline(self.new, 800, self.change, self.kept)
        self.assertEqual(
            (8.5, self.old["provenance"]), (again["rebaseline"]["from"], again["rebaseline"]["provenance"])
        )
        self.assertEqual(9.0, again["value"])

    def test_a_point_at_or_after_the_change_that_disagrees_with_the_new_method_stops_the_run(self) -> None:
        scores = {"categories": [{"id": "ax", "scores": [self.old]}]}
        with mock.patch.dict(rb.METHODS, {"agents_md_words": (lambda root, c: 950, WHY)}):
            with mock.patch.object(rb, "is_before", return_value=True):
                self.assertEqual([950], [t["taken"] for t in rb.plan(scores, self.change, "x", Path("."), self.kept)])
            with mock.patch.object(rb, "is_before", return_value=False):
                with self.assertRaises(rb.RebaselineError):
                    rb.plan(scores, self.change, "x", Path("."), self.kept)
        with mock.patch.dict(rb.METHODS, {"agents_md_words": (lambda root, c: 2100, WHY)}):
            self.assertEqual([], rb.plan(scores, self.change, "x", Path("."), self.kept))

    def test_a_point_line_is_swapped_whole_in_scores_json(self) -> None:
        text = "[\n        " + json.dumps(self.old) + "\n]"
        self.assertEqual(json.loads(rb.replace_point(text, self.old, self.new)), [self.new])
        with self.assertRaises(rb.RebaselineError):
            rb.replace_point(text + text, self.old, self.new)


class RenamedMeasure(unittest.TestCase):
    OLD = "[ax.Session]\norient_seconds = [[1, 10], [21, 0]]\n"
    NEW = "[ax.Session]\norient_cpu_seconds = [[8, 10], [50, 0]]\n"

    def test_wall_time_is_kept_unscored_and_the_cpu_time_takes_its_band(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            kept = Path(name)
            path = kept / "old.toml"
            path.write_text(self.OLD, encoding="utf-8")
            got = {"commit": "a" * 40, "window": None, "measures": {"machine": {"orient_seconds": 21.0}}}
            rules, digest = v2.load(path)
            prov = v2.provenance(got, digest)
            v2.keep(got, path, prov, kept)
            old = {"date": "2026-12-11", "value": 0.0, "method": "v2", "provenance": prov}
            self.assertEqual(0.0, round(v2.score(v2.flat(got), rules)["ax"]["value"], 3))
            change = rb.Change("ax", "orient_cpu_seconds", self.NEW, rb.METHODS["orient_cpu_seconds"][1])
            new = rb.rebaseline(old, 2.5, change, kept)
            p = new["provenance"]
            body = json.loads((kept / "measures" / f"{p['commit']}-{p['measures']}.json").read_text())
            self.assertEqual({"orient_wall_seconds": 21.0, "orient_cpu_seconds": 2.5}, body["measures"]["machine"])
            self.assertEqual(10.0, new["value"])
            self.assertEqual(0.0, new["rebaseline"]["from"])
            self.assertIn("not wall time", new["rebaseline"]["method"])
            self.assertEqual([], v2.verify({"categories": [{"id": "ax", "scores": [new]}]}, kept))


class AddedMeasures(unittest.TestCase):
    HEAD = '[project."Privacy and security"]\ndependabot_open_alerts = [[0, 10], [3, 8]]\nprivate_hosts_fails = [[0, 10], [1, 4]]\n'
    ADDS = (
        "codeql_high_alerts = [[0, 10], [2, 4]]\ncodeql_other_alerts = [[0, 10], [3, 9]]\n"
        "passkey_checks_failed = [[0, 10], [1, 4]]\npasskey_repo_checks_failed = [[0, 10], [1, 4]]\n"
    )
    TAKEN = {
        "codeql_high_alerts": 2,
        "codeql_other_alerts": 0,
        "passkey_checks_failed": 0,
        "passkey_repo_checks_failed": 0,
    }

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.kept = Path(tmp.name)
        path = self.kept / "old.toml"
        path.write_text(self.HEAD, encoding="utf-8")
        got = {
            "commit": "a" * 40,
            "window": None,
            "measures": {"tree": {"dependabot_open_alerts": 0, "private_hosts_fails": 0}},
        }
        _, digest = v2.load(path)
        prov = v2.provenance(got, digest)
        v2.keep(got, path, prov, self.kept)
        self.old = {"date": "2026-12-11", "value": 10.0, "method": "v2", "provenance": prov}
        change = rb.Change("project", "", self.HEAD + self.ADDS, rb.ADDED_WHY)
        self.new = rb.add_measures(self.old, self.TAKEN, change, self.kept)

    def test_the_measures_join_their_parts_and_the_card_is_scored_with_their_bands(self) -> None:
        p = self.new["provenance"]
        body = json.loads((self.kept / "measures" / f"{p['commit']}-{p['measures']}.json").read_text())
        self.assertEqual(
            {"dependabot_open_alerts": 0, "private_hosts_fails": 0},
            {
                k: v
                for k, v in body["measures"]["tree"].items()
                if k in ("dependabot_open_alerts", "private_hosts_fails")
            },
        )
        self.assertEqual(0, body["measures"]["tree"]["passkey_repo_checks_failed"])
        self.assertEqual(2, body["measures"]["window"]["codeql_high_alerts"])
        self.assertEqual(9.0, self.new["value"])
        self.assertEqual(10.0, self.new["rebaseline"]["from"])
        self.assertEqual(rb.ADDED_WHY, self.new["rebaseline"]["method"])
        text = (self.kept / "rubrics" / f"{p['rubric']}.toml").read_text()
        self.assertEqual(self.HEAD.splitlines()[:3] + self.ADDS.splitlines(), text.splitlines())
        self.assertEqual([], v2.verify({"categories": [{"id": "project", "scores": [self.new]}]}, self.kept))

    def test_added_names_match_the_rubric_and_the_run(self) -> None:
        rules, _ = v2.load(v2.RUBRIC)
        self.assertTrue(set(rb.ADDED) <= set(rules["project"]["Privacy and security"]))


class Repo(unittest.TestCase):
    def test_the_chain_read_from_a_commit_matches_the_measure_of_the_tree(self) -> None:
        root = hartlib.root.REPO_ROOT
        self.assertEqual(m2.instructions(root)["agents_md_words"], rb.agents_md_chain_at(root, "HEAD"))

    def test_kept_ax_points_before_the_change_are_rebaselined(self) -> None:
        cat = next(c for c in json.loads(v2.SCORES.read_text())["categories"] if c["id"] == "ax")
        v2_points = [p for p in cat["scores"] if p.get("method") == "v2" and "scaled" not in p]
        rebased = [p for p in v2_points if rb.is_rebaseline(p)]
        self.assertGreaterEqual(len(rebased), 4)
        methods = {why for _, why in rb.METHODS.values()}
        self.assertTrue(all(p["rebaseline"]["method"] in methods for p in rebased))


if __name__ == "__main__":
    unittest.main()
