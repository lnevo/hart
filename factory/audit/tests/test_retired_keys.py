"""Tests of factory/repo/retired_keys.py (ADR-039 decision 4; factory/data/README.md, Retiring a key)."""

from __future__ import annotations

import contextlib
import io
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
from hartlib.core.files import tracked_files  # noqa: E402

hartlib.root.use("factory/repo", "factory/audit", "factory/audit/tests")
import ratchet_base  # noqa: E402
import repo_template  # noqa: E402
import retired_keys as R  # noqa: E402

ENTITIES = (
    "kind,key,master,copies,outside_tools,wins_in_session\n"
    "thing,thing_id,data/things.csv (the things),none,none,repo\n"
    "part,thing_id + n,data/parts.csv,none,none,repo\n"
    "retired key,kind + old_key,factory/data/retired_keys.csv,none,none,repo\n"
)
SIDECARS = {
    "data/things.columns.csv": "column,description,key\nthing_id,id,yes\nname,name,\n",
    "data/parts.columns.csv": "column,description,key\nthing_id,id,yes\nn,number,yes\n",
    "factory/data/retired_keys.columns.csv": (
        "column,description,key\nkind,k,yes\nold_key,o,yes\nnew_key,n,\ndate,d,\ncommit,c,\nnote,w,\n"
    ),
}
RETIRED_HEAD = "kind,old_key,new_key,date,commit,note\n"


class Scratch(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = {k: v for k, v in os.environ.items() if k != ratchet_base.ENV}
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.write("factory/data/entities.csv", ENTITIES)
        for path, text in SIDECARS.items():
            self.write(path, text)
        self.write("data/things.csv", "thing_id,name\nt:a,A\nt:b,B\n")
        self.write("data/parts.csv", "thing_id,n\nt:a,1\nt:a,2\n")
        self.retire("")

    def write(self, path: str, text: str) -> None:
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text, encoding="utf-8")

    def retire(self, rows: str) -> None:
        self.write(R.RETIRED, RETIRED_HEAD + rows)

    def git(self, *args: str) -> str:
        return repo_template.git("-c", "user.name=t", "-c", "user.email=t@t", *args, cwd=self.root)

    def commit_base(self) -> None:
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        os.environ[ratchet_base.ENV] = self.git("rev-parse", "HEAD")


class Masters(Scratch):
    def test_each_kind_maps_to_its_sidecar_and_the_retired_file_is_left_out(self) -> None:
        masters = R.read_masters(self.root)
        self.assertEqual(sorted(masters), ["data/parts.columns.csv", "data/things.columns.csv"])
        self.assertEqual(masters["data/things.columns.csv"].kinds, ("thing",))

    def test_a_pair_master_maps_to_the_pair_sidecar(self) -> None:
        self.write("factory/data/entities.csv", ENTITIES + "dev,id,data/dev_field.csv (owner cells),none,none,repo\n")
        self.write("data/dev.columns.csv", "column,description,key\nid,id,yes\n")
        self.assertIn("data/dev.columns.csv", R.read_masters(self.root))

    def test_the_entities_key_wins_over_the_sidecar_key_and_a_comment_is_dropped(self) -> None:
        spec = [
            {"column": "level", "key": "level=1;2"},
            {"column": "id", "key": "level=1;2"},
            {"column": "name", "key": "level="},
        ]
        self.assertEqual(R.key_columns(("occupancy (user name)", "id (block:...)"), spec), [("yes", ["id"])])
        self.assertEqual(
            R.key_columns(("no such column",), spec), [("level=1;2", ["level", "id"]), ("level=", ["name"])]
        )

    def test_a_key_of_several_columns_is_joined_with_a_slash(self) -> None:
        rows = [{"a": "1", "b": "x"}, {"a": "", "b": ""}]
        self.assertEqual(R.keys_of(rows, [("yes", ["a", "b"])], ["a", "b"]), {"1/x"})


