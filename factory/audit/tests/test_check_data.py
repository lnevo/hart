"""factory/repo/check_data.py: each sidecar rule passes and fails, the glob, the pair master and the repo's readers."""

from __future__ import annotations

import csv
import importlib.util
import subprocess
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
SPEC = importlib.util.spec_from_file_location("check_data", ROOT / "factory/repo/check_data.py")
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)

HEAD = "column,description,type,required,key,refs,values\n"


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write(self, name: str, text: str) -> Path:
        p = self.tmp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def problems(self, sidecar_rows: str, master: str, name: str = "t") -> list[str]:
        side = self.write(f"{name}.columns.csv", HEAD + sidecar_rows)
        self.write(f"{name}.csv", master)
        return C.Checker().check(side)

    def passes(self, sidecar_rows: str, master: str) -> None:
        self.assertEqual(self.problems(sidecar_rows, master), [])

    def fails(self, sidecar_rows: str, master: str, pattern: str) -> None:
        found = self.problems(sidecar_rows, master)
        self.assertTrue(found, "expected a problem")
        self.assertRegex(" | ".join(found), pattern)


class Types(Base):
    def test_int(self) -> None:
        self.passes("n,x,int,,,,\n", 'n\n1\n-4\n""\n')
        self.fails("n,x,int,,,,\n", "n\n1\n2.5\n", r"'2.5' is not an integer")

    def test_float(self) -> None:
        self.passes("n,x,float,,,,\n", "n\n1\n2.5\n.5\n1e3\n")
        self.fails("n,x,float,,,,\n", "n\nabc\n", r"'abc' is not a number")

    def test_bool(self) -> None:
        self.passes("b,x,bool,,,,\n", 'b\nyes\nno\n""\n')
        self.fails("b,x,bool,,,,\n", "b\ntrue\n", r"'true' is not yes or no")

    def test_enum(self) -> None:
        self.passes("e,x,enum,,,,L;R\n", "e\nL\nR\n")
        self.fails("e,x,enum,,,,L;R\n", "e\nX\n", r"'X' is not one of L;R")

    def test_id_list(self) -> None:
        self.passes("l,x,id-list,,,,\n", "l\na;b\nc\n")
        self.fails("l,x,id-list,,,,\n", "l\na;;b\n", r"empty or padded item")
        self.fails("l,x,id-list,,,,\n", "l\na; b\n", r"empty or padded item")
        self.fails("l,x,id-list,,,,\n", "l\na;a\n", r"names an item twice")

    def test_str_and_empty_rules_take_anything(self) -> None:
        self.passes("s,x,str,,,,\nt,x,,,,,\n", "s,t\n,\nanything,at all\n")


class Required(Base):
    def test_yes(self) -> None:
        self.passes("a,x,,yes,,,\n", "a\n1\n")
        self.fails("a,x,,yes,,,\n", 'a\n1\n""\n', r"a is required: t.csv line 3")

    def test_condition(self) -> None:
        rows = "lv,x,,,,,\nh,x,,lv=2;3,,,\n"
        self.passes(rows, "lv,h\n1,\n2,x\n3,y\n")
        self.fails(rows, "lv,h\n1,\n3,\n", r"h is required where lv is 2\|3: t.csv line 3")

    def test_condition_on_an_empty_value(self) -> None:
        self.fails("lv,x,,,,,\nh,x,,lv=,,,\n", "lv,h\n,\n1,\n", r"where lv is : t.csv line 2")


class Keys(Base):
    def test_one_column(self) -> None:
        self.passes("id,x,,,yes,,\n", "id\na\nb\n")
        self.fails("id,x,,,yes,,\n", "id\na\na\n", r"key id is not unique: a")
        self.fails("id,x,,,yes,,\n", 'id\na\n""\n', r"key id is empty: t.csv line 3")

    def test_composite_key_with_a_condition(self) -> None:
        rows = "lv,x,,,lv=1;2,,\nid,x,,,lv=1;2,,\n"
        self.passes(rows, "lv,id\n1,a\n2,a\n,\n,\n")  # (1,a) and (2,a) differ; level-less rows are out
        self.fails(rows, "lv,id\n1,a\n1,a\n", r"key lv,id is not unique: 1/a")

    def test_two_keys(self) -> None:
        rows = "lv,x,,,,,\nh,x,,,lv=2,,\nos,x,,,lv=1,,\n"
        self.passes(rows, "lv,h,os\n2,a,\n2,b,\n1,,a\n1,,b\n")
        self.fails(rows, "lv,h,os\n1,,a\n1,,a\n", r"key os is not unique")


