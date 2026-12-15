"""jmri/build/schematic/publish_draft.py: the --check stamp and the revision base (wiki/projects/code-sweep.md)."""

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

hartlib.root.use("factory/audit/tests")
import publish_draft_case  # noqa: E402
from publish_draft_case import PD, REAL_HARTLIB, REAL_STAMP_FILE, ROOT, page_prefs  # noqa: E402

setUpModule = publish_draft_case.setUpModule


class CheckStamp(unittest.TestCase):
    """--check skips the drawing when its inputs match the last pass (the stamp), and draws on any change to the
    plugin, the hartlib code that builds its view, a layer file, a graph, the published SVG or a station sheet, and
    when the stamp is missing or unreadable."""

    def setUp(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp))
        self.plugin, data, out = tmp / "plugin", tmp / "data", tmp / "ops"
        self.hartlib = tmp / "hartlib_src"
        for d in (self.plugin / "schematic", data / "inputs", out / "stations", self.hartlib / "hartlib/layout"):
            d.mkdir(parents=True)
        (self.plugin / "schematic/sheet.py").write_text("SOLVE = 1\n")
        (self.plugin / "schematic/__pycache__").mkdir()
        (self.hartlib / "hartlib/layout/track_names.py").write_text("RULE = 1\n")
        (data / "preferences.json").write_text("{}\n")
        (data / "inputs/staging.json").write_text("{}\n")
        (out / "schematic-system-draft.svg").write_text("<svg/>")
        (out / "stations/barn.svg").write_text("<svg>barn</svg>")
        self.data, self.out, self.stamp = data, out, tmp / "cache/publish_draft.check"
        self.drawn = 0

        def draw():
            self.drawn += 1
            return "<svg/>"

        for name, value in (
            ("plugin", lambda: self.plugin),
            ("DATA", data),
            ("OUT", out),
            ("HARTLIB", self.hartlib),
            ("STATIONS", out / "stations"),
            ("stamp_file", lambda: self.stamp),
            ("draw", draw),
            ("draw_stations", lambda: {"barn.svg": "<svg>barn</svg>"}),
        ):
            patcher = mock.patch.object(PD, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def check(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return PD.compare_drawing()

    def test_a_pass_records_and_the_same_inputs_draw_nothing(self) -> None:
        self.assertEqual(self.check(), (True, []))
        self.assertEqual(self.drawn, 1)
        self.assertTrue(self.stamp.exists())
        self.assertEqual(self.check(), (True, []))
        self.assertEqual(self.drawn, 1)

    def test_the_hartlib_hashed_is_the_one_imported(self) -> None:
        self.assertEqual(REAL_HARTLIB, ROOT / "tools/hartlib/src")
        self.assertTrue((REAL_HARTLIB / "hartlib/layout/layer_files.py").is_file())

    def test_python_caches_are_not_inputs(self) -> None:
        self.check()
        (self.plugin / "schematic/__pycache__/sheet.cpython-313.pyc").write_bytes(b"\0")
        self.check()
        self.assertEqual(self.drawn, 1)

    def test_a_name_the_view_resolves_differently_draws_again(self) -> None:
        # preferences.json names tracks by block ID (naming-layers step 5b); a generated name comes from
        # devices_generated.csv, which is not hashed whole, so the merged view the plugin reads is
        name = ["Brick-Plane"]
        with mock.patch.object(PD.layer_files, "merged", side_effect=lambda data, kind: {"turnbacks": list(name)}):
            self.check()
            self.check()
            self.assertEqual(self.drawn, 1)
            name[0] = "Brick West"
            self.check()
        self.assertEqual(self.drawn, 2)

    def test_any_input_change_draws_again(self) -> None:
        for change in (
            lambda: (self.plugin / "schematic/sheet.py").write_text("SOLVE = 2\n"),
            lambda: (self.plugin / "schematic/new.py").write_text(""),
            lambda: (self.hartlib / "hartlib/layout/track_names.py").write_text("RULE = 2\n"),
            lambda: (self.hartlib / "hartlib/new.py").write_text(""),
            lambda: (self.data / "preferences.json").write_text('{"x": 1}\n'),
            lambda: (self.data / "inputs/staging.json").write_text('{"x": 1}\n'),
            lambda: (self.out / "stations/barn.svg").write_text("<svg>barn</svg>\n"),
            lambda: (self.out / "schematic-system-draft.svg").write_text("<svg/>\n"),
        ):
            self.check()
            drawn = self.drawn
            change()
            self.check()
            self.assertEqual(self.drawn, drawn + 1)

    def test_a_failed_check_records_nothing(self) -> None:
        (self.out / "schematic-system-draft.svg").write_text("<svg>old</svg>")
        self.assertEqual(self.check(), (False, []))
        self.assertFalse(self.stamp.exists())
        self.assertEqual(self.check(), (False, []))
        self.assertEqual(self.drawn, 2)

    def test_a_station_difference_records_nothing(self) -> None:
        (self.out / "stations/barn.svg").write_text("<svg>old</svg>")
        self.assertEqual(self.check(), (True, ["barn.svg"]))
        self.assertFalse(self.stamp.exists())

    def test_a_missing_or_unreadable_stamp_draws(self) -> None:
        self.check()
        self.stamp.unlink()
        self.check()
        self.assertEqual(self.drawn, 2)
        self.stamp.write_text("not a digest\n")
        self.check()
        self.assertEqual(self.drawn, 3)
        self.stamp.unlink()
        self.stamp.mkdir()  # an OSError other than a missing file
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.check()
        self.assertEqual(self.drawn, 4)
        self.assertIn("drawing to compare", err.getvalue())

    def test_checkouts_taking_turns_keep_their_digests(self) -> None:
        layer = self.data / "preferences.json"
        for text in ("{}\n", '{"b": 1}\n', "{}\n", '{"b": 1}\n'):  # two checkouts' inputs, in turn
            layer.write_text(text)
            self.check()
        self.assertEqual(self.drawn, 2)
        for n in range(PD.STAMP_KEEP + 2):
            layer.write_text(f'{{"n": {n}}}\n')
            self.check()
        self.assertEqual(len(PD.read_stamp(self.stamp)), PD.STAMP_KEEP)

    def test_a_file_that_cannot_be_read_draws_and_records_nothing(self) -> None:
        with (
            mock.patch.object(PD, "check_digest", side_effect=FileNotFoundError("gone")),
            contextlib.redirect_stderr(io.StringIO()) as err,
        ):
            self.assertEqual(self.check(), (True, []))
        self.assertEqual(self.drawn, 1)
        self.assertFalse(self.stamp.exists())
        self.assertIn("drawing to compare", err.getvalue())

    def test_another_python_on_path_draws_again(self) -> None:
        self.check()
        with mock.patch.object(PD.shutil, "which", return_value="/no/such/python3"):
            self.check()
        self.assertEqual(self.drawn, 2)
        with mock.patch.dict(os.environ, {"PYTHONPATH": "/elsewhere"}):
            self.check()
        self.assertEqual(self.drawn, 3)

    def test_an_edit_during_the_drawing_records_nothing(self) -> None:
        def edit_then_draw():
            self.drawn += 1
            (self.data / "preferences.json").write_text('{"edited": 1}\n')
            return "<svg/>"

        with mock.patch.object(PD, "draw", edit_then_draw):
            self.assertEqual(self.check(), (True, []))
        self.assertFalse(self.stamp.exists())

    def test_the_cache_off_turns_the_stamp_off(self) -> None:
        with mock.patch.dict(os.environ, {"SCHEMATIC_CACHE": ""}):
            self.assertIsNone(REAL_STAMP_FILE())
        with mock.patch.dict(os.environ, {"SCHEMATIC_CACHE": str(self.stamp.parent)}):
            self.assertEqual(REAL_STAMP_FILE(), self.stamp)

    def test_check_reports_a_hit_as_current(self) -> None:
        self.check()
        with (
            mock.patch.object(PD.map_revision, "drift", return_value=[]),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(PD.main(["--check"]), 0)
        self.assertEqual(self.drawn, 1)
        self.assertIn("not drawn again", out.getvalue())
        self.assertIn("published draft is current", out.getvalue())


class MainBase(unittest.TestCase):
    """Publishing counts the revision from where the branch left main; when git cannot find that commit it stops,
    not compares with HEAD (where a committed drawing change equals itself and gets no new revision)."""

    def setUp(self) -> None:
        PD.main_base.cache_clear()  # main_base answers once per run; each test is its own run
        self.addCleanup(PD.main_base.cache_clear)

    @staticmethod
    def git(
        merge_base,
        calls,
        has_main=True,
        shallow=False,
        listed=(0, "docs/ops/x.svg\n", ""),
        show=(0, "text on main", ""),
    ):
        """A git that answers merge-base, the two rev-parse questions asked after a failure, ls-tree and show."""

        def run(cmd, **kwargs):
            calls.append(cmd[3:])  # past git -C <repo>
            answer = {
                "merge-base": merge_base,
                "ls-tree": listed,
                "show": show,
                "rev-parse": (0, "true\n" if shallow else "false\n", "")
                if "--is-shallow-repository" in cmd
                else (0 if has_main else 1, "", ""),
            }[cmd[3]]
            return mock.Mock(returncode=answer[0], stdout=answer[1], stderr=answer[2])

        return run

    def test_the_file_is_read_at_the_merge_base(self) -> None:
        calls = []
        with mock.patch.object(PD.subprocess, "run", self.git((0, "abc123\n", ""), calls)):
            self.assertEqual(PD.on_main(PD.REPO / "docs/ops/x.svg"), "text on main")
        self.assertEqual(
            calls,
            [
                ["merge-base", "HEAD", "origin/main"],
                ["ls-tree", "--name-only", "abc123", "--", "docs/ops/x.svg"],
                ["show", "abc123:docs/ops/x.svg"],
            ],
        )

    def test_the_merge_base_is_asked_once(self) -> None:
        calls = []
        with mock.patch.object(PD.subprocess, "run", self.git((0, "abc123\n", ""), calls)):
            PD.main_base()
            for name in ("x.svg", "y.svg", "z.json"):
                PD.on_main(PD.REPO / "docs/ops" / name)
        self.assertEqual([c[0] for c in calls].count("merge-base"), 1)
        self.assertEqual(
            [c[1] for c in calls if c[0] == "show"],
            ["abc123:docs/ops/x.svg", "abc123:docs/ops/y.svg", "abc123:docs/ops/z.json"],
        )

    def test_a_file_not_on_main_is_none(self) -> None:
        calls = []
        with mock.patch.object(PD.subprocess, "run", self.git((0, "abc123\n", ""), calls, listed=(0, "", ""))):
            self.assertIsNone(PD.on_main(PD.REPO / "docs/ops/new.svg"))
        self.assertNotIn("show", [c[0] for c in calls])

    def test_a_git_failure_reading_the_file_stops(self) -> None:
        # read as "not on main", a failed read would count the revision from nothing (or skip the change)
        failures = {
            "ls-tree fails": {"listed": (128, "", "fatal: bad object abc123")},
            "show fails": {"show": (128, "", "fatal: unable to read 0123abcd")},
            "show fails silently": {"show": (1, "", "")},
        }
        for name, answers in failures.items():
            PD.main_base.cache_clear()
            with (
                self.subTest(name),
                mock.patch.object(PD.subprocess, "run", self.git((0, "abc123\n", ""), [], **answers)),
                self.assertRaises(PD.PublishError) as stop,
            ):
                PD.on_main(PD.REPO / "docs/ops/x.svg")
            message = str(stop.exception)
            self.assertIn("git could not read docs/ops/x.svg at abc123", message)
            self.assertIn(next(iter(answers.values()))[2] or "exit 1", message)
            self.assertIn("`python3 jmri/build/schematic/publish_draft.py` again", message)

    def test_a_failed_merge_base_stops_and_names_the_fix(self) -> None:
        failures = {
            "no origin/main": (
                (128, "", "fatal: Not a valid object name origin/main"),
                {"has_main": False},
                "`git fetch origin main:refs/remotes/origin/main`",
            ),
            "shallow clone, no common commit": ((1, "", ""), {"shallow": True}, "`git fetch --unshallow origin`"),
            "unrelated history": ((1, "", ""), {}, "`make wt TOPIC=<topic>`"),
            "empty answer": ((0, "\n", ""), {}, "`make wt TOPIC=<topic>`"),
        }
        for name, (result, state, fix) in failures.items():
            calls = []
            PD.main_base.cache_clear()
            with (
                self.subTest(name),
                mock.patch.object(PD.subprocess, "run", self.git(result, calls, **state)),
                self.assertRaises(PD.PublishError) as stop,
            ):
                PD.on_main(PD.REPO / "docs/ops/x.svg")
            message = str(stop.exception)
            self.assertIn("`git merge-base HEAD origin/main` failed", message)
            self.assertIn(fix, message)  # the step that fits this failure
            self.assertEqual(message.count("run `git fetch"), 1 if "fetch" in fix else 0)
            self.assertIn("then run `python3 jmri/build/schematic/publish_draft.py` again", message)
            self.assertIn("nothing written", message)
            self.assertEqual({c[0] for c in calls}, {"merge-base", "rev-parse"})  # never falls back to HEAD
            self.assertIn(result[2] or f"exit {result[0]}", message)  # git's own reason, when it gave one

    def test_publishing_stops_before_any_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            prefs = page_prefs(Path(tmp), {"date": "2026-11-14", "revision": 1})
            before = {p: p.read_text() for p in (prefs.path,)}
            wrote = AssertionError("wrote")
            with (
                mock.patch.object(PD.subprocess, "run", self.git((1, "", ""), [], shallow=True)),
                mock.patch.object(PD, "page_prefs", return_value=prefs),
                mock.patch.object(PD.map_revision, "planned"),
                mock.patch.object(PD, "write_station_map_pages", side_effect=wrote),
                mock.patch.object(PD, "draw", side_effect=AssertionError("drew")),
                mock.patch.object(PD, "draw_stations", side_effect=AssertionError("drew")),
                mock.patch.object(PD, "write_stations", side_effect=wrote),
                mock.patch.object(PD, "set_fields", side_effect=wrote),
                mock.patch.object(PD, "pdf", side_effect=wrote),
                self.assertRaisesRegex(SystemExit, "git fetch --unshallow origin"),
            ):
                PD.main([])
            self.assertEqual({p: p.read_text() for p in (prefs.path,)}, before)

    def test_check_never_asks_for_the_merge_base(self) -> None:
        # CI checks out one commit with no origin/main (actions/checkout's default depth), and runs --check
        with (
            mock.patch.object(PD, "main_base", side_effect=AssertionError("asked")),
            mock.patch.object(PD, "_git", side_effect=AssertionError("ran git")),
            mock.patch.object(PD, "draw", return_value="<svg/>"),
            mock.patch.object(PD, "draw_stations", return_value={}),
            mock.patch.object(PD, "stations_differ", return_value=[]),
            mock.patch.object(PD.map_revision, "drift", return_value=[]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertIn(PD.main(["--check"]), (0, 1))

    def test_preview_never_asks_for_the_merge_base(self) -> None:
        # a preview shows the drawing as it stands: it compares nothing with main, so it runs without origin/main
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(PD, "main_base", side_effect=AssertionError("asked")),
            mock.patch.object(PD, "_git", side_effect=AssertionError("ran git")),
            mock.patch.object(PD, "on_main", side_effect=AssertionError("read main")),
            mock.patch.object(PD, "draw", return_value="<svg/>"),
            mock.patch.object(PD, "draw_stations", return_value={"a.svg": "<svg>a</svg>"}),
            mock.patch.object(PD, "pdf"),
            mock.patch.object(PD, "set_fields", side_effect=AssertionError("wrote")),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            folder = Path(tmp).resolve() / "out"
            self.assertEqual(PD.main(["--preview", str(folder)]), 0)
            self.assertEqual((folder / "schematic-system-draft.svg").read_text(), "<svg/>")
            self.assertEqual(sorted(p.name for p in (folder / "stations").iterdir()), ["a.svg"])


if __name__ == "__main__":
    unittest.main()