class Live(Scratch):
    def test_a_retired_key_a_master_holds_again_fails(self) -> None:
        self.retire("thing,t:b,,2026-12-08,abc,removed\nthing,t:z,t:a,2026-12-08,abc,renamed\n")
        problems = R.live_problems(self.root)
        self.assertEqual(len(problems), 1)
        self.assertIn("'t:b' is retired", problems[0])

    def test_a_composite_key_is_matched_whole(self) -> None:
        self.retire("part,t:a/2,,2026-12-08,,removed\npart,t:a/3,,2026-12-08,,removed\n")
        self.assertEqual(len(R.live_problems(self.root)), 1)

    def test_a_kind_with_no_master_fails(self) -> None:
        self.retire("ghost,g:1,,2026-12-08,,removed\n")
        self.assertIn("kind 'ghost' has no master", R.live_problems(self.root)[0])


class History(Scratch):
    def test_outside_git_the_history_part_is_skipped(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != "CHECK_BASE"}
        with mock.patch.dict(os.environ, env, clear=True):
            problems, note = R.history_problems(self.root)
        self.assertEqual(problems, [])
        self.assertIn("skipped", note)

    def test_a_bad_check_base_fails_instead_of_skipping(self) -> None:
        self.commit_base()
        with mock.patch.dict(os.environ, {"CHECK_BASE": "deadbeef"}), self.assertRaises(ratchet_base.BaseError):
            R.history_problems(self.root)

    def test_check_data_exits_2_when_the_base_cannot_be_read(self) -> None:
        import check_data

        with (
            mock.patch.object(check_data, "find_sidecars", return_value=[self.root / "data/things.columns.csv"]),
            mock.patch.object(R, "live_problems", return_value=[]),
            mock.patch.object(R, "history_problems", side_effect=ratchet_base.BaseError("no merge base")),
        ):
            self.assertEqual(check_data.main([]), 2)
            self.write("data/things.csv", "thing_id,name\nt:a,A\nt:a,B\n")
            self.assertEqual(check_data.main([]), 2)

    def test_check_data_prints_each_problem_and_fails(self) -> None:
        import check_data

        err, out = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(R, "live_problems", return_value=["'t:b' is retired"]),
            mock.patch.object(R, "history_problems", return_value=([], "1 changed master")),
            contextlib.redirect_stderr(err),
            contextlib.redirect_stdout(out),
        ):
            self.assertTrue(check_data.check_retired_keys())
        self.assertIn("check_data: retired keys: 't:b' is retired", err.getvalue())
        self.assertIn("1 problem(s); 1 changed master", out.getvalue())

    def test_a_key_lost_since_the_base_needs_a_row(self) -> None:
        self.commit_base()
        self.write("data/things.csv", "thing_id,name\nt:a,A\nt:c,B\n")
        problems, note = R.history_problems(self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("'t:b' was there", problems[0])
        self.assertIn("1 changed master", note)
        self.retire("thing,t:b,t:c,2026-12-08,,renamed\n")
        self.assertEqual(R.history_problems(self.root)[0], [])

    def test_a_row_of_another_kind_does_not_cover_it(self) -> None:
        self.commit_base()
        self.write("data/parts.csv", "thing_id,n\nt:a,1\n")
        self.retire("thing,t:a/2,,2026-12-08,,removed\n")
        self.assertIn("'t:a/2' was there", R.history_problems(self.root)[0][0])
        self.retire("part,t:a/2,,2026-12-08,,removed\n")
        self.assertEqual(R.history_problems(self.root)[0], [])

    def test_unchanged_masters_are_not_read(self) -> None:
        self.commit_base()
        self.assertEqual(
            R.history_problems(self.root),
            ([], f"history checked against {os.environ[ratchet_base.ENV][:12]}, 0 changed master(s)"),
        )

    def test_a_single_master_turned_into_a_pair_is_still_checked(self) -> None:
        self.commit_base()
        (self.root / "data/things.csv").unlink()
        self.write("data/things_generated.csv", "thing_id,name\nt:a,A\n")
        self.write("data/things_field.csv", "thing_id,name\n")
        problems, note = R.history_problems(self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("data/things_generated.csv: key 't:b' was there", problems[0])
        self.assertNotIn("not checked", note)

    def test_a_base_copy_that_does_not_read_is_named_in_the_note(self) -> None:
        self.write("data/things.columns.csv", "column,bogus\nthing_id,id\nname,name\n")
        self.commit_base()
        self.write("data/things.columns.csv", SIDECARS["data/things.columns.csv"])
        self.write("data/things.csv", "thing_id,name\nt:a,A\n")
        problems, note = R.history_problems(self.root)
        self.assertEqual(problems, [])
        self.assertIn("1 not checked: data/things.columns.csv (the base copy does not read", note)

    def test_a_master_moved_since_the_base_is_checked_at_its_old_path(self) -> None:
        self.commit_base()
        (self.root / "moved").mkdir()
        self.git("mv", "data/things.csv", "moved/things.csv")
        self.git("mv", "data/things.columns.csv", "moved/things.columns.csv")
        self.write("factory/data/entities.csv", ENTITIES.replace("data/things.csv", "moved/things.csv"))
        self.write("moved/things.csv", "thing_id,name\nt:a,A\n")
        problems = R.history_problems(self.root)[0]
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("moved/things.csv: key 't:b' was there", problems[0])

    def test_a_master_new_since_the_base_passes(self) -> None:
        self.commit_base()
        self.write("factory/data/entities.csv", ENTITIES + "fresh,id,data/fresh.csv,none,none,repo\n")
        self.write("data/fresh.columns.csv", "column,description,key\nid,id,yes\n")
        self.write("data/fresh.csv", "id\nf:1\n")
        self.assertEqual(R.history_problems(self.root)[0], [])


class PlannedOnly(Scratch):
    """Keys of a level that was never built go with no row (owner, 2026-12-28); a wired or field one still needs one."""

    HEAD = "level,id,user_name,assignment,detector\n"
    PLANNED = "2,block:a,Track A,virtual,planned\n2,mast:b,Mast 2,virtual,\n3,switch:7,Switch 7,none,\n"

    def setUp(self) -> None:
        super().setUp()
        self.write(
            "factory/data/entities.csv", ENTITIES + "device,id,jmri/layouts/hart/data/devices.csv,none,none,repo\n"
        )
        self.write(
            "jmri/layouts/hart/data/devices.columns.csv",
            "column,file,description,key\nlevel,field,l,\nid,field,i,yes\nuser_name,field,u,\n"
            "assignment,field,a,\ndetector,field,d,\n",
        )

    def gone(self, generated: str, owner: str = "", wiring: str = "2,det:a,planned\n") -> tuple[list[str], str]:
        """history_problems once every main and upper row of these files is gone."""
        kept = "1,block:s,Track S,field,wired\n"
        self.write(R.DEVICE_FILES[0], self.HEAD + owner)
        self.write(R.DEVICE_FILES[1], self.HEAD + kept + generated)
        self.write(R.WIRING, "level,id,status\n1,det:s,wired\n" + wiring)
        self.commit_base()
        self.write(R.DEVICE_FILES[0], self.HEAD)
        self.write(R.DEVICE_FILES[1], self.HEAD + kept)
        return R.history_problems(self.root)

    def test_the_files_it_reads_are_tracked_ones(self) -> None:
        """A path git does not know at the base would read as a base with no device files, so no level as planned."""
        wanted = [*R.DEVICE_FILES, R.WIRING]
        self.assertEqual([Path(p).name for p in wanted], ["devices_field.csv", "devices_generated.csv", "wiring.csv"])
        self.assertEqual(sorted(tracked_files(R.ROOT, *wanted)), sorted(wanted))

    def test_planned_and_virtual_rows_go_with_no_row_and_are_counted(self) -> None:
        problems, note = self.gone(self.PLANNED)
        self.assertEqual(problems, [])
        self.assertIn("3 key(s) of a level never built gone with no row", note)

    def test_one_field_device_makes_its_whole_level_need_rows(self) -> None:
        problems, _note = self.gone(self.PLANNED + "2,switch:9,Switch 9,field,\n")
        self.assertEqual([p.split("'")[1] for p in problems], ["block:a", "mast:b", "switch:9"])

    def test_a_wired_detector_or_wiring_row_needs_rows(self) -> None:
        problems, _note = self.gone(self.PLANNED + "3,block:w,Track W,virtual,wired\n", wiring="2,det:a,wired\n")
        self.assertEqual([p.split("'")[1] for p in problems], ["block:a", "block:w", "mast:b", "switch:7"])

    def test_the_owners_row_needs_one(self) -> None:
        problems, _note = self.gone(self.PLANNED, owner="2,mast:b,Mast 2,,\n")
        self.assertEqual([p.split("'")[1] for p in problems], ["mast:b"])

    def test_a_staging_key_always_needs_one(self) -> None:
        problems, _note = self.gone(self.PLANNED + "1,block:t,Track T,virtual,none\n")
        self.assertEqual([p.split("'")[1] for p in problems], ["block:t"])

    def test_a_renumbered_device_needs_none(self) -> None:
        """The ID changed and the permanent number lives on; a device that went with its number still needs a row."""
        head = "number,kind,parts,id,held,retired\n"
        self.write(R.NUMBERS, head + "N0001,switch,,switch:5,yes,\nN0002,switch,,switch:9,yes,\n")
        five = "1,switch:5,Switch 5,field,\n1,fb:5:N,FB Switch 5 N,field,\n"
        self.gone(five + "1,switch:9,Switch 9,field,\n")
        self.write(R.DEVICE_FILES[1], self.HEAD + "1,block:s,Track S,field,wired\n" + five.replace("5", "41"))
        self.write(R.NUMBERS, head + "N0001,switch,,switch:41,yes,\nN0002,switch,,switch:9,yes,5.7\n")
        self.assertEqual([p.split("'")[1] for p in R.history_problems(self.root)[0]], ["switch:9"])

    def test_a_key_with_no_level_takes_its_devices(self) -> None:
        built = R.NeverBuilt(frozenset({"2"}), {"block:a": "2", "block:s": "1"}, frozenset({"Mast 2"}))
        rows = ({"id": "block:a"}, {"id": "block:s"}, {"id": "block:x"}, {"level": "2", "mast": "Mast 2"})
        self.assertEqual([built.covers(r) for r in rows], [True, False, False, False])


class Register(Scratch):
    def setUp(self) -> None:
        super().setUp()
        self.retire("thing,t:z,t:a,2026-12-08,abc,renamed\n")
        self.commit_base()

    def test_a_row_deleted_while_the_key_stays_retired_fails(self) -> None:
        self.retire("")
        self.write("data/things.csv", "thing_id,name\nt:a,A2\nt:b,B\n")
        problems = R.history_problems(self.root)[0]
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("row for 't:z' was there", problems[0])

    def test_a_row_goes_when_the_key_comes_back_to_its_record(self) -> None:
        self.retire("thing,t:a,t:z,2026-12-09,,renamed back\n")
        self.write("data/things.csv", "thing_id,name\nt:z,A\nt:b,B\n")
        self.assertEqual(R.history_problems(self.root)[0], [])

    def test_a_row_goes_when_the_naming_convention_gives_the_key_again(self) -> None:
        """The owner's rule of 2026-12-28: also beside the key the old record moved on to, and for a removed key."""
        self.retire("thing,t:z,t:a,2026-12-08,abc,renamed\nthing,t:y,,2026-12-08,abc,removed\n")
        self.commit_base()
        self.retire("")
        self.write("data/things.csv", "thing_id,name\nt:a,A\nt:b,B\nt:y,Y\nt:z,Z\n")
        self.assertEqual(R.history_problems(self.root)[0], [])

    def test_a_new_key_does_not_change(self) -> None:
        self.retire("thing,t:z,t:b,2026-12-08,abc,renamed\n")
        problems = R.history_problems(self.root)[0]
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("had new_key 't:a'", problems[0])

    def test_a_filled_in_commit_and_a_new_row_pass(self) -> None:
        self.retire("thing,t:z,t:a,2026-12-08,def,renamed (ruling 1)\nthing,t:y,,2026-12-08,,removed\n")
        self.assertEqual(R.history_problems(self.root)[0], [])


class TheRepo(unittest.TestCase):
    def test_no_master_holds_a_retired_key(self) -> None:
        self.assertEqual(R.live_problems(), [])


if __name__ == "__main__":
    unittest.main()