class Refs(Base):
    def test_values_and_list_items_must_exist(self) -> None:
        self.write("places.csv", "name\nBrick\nBarn\n")
        rows = "p,x,,,,places.csv:name,\nps,x,id-list,,,places.csv:name,\n"
        old, C.ROOT = C.ROOT, self.tmp
        try:
            self.passes(rows, "p,ps\nBrick,Brick;Barn\n,\n")
            self.fails(rows, "p,ps\nPlane,Brick\n", r"p names what is not in .*'Plane'")
            self.fails(rows, "p,ps\nBrick,Brick;Mill\n", r"ps names what is not in .*'Mill'")
        finally:
            C.ROOT = old

    def test_several_targets(self) -> None:
        self.write("a.csv", "n\nx\n")
        self.write("b.csv", "m\ny\n")
        old, C.ROOT = C.ROOT, self.tmp
        try:
            self.passes("p,x,id-list,,,a.csv:n;b.csv:m,\n", "p\nx;y\n")
            self.fails("p,x,,,,a.csv:n;b.csv:m,\n", "p\nz\n", r"'z'")
            self.assertRaisesRegex(C.DataError, "no column q", self.problems, "p,x,,,,a.csv:q,\n", "p\nx\n")
            self.write("empty.csv", "n\n")
            self.assertRaisesRegex(C.DataError, "no column q", self.problems, "p,x,,,,empty.csv:q,\n", "p\nx\n")
            self.write("gappy.csv", "n\nx\n\ny\n")
            self.assertRaisesRegex(
                C.DataError, "gappy.csv line 3: 0 fields", self.problems, "p,x,,,,gappy.csv:n,\n", "p\nx\n"
            )
        finally:
            C.ROOT = old


class Sidecars(Base):
    def test_a_bad_sidecar_is_an_error(self) -> None:
        cases = [
            ("t.columns.csv", "column,colour\n", "header"),
            ("t.columns.csv", HEAD + "a,x,date,,,,\n", "type 'date'"),
            ("t.columns.csv", HEAD + "a,x,enum,,,,\n", "enum column has values"),
            ("t.columns.csv", HEAD + "a,x,,maybe,,,\n", "not yes or a condition"),
            ("t.columns.csv", HEAD + "a,x,,,,nofile,\n", "is not path/file.csv:column"),
            ("t.columns.csv", HEAD + "a,x\n", "2 fields, expected 7"),
            ("t.columns.csv", HEAD + "a,x,,,,,\na,y,,,,,\n", "described twice"),
        ]
        for name, text, pattern in cases:
            with self.subTest(pattern):
                self.assertRaisesRegex(C.DataError, pattern, C.read_sidecar, self.write(name, text))

    def test_the_master_header_is_the_sidecar_columns(self) -> None:
        self.assertRaisesRegex(
            C.DataError, "header is not the sidecar", self.problems, "a,x,,,,,\nb,x,,,,,\n", "b,a\n1,2\n"
        )

    def test_a_master_row_with_an_unquoted_comma_is_an_error(self) -> None:
        self.assertRaisesRegex(
            C.DataError,
            r"t\.csv line 3: 3 fields, expected 2",
            self.problems,
            "a,x,,,,,\nb,x,,,,,\n",
            'a,b\n1,"2,3"\n1,2,3\n',
        )

    def test_an_entities_row_with_a_wrong_column_count_fails_main(self) -> None:
        import io
        from contextlib import redirect_stderr, redirect_stdout

        side = self.write("entities.columns.csv", (ROOT / "factory/data/entities.columns.csv").read_text("utf-8"))
        rows = (ROOT / "factory/data/entities.csv").read_text("utf-8").splitlines(keepends=True)
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.write("entities.csv", "".join(rows))
            self.assertEqual(C.main([str(side)]), 0)
            self.write("entities.csv", "".join([*rows, "extra kind,id,x.csv,,,repo,one too many\n"]))
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(C.main([str(side)]), 1)
        self.assertRegex(err.getvalue(), rf"entities\.csv line {len(rows) + 1}: 7 fields, expected 6")

    def test_no_master(self) -> None:
        side = self.write("lone.columns.csv", HEAD + "a,x,,,,,\n")
        self.assertRaisesRegex(C.DataError, "no master", C.Checker().check, side)

    def test_the_old_formats_still_read(self) -> None:
        side = self.write("old.columns.csv", "column,file,description\na,field,text\n")
        self.write("old.csv", "a\n1\n")
        self.assertEqual(C.Checker().check(side), [])


