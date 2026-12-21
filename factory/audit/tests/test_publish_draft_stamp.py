"""jmri/build/schematic/publish_draft.py: drawing fingerprint, station jobs, revision base (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import publish_draft_case  # noqa: E402
from publish_draft_case import PD, REAL_READ_FINGERPRINT, REAL_WRITE_FINGERPRINT, ROOT, page_prefs  # noqa: E402

setUpModule = publish_draft_case.setUpModule
PLUGIN = ROOT / "external/model-railroad-skills/plugins/schematic-maps"


class CommittedFingerprint(unittest.TestCase):
    def setUp(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp))
        data, out = tmp / "data", tmp / "ops"
        for d in (data / "inputs", out / "stations"):
            d.mkdir(parents=True)
        for g, _ in PD.INPUTS:
            (data / "inputs" / g).write_text("{}\n")
        for name in ("plan_overrides.json", "preferences.json", "signals.json"):
            (data / name).write_text("{}\n")
        (data / "masts.csv").write_text("a\n")
        (out / "schematic-system-draft.svg").write_text("<svg/>")
        (out / "stations/barn.svg").write_text("<svg>barn</svg>")
        (tmp / "publish_draft.py").write_text('INPUTS = [("staging.json", "staging"), ("main.json", "main_upper")]\n')
        self.data, self.out, self.script = data, out, tmp / "publish_draft.py"
        self.commit: list[str | None] = ["abc123"]
        self.drawn = 0

        def draw():
            self.drawn += 1
            return "<svg/>"

        for name, value in (
            ("plugin", lambda: tmp),
            ("pinned_commit", lambda: self.commit[0]),
            ("DATA", data),
            ("GRAPHS", data / "inputs"),
            ("OUT", out),
            ("STATIONS", out / "stations"),
            ("FINGERPRINT", out / "schematic-system-draft.fingerprint.json"),
            ("SCRIPT", tmp / "publish_draft.py"),
            ("read_fingerprint", REAL_READ_FINGERPRINT),
            ("write_fingerprint", REAL_WRITE_FINGERPRINT),
            ("REPO", tmp),
            ("draw", draw),
            ("draw_stations", lambda: {"barn.svg": "<svg>barn</svg>"}),
        ):
            patcher = mock.patch.object(PD, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(PD.layer_files, "view", lambda d: Path(d))
        patcher.start()
        self.addCleanup(patcher.stop)

    def check(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            result = PD.compare_drawing()
        self.printed = out.getvalue()
        return result

    def publish(self):
        with contextlib.redirect_stdout(io.StringIO()):
            PD.write_fingerprint()

    def test_no_committed_fingerprint_draws_and_check_writes_none(self) -> None:
        self.assertEqual(self.check(), (True, []))
        self.assertEqual(self.drawn, 1)
        self.assertFalse(PD.FINGERPRINT.exists())

    def test_the_committed_fingerprint_skips_the_drawing(self) -> None:
        self.publish()
        self.assertEqual(self.check(), (True, []))
        self.assertEqual(self.drawn, 0)
        self.assertIn("not drawn again", self.printed)

    def test_any_input_or_sheet_change_draws_again(self) -> None:
        for change in (
            lambda: self.commit.__setitem__(0, "def456"),
            lambda: (self.data / "inputs/main.json").write_text('{"x": 1}\n'),
            lambda: (self.data / "inputs/staging.json").write_text('{"x": 1}\n'),
            lambda: (self.data / "plan_overrides.json").write_text('{"x": 1}\n'),
            lambda: (self.data / "preferences.json").write_text('{"x": 1}\n'),
            lambda: (self.data / "signals.json").write_text('{"x": 1}\n'),
            lambda: (self.data / "hints.json").write_text("{}\n"),
            lambda: (self.data / "staging.preferences.json").write_text("{}\n"),
            lambda: (self.data / "sheet.preferences.json").write_text("{}\n"),
            lambda: (self.out / "stations/barn.svg").write_text("<svg>barn</svg>\n"),
            lambda: (self.out / "stations/new.svg").write_text("<svg/>"),
            lambda: (self.out / "schematic-system-draft.svg").write_text("<svg/>\n"),
        ):
            self.publish()
            drawn = self.drawn
            change()
            self.check()
            self.assertEqual(self.drawn, drawn + 1)

    def test_a_change_to_the_script_draws_again(self) -> None:
        self.publish()
        self.script.write_text('INPUTS = [("main.json", "main_upper"), ("staging.json", "staging")]\n')
        self.check()
        self.assertEqual(self.drawn, 1)

    def test_the_script_is_read_with_crlf_as_lf(self) -> None:
        self.publish()
        self.script.write_bytes(self.script.read_bytes().replace(b"\n", b"\r\n"))
        self.check()
        self.assertEqual(self.drawn, 0)

    def test_files_the_plugin_does_not_read_are_not_inputs(self) -> None:
        self.publish()
        (self.data / "masts.csv").write_text("b\n")
        (self.data / "approved_le_panel.sha256").write_text("x\n")
        self.check()
        self.assertEqual(self.drawn, 0)

    def test_the_fingerprint_holds_no_machine_detail(self) -> None:
        before = PD.fingerprint("abc123")
        with (
            mock.patch.object(PD.sys, "version", "2.7.0"),
            mock.patch.object(PD.shutil, "which", return_value="/elsewhere/python3"),
            mock.patch.dict(os.environ, {"PYTHONPATH": "/elsewhere"}),
        ):
            self.assertEqual(PD.fingerprint("abc123"), before)
        (self.data / "signals.json").write_bytes(b"{\r\n}\r\n")
        lf = PD.fingerprint("abc123")
        (self.data / "signals.json").write_bytes(b"{\n}\n")
        self.assertEqual(PD.fingerprint("abc123"), lf)

    def test_another_plugin_has_no_fingerprint(self) -> None:
        self.assertIsNone(PD.fingerprint(None))
        self.commit[0] = None
        with contextlib.redirect_stdout(io.StringIO()) as out:
            PD.write_fingerprint()
        self.assertFalse(PD.FINGERPRINT.exists())
        self.assertIn("not written", out.getvalue())

    def test_a_pass_with_inputs_changed_says_to_republish(self) -> None:
        self.publish()
        (self.data / "signals.json").write_text('{"x": 1}\n')
        self.assertEqual(self.check(), (True, []))
        self.assertIn("is behind (signals.json)", self.printed)
        self.assertIn(PD.REPUBLISH, self.printed)

    def test_a_failure_names_the_inputs_the_sheet_its_lines_and_the_commands(self) -> None:
        self.publish()
        (self.data / "preferences.json").write_text('{"x": 1}\n')
        with mock.patch.object(PD, "draw_stations", lambda: {"barn.svg": "<svg>barn, new</svg>"}):
            self.assertEqual(self.check(), (True, ["barn.svg"]))
        self.assertIn("inputs changed since the committed fingerprint: preferences.json", self.printed)
        self.assertIn("ops/stations/barn.svg differs from the drawing:", self.printed)
        self.assertIn("  -<svg>barn</svg>", self.printed)
        self.assertIn("  +<svg>barn, new</svg>", self.printed)
        self.assertIn(f"to republish: {PD.REPUBLISH}", self.printed)
        self.assertIn(PD.PREVIEW, self.printed)

    def test_a_failure_with_no_fingerprint_says_so(self) -> None:
        (self.out / "schematic-system-draft.svg").write_text("<svg>old</svg>")
        self.assertEqual(self.check(), (False, []))
        self.assertIn("no committed fingerprint", self.printed)
        self.assertIn("ops/schematic-system-draft.svg differs", self.printed)

    def test_an_unreadable_fingerprint_draws(self) -> None:
        PD.FINGERPRINT.write_text("not json")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.check()
        self.assertEqual(self.drawn, 1)
        self.assertIn("drawing to compare", err.getvalue())

    def test_a_publish_rewrites_only_a_changed_fingerprint(self) -> None:
        self.publish()
        stamp = PD.FINGERPRINT.stat().st_mtime_ns
        text = PD.FINGERPRINT.read_text()
        self.publish()
        self.assertEqual(PD.FINGERPRINT.stat().st_mtime_ns, stamp)
        self.assertEqual(json.loads(text)["inputs"]["plugin"], "abc123")

    def test_check_reports_a_hit_as_current(self) -> None:
        self.publish()
        with (
            mock.patch.object(PD.map_revision, "drift", return_value=[]),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(PD.main(["--check"]), 0)
        self.assertEqual(self.drawn, 0)
        self.assertIn("published draft is current", out.getvalue())


class PluginReads(unittest.TestCase):
    def test_the_layer_kinds_and_read_files_are_the_plugins(self) -> None:
        if not (PLUGIN / "schematic/layers.py").is_file():
            self.skipTest("plugin submodule not checked out")
        hartlib.root.use(PLUGIN.relative_to(ROOT).as_posix())
        layers, cache = importlib.import_module("schematic.layers"), importlib.import_module("schematic.cache")
        self.assertEqual(tuple(layers.LAYER_KINDS), PD.LAYER_KINDS)
        read = {p.name for p in cache.read_files([(g, n) for g, n in PD.INPUTS], "/d")}
        self.assertLessEqual(read, set(PD.view_files()))
        self.assertLessEqual({layers.combined_path(k, "/d").name for k in layers.LAYER_KINDS}, set(PD.view_files()))

    def test_another_plugin_has_no_pinned_commit(self) -> None:
        with mock.patch.dict(os.environ, {"SCHEMATIC_PLUGIN": "/trial"}):
            self.assertIsNone(PD.pinned_commit())

    def run_git(self, porcelain: str):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp))
        (tmp / "external/model-railroad-skills/.git").mkdir(parents=True)

        def run(cmd, **kwargs):
            out = porcelain if "status" in cmd else "160000 abc123 0\texternal/model-railroad-skills\n"
            return mock.Mock(returncode=0, stdout=out)

        with (
            mock.patch.dict(os.environ, {"SCHEMATIC_PLUGIN": ""}),
            mock.patch.object(PD, "REPO", tmp),
            mock.patch.object(PD.subprocess, "run", side_effect=run),
        ):
            return PD.pinned_commit()

    def test_uncommitted_plugin_edits_have_no_pinned_commit(self) -> None:
        self.assertIsNone(self.run_git(" M plugins/schematic-maps/schematic/layers.py\n"))

    def test_a_clean_plugin_has_its_pinned_commit(self) -> None:
        self.assertEqual(self.run_git(""), "abc123")


class StationJobs(unittest.TestCase):
    def jobs(self, sections):
        with mock.patch.object(PD.layer_files, "merged", return_value=sections):
            return PD.station_jobs()

    def test_each_level_alone_the_rest_together(self) -> None:
        sections = {
            "_sections": True,
            "staging": {"detail_sheets": {"Barn": [1], "Princess": [2], "Staging level": [3]}},
            "main_upper": {"detail_sheets": {"Main level": [4], "Upper level": [5]}},
        }
        self.assertEqual(
            self.jobs(sections), [["Staging level"], ["Main level"], ["Upper level"], ["Barn", "Princess"]]
        )

    def test_no_named_sheets_is_one_run_of_all(self) -> None:
        self.assertEqual(self.jobs({"_sections": True, "staging": {}}), [[]])
        with mock.patch.object(PD.layer_files, "merged", side_effect=ValueError("bad")):
            self.assertEqual(PD.station_jobs(), [[]])

    def test_only_levels_or_only_stations(self) -> None:
        self.assertEqual(self.jobs({"s": {"detail_sheets": {"A level": [1]}}}), [["A level"]])
        self.assertEqual(self.jobs({"s": {"detail_sheets": {"A": [1], "B": [2]}}}), [["A", "B"]])

    def test_the_runs_are_merged_and_a_failure_stops(self) -> None:
        calls: list[list[str]] = []

        def run(cmd, **kwargs):
            calls.append(cmd)
            folder = Path(cmd[2])
            folder.mkdir(parents=True, exist_ok=True)
            names = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--station"]
            for n in names:
                (folder / f"{n.lower().replace(' ', '-')}.svg").write_text(f"<svg>{n}</svg>")
            return mock.Mock(returncode=0, stdout=f"{names}\n", stderr="")

        with (
            mock.patch.object(PD, "plugin", return_value=Path("/p")),
            mock.patch.object(PD.layer_files, "view", return_value=Path("/v")),
            mock.patch.object(PD, "station_jobs", return_value=[["Main level"], ["Barn", "East End"]]),
            mock.patch.object(PD.subprocess, "run", run),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            sheets = PD.draw_stations()
            self.assertEqual(list(sheets), ["barn.svg", "east-end.svg", "main-level.svg"])
            self.assertEqual(sheets["main-level.svg"], "<svg>Main level</svg>")
            self.assertEqual(len(calls), 2)
            self.assertTrue(all(c[1] == "detail" and c[4] == "/v" for c in calls))
            fail = mock.Mock(returncode=3, stdout="", stderr="boom\n")
            with mock.patch.object(PD.subprocess, "run", return_value=fail), self.assertRaises(PD.DrawFailed):
                PD.draw_stations()


class MainBase(unittest.TestCase):
    """Publishing counts the revision from where the branch left main; when git cannot find that commit it stops,
    not compares with HEAD (where a committed drawing change equals itself and gets no new revision)."""

    def setUp(self) -> None:
        self.reset()
        self.addCleanup(self.reset)

    @staticmethod
    def reset() -> None:
        """main_base and the files read from main are kept for one run; each test is its own run."""
        PD.main_base.cache_clear()
        PD._MAIN_BLOBS.clear()
        PD._MAIN_FOLDERS.clear()

    @staticmethod
    def git(
        merge_base,
        calls,
        has_main=True,
        shallow=False,
        listed=(0, "docs/ops/x.svg\0", ""),
        blobs=None,
        cat=None,
        show=(0, "text on main", ""),
    ):
        """A git that answers merge-base, the two rev-parse questions asked after a failure, ls-tree, cat-file --batch
        (from blobs, path -> text; cat overrides the whole answer) and show. Bytes unless the caller asks for text."""
        blobs = {"docs/ops/x.svg": "text on main"} if blobs is None else blobs

        def quoted(name: str) -> str:
            return "".join(c if c.isascii() else "".join(f"\\{b:03o}" for b in c.encode()) for c in name)

        def batch(data: bytes) -> bytes:
            out = b""
            for line in data.decode().splitlines():
                path = line.split(":", 1)[1]
                if path in blobs:
                    body = blobs[path].encode()
                    out += f"{'0' * 40} blob {len(body)}\n".encode() + body + b"\n"
                else:
                    out += f"{line} missing\n".encode()
            return out

        def run(cmd, **kwargs):
            calls.append(cmd[3:])  # past git -C <repo>
            if cmd[3] == "cat-file":
                answer = cat or (0, batch(kwargs["input"]), "")
            else:
                answer = {
                    "merge-base": merge_base,
                    "ls-tree": listed,
                    "show": show,
                    "rev-parse": (0, "true\n" if shallow else "false\n", "")
                    if "--is-shallow-repository" in cmd
                    else (0 if has_main else 1, "", ""),
                }[cmd[3]]
            code, out, err = answer
            if cmd[3] == "ls-tree" and "-z" not in cmd:  # git C-quotes a non-ASCII name and ends lines with \n
                names = [n for n in out.split("\0") if n]
                out = "".join((n if n.isascii() else f'"{quoted(n)}"') + "\n" for n in names)
            if not kwargs.get("text"):
                out = out if isinstance(out, bytes) else out.encode()
                err = err.encode()
            return mock.Mock(returncode=code, stdout=out, stderr=err)

        return run

    def test_the_file_is_read_at_the_merge_base(self) -> None:
        calls: list[list[str]] = []
        with mock.patch.object(PD.subprocess, "run", self.git((0, "abc123\n", ""), calls)):
            self.assertEqual(PD.on_main(PD.REPO / "docs/ops/x.svg"), "text on main")
        self.assertEqual(
            calls,
            [
                ["merge-base", "HEAD", "origin/main"],
                ["ls-tree", "-z", "--name-only", "abc123", "--", "docs/ops/"],
                ["cat-file", "--batch"],
            ],
        )

    def test_the_merge_base_is_asked_once(self) -> None:
        calls: list[list[str]] = []
        listed = (0, "docs/ops/x.svg\0docs/ops/y.svg\0docs/ops/z.json\0", "")
        blobs = {"docs/ops/x.svg": "x", "docs/ops/y.svg": "y", "docs/ops/z.json": "z"}
        with mock.patch.object(PD.subprocess, "run", self.git((0, "abc123\n", ""), calls, listed=listed, blobs=blobs)):
            PD.main_base()
            got = [PD.on_main(PD.REPO / "docs/ops" / name) for name in ("x.svg", "y.svg", "z.json")]
        self.assertEqual(got, ["x", "y", "z"])
        self.assertEqual([c[0] for c in calls].count("merge-base"), 1)
        self.assertEqual([c[0] for c in calls].count("ls-tree"), 2)  # one for .svg, one for .json
        self.assertNotIn("show", [c[0] for c in calls])

    def test_a_name_git_would_quote_is_read(self) -> None:
        name = "docs/ops/caf\u00e9 sheet.svg"
        listed = (0, f"{name}\0", "")
        with mock.patch.object(
            PD.subprocess, "run", self.git((0, "abc123\n", ""), [], listed=listed, blobs={name: "accented"})
        ):
            self.assertEqual(PD.on_main(PD.REPO / name), "accented")

    def test_a_file_not_on_main_is_none(self) -> None:
        calls: list[list[str]] = []
        with mock.patch.object(PD.subprocess, "run", self.git((0, "abc123\n", ""), calls, listed=(0, "", ""))):
            self.assertIsNone(PD.on_main(PD.REPO / "docs/ops/new.svg"))
        self.assertNotIn("show", [c[0] for c in calls])
        self.assertNotIn("cat-file", [c[0] for c in calls])

    def test_a_git_failure_reading_the_file_stops(self) -> None:
        # read as "not on main", a failed read would count the revision from nothing (or skip the change);
        # a failed cat-file falls back to reading the file alone, so show runs
        cat_fails = (128, b"", "fatal: cat-file")
        failures: dict[str, tuple[dict[str, Any], str]] = {
            "ls-tree fails": ({"listed": (128, "", "fatal: bad object abc123")}, "fatal: bad object abc123"),
            "show fails": ({"cat": cat_fails, "show": (128, "", "fatal: unable to read 0123abcd")}, "0123abcd"),
            "show fails silently": ({"cat": cat_fails, "show": (1, "", "")}, "exit 1"),
        }
        for name, (answers, reason) in failures.items():
            self.reset()
            with self.subTest(name):
                with (
                    mock.patch.object(PD.subprocess, "run", self.git((0, "abc123\n", ""), [], **answers)),
                    self.assertRaises(PD.PublishError) as stop,
                ):
                    PD.on_main(PD.REPO / "docs/ops/x.svg")
                message = str(stop.exception)
                self.assertIn("git could not read docs/ops/x.svg at abc123", message)
                self.assertIn(reason, message)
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
            calls: list[list[str]] = []
            self.reset()
            with self.subTest(name):
                with (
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