class Pair(Base):
    RULES = (
        "column,file,description,type,required,key,refs,values\n"
        "level,field,x,enum,,level=1;2,,1;2\nid,field,x,,level=1;2,level=1;2,,\n"
        "role,field,x,enum,level=1;2,,,a;b\nname,field,x,,yes,level=,,\n"
    )

    def test_field_cells_win_and_unmatched_field_rows_are_added(self) -> None:
        side = self.write("dev.columns.csv", self.RULES)
        self.write("dev_generated.csv", "level,id,role,name\n1,x,,X\n2,x,b,X2\n")
        self.write("dev_field.csv", "level,id,role,name\n1,x,a,\n,,,Loose\n")
        checker = C.Checker()
        self.assertEqual(checker.check(side), [])
        _, _, rows, _ = checker.master(side)
        self.assertEqual(
            [(r["level"], r["role"], r["name"]) for r in rows], [("1", "a", "X"), ("2", "b", "X2"), ("", "", "Loose")]
        )

    def test_a_rule_the_merge_breaks_fails(self) -> None:
        side = self.write("dev.columns.csv", self.RULES)
        self.write("dev_generated.csv", "level,id,role,name\n1,x,,X\n")
        self.write("dev_field.csv", "level,id,role,name\n1,x,c,\n")
        self.assertRegex(" | ".join(C.Checker().check(side)), r"role \(enum\): 1/x/X 'c'")

    def test_a_stale_field_row_is_an_error(self) -> None:
        side = self.write("dev.columns.csv", self.RULES)
        self.write("dev_generated.csv", "level,id,role,name\n1,x,a,X\n")
        self.write("dev_field.csv", "level,id,role,name\n1,gone,a,\n")
        self.assertRaisesRegex(
            C.DataError,
            r"field rows with no dev_generated.csv row: dev_field.csv line 2 \(1/gone\)",
            C.Checker().check,
            side,
        )

    def test_a_problem_names_the_file_and_line_of_its_row(self) -> None:
        side = self.write("dev.columns.csv", self.RULES.replace("name,field,x,,yes,level=,,", "name,field,x,,yes,,,"))
        self.write("dev_generated.csv", "level,id,role,name\n1,x,a,X\n")
        self.write("dev_field.csv", "level,id,role,name\n,,,\n,,,\n")
        found = " | ".join(C.Checker().check(side))
        self.assertIn("name is required: dev_field.csv line 2; dev_field.csv line 3", found)

    def test_refs_to_the_pair_read_the_merged_view(self) -> None:
        self.write("dev.columns.csv", self.RULES)
        self.write("dev_generated.csv", "level,id,role,name\n1,x,a,Old\n")
        self.write("dev_field.csv", "level,id,role,name\n1,x,,New\n")
        old, C.ROOT = C.ROOT, self.tmp
        try:
            self.passes("p,x,,,,dev.csv:name,\n", "p\nNew\n")
            self.fails("p,x,,,,dev.csv:name,\n", "p\nOld\n", r"'Old'")
        finally:
            C.ROOT = old


class Glob(Base):
    def test_finds_sidecars_and_skips_the_left_out_folders(self) -> None:
        for p in (
            "a/x.columns.csv",
            "a/b/y.columns.csv",
            "archive/z.columns.csv",
            "external/q.columns.csv",
            "reference/r.columns.csv",
            ".claude/w/s.columns.csv",
            "tools/cats/src-repo/u.columns.csv",
            "tools/v.columns.csv",
            "a/not_a_sidecar.csv",
        ):
            self.write(p, "column,description\n")
        self.write("ignored/i.columns.csv", "column,description\n")
        self.write(".gitignore", "ignored/\n")
        subprocess.run(["git", "init", "-q"], cwd=self.tmp, check=True)
        subprocess.run(["git", "add", "a/x.columns.csv"], cwd=self.tmp, check=True)  # tracked and untracked alike
        self.write("gone.columns.csv", "column,description\n")
        subprocess.run(["git", "add", "gone.columns.csv"], cwd=self.tmp, check=True)
        (self.tmp / "gone.columns.csv").unlink()  # deleted, not staged
        found = [p.relative_to(self.tmp).as_posix() for p in C.find_sidecars(self.tmp)]
        self.assertEqual(found, ["a/b/y.columns.csv", "a/x.columns.csv", "tools/v.columns.csv"])

    def test_git_failing_is_an_error(self) -> None:
        self.assertRaisesRegex(C.DataError, "git ls-files failed", C.find_sidecars, self.tmp)  # not a repo
        for script, why in (
            ("exit 1", "failed in .*: exit 1"),
            ("kill -9 $$", "failed in .*: exit -9"),
            (r"printf '\377.columns.csv\0'", "can't decode"),
        ):
            self.write("bin/git", f"#!/bin/sh\n{script}\n").chmod(0o755)
            with self.subTest(script), mock.patch.dict("os.environ", {"PATH": f"{self.tmp}/bin:/usr/bin:/bin"}):
                self.assertRaisesRegex(C.DataError, why, C.find_sidecars, self.tmp)
        with mock.patch.dict("os.environ", {"PATH": f"{self.tmp}/none"}):
            self.assertRaisesRegex(C.DataError, "could not run", C.find_sidecars, self.tmp)

    def test_main_reports_and_exits_1(self) -> None:
        side = self.write("t.columns.csv", HEAD + "a,x,int,,,,\n")
        self.write("t.csv", "a\nz\n")
        import io
        from contextlib import redirect_stderr, redirect_stdout

        err, out = io.StringIO(), io.StringIO()
        with redirect_stderr(err), redirect_stdout(out):
            self.assertEqual(C.main([str(side)]), 1)
        self.assertIn("is not an integer", err.getvalue())
        self.assertIn("0 of 1 sidecars pass", out.getvalue())


class Step(unittest.TestCase):
    def run_step(self, argv: list[str], data: int, schemas: int) -> tuple[int, mock.Mock]:
        fake = mock.Mock()
        fake.main.return_value = schemas
        with (
            mock.patch.object(C, "main", return_value=data),
            mock.patch.dict(sys.modules, {"check_json": fake}),
            mock.patch.object(sys, "argv", ["check_data.py", *argv]),
        ):
            return C.run_step(), fake.main

    def test_the_step_runs_the_json_schemas_even_when_the_sidecars_fail(self) -> None:
        for data, schemas, want in ((0, 0, 0), (1, 0, 1), (0, 2, 2), (1, 1, 1)):
            with self.subTest(data=data, schemas=schemas):
                rc, json_main = self.run_step([], data, schemas)
                self.assertEqual(rc, want)
                json_main.assert_called_once_with([])

    def test_named_sidecars_leave_the_json_schemas_out(self) -> None:
        rc, json_main = self.run_step(["x.columns.csv"], 0, 1)
        self.assertEqual(rc, 0)
        json_main.assert_not_called()


class TheRepo(unittest.TestCase):
    """The repo's sidecars are found, and the readers of the extended format still read them."""

    @staticmethod
    def hartlib_devices():
        from hartlib.layout import devices

        return devices

    def test_the_device_and_switch_sidecars_are_found(self) -> None:
        sidecars = C.find_sidecars()
        self.assertIn(self.hartlib_devices().Files.here().dictionary, sidecars)  # the device master's path is hartlib's
        self.assertIn(ROOT / "jmri/layouts/hart/data/switches.columns.csv", sidecars)

    def test_every_master_is_an_input_of_the_step(self) -> None:
        """A new sidecar's master must be drawn into data-schemas' inputs, or the map and the stamp miss it."""
        with mock.patch.object(sys, "path", list(sys.path)):
            hartlib.root.use("factory/pipeline")
            import manifest

        step = next(s for s in manifest.load() if s.name == "data-schemas")
        inputs = {e.path for e in step.inputs}
        for sidecar in C.find_sidecars():
            for master in C.master_files(sidecar):
                path = master.relative_to(ROOT).as_posix()
                self.assertIn(
                    path,
                    inputs,
                    f"{sidecar.relative_to(ROOT).as_posix()}: add "
                    f'{{ path = "{path}", label = "rules", side = "check" }} to data-schemas\' inputs '
                    "in factory/pipeline/checks.toml",
                )

    def test_hartlib_reads_the_device_dictionary(self) -> None:
        D = self.hartlib_devices()
        self.assertEqual(set(D.read_dictionary(D.Files.here().dictionary)), set(D.COLUMNS))
        with tempfile.TemporaryDirectory() as d:  # an empty one is its error, not a crash
            (Path(d) / "x.csv").write_text("", encoding="utf-8")
            self.assertRaisesRegex(
                D.DevicesError, "the header is column,file,description", D.read_dictionary, Path(d) / "x.csv"
            )

    def test_the_switch_dictionary_names_the_columns_in_order(self) -> None:
        with (ROOT / "jmri/layouts/hart/data/switches.columns.csv").open(newline="", encoding="utf-8") as fh:
            names = [r["column"] for r in csv.DictReader(fh)]
        with (ROOT / "jmri/layouts/hart/data/switches.csv").open(newline="", encoding="utf-8") as fh:
            self.assertEqual(names, next(csv.reader(fh)))

    def test_a_switch_area_is_an_lcos_node_area(self) -> None:
        """switches.csv's area refers to lcos_nodes.csv's: every area used is there, and one that is not fails."""
        data = ROOT / "jmri/layouts/hart/data"
        nodes = data / "schematic/lcos_nodes.csv"
        with nodes.open(newline="", encoding="utf-8") as fh:
            areas = {r["area"] for r in csv.DictReader(fh)}
        with (data / "switches.csv").open(newline="", encoding="utf-8") as fh:
            used = {r["area"] for r in csv.DictReader(fh) if r["area"]}
        self.assertLessEqual(used, areas)
        with tempfile.TemporaryDirectory() as d:
            side = Path(d) / "switches.columns.csv"
            side.write_bytes((data / "switches.columns.csv").read_bytes())
            text = (data / "switches.csv").read_text(encoding="utf-8")
            self.assertIn(",plan,West,", text)
            (Path(d) / "switches.csv").write_text(text.replace(",plan,West,", ",plan,Attic,", 1), encoding="utf-8")
            found = " | ".join(C.Checker().check(side))
        self.assertRegex(found, r"area names what is not in jmri/layouts/hart/data/schematic/lcos_nodes.csv:area")
        self.assertIn("Attic", found)

    def test_a_train_road_is_a_road_of_roads_csv(self) -> None:
        """trains.csv's road_name refers to roads.csv's road: every road used is there, and one that is not fails."""
        data = ROOT / "ops/hart-ops/data"
        with (data / "roads.csv").open(newline="", encoding="utf-8") as fh:
            roads = {r["road"] for r in csv.DictReader(fh)}
        with (data / "trains.csv").open(newline="", encoding="utf-8") as fh:
            used = {r["road_name"] for r in csv.DictReader(fh) if r["road_name"]}
        self.assertIn("HART", used)
        self.assertLessEqual(used, roads)
        with tempfile.TemporaryDirectory() as d:
            side = Path(d) / "trains.columns.csv"
            side.write_bytes((data / "trains.columns.csv").read_bytes())
            text = (data / "trains.csv").read_text(encoding="utf-8")
            self.assertIn(",HART,", text)
            (Path(d) / "trains.csv").write_text(text.replace(",HART,", ",NOSUCHROAD,", 1), encoding="utf-8")
            found = " | ".join(C.Checker().check(side))
        self.assertRegex(found, r"road_name names what is not in ops/hart-ops/data/roads.csv:road")
        self.assertIn("NOSUCHROAD", found)


if __name__ == "__main__":
    unittest.main()
