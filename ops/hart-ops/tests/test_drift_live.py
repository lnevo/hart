"""Tests of make drift LIVE=1 with a fake Pi and a fake STS: no network, no host (ops/hart-ops/docs/drift.md)."""

import functools
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from typing import NoReturn
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/card_pipeline")

import drift  # noqa: E402
from drift_kinds import live, registry  # noqa: E402
from drift_kinds.core import HART_ROOT, REDIRECTS, Side, copy_path  # noqa: E402
from drift_kinds.sts import STS_SNAPSHOT, sts_sides  # noqa: E402

HOST = "fakepi.invalid"
USERFILES = "/home/fake/JMRI_UserFiles"
WHEN = "2026-12-08T15:00:00Z"
OPERATIONS = HART_ROOT / "jmri/layouts/hart/operations"
REPO_FILES = {
    f"{USERFILES}/operations/{name}": OPERATIONS / name
    for name in (
        "OperationsEngineRoster.xml",
        "OperationsCarRoster.xml",
        "OperationsTrainRoster.xml",
        "OperationsLocationRoster.xml",
    )
} | {f"{USERFILES}/roster.xml": HART_ROOT / "jmri/layouts/hart/roster/roster.xml"}
NOT_FETCHED = "ssh: connect to host fakepi.invalid port 22: Operation timed out"


class FakePi:
    def __init__(self, files: dict[str, Path] | None = None, error: str = "") -> None:
        self.files = REPO_FILES if files is None else files
        self.error = error
        self.calls: list[tuple[str, list[str], Path]] = []

    def __call__(self, host: str, remote: list[str], dest: Path) -> str:
        self.calls.append((host, remote, dest))
        for path in remote:
            if path in self.files:
                shutil.copyfile(self.files[path], dest / Path(path).name)
        return self.error


class FakeSts:
    def __init__(self, source: Path | None = STS_SNAPSHOT, error: str = "") -> None:
        self.source = source
        self.error = error
        self.calls: list[Path] = []

    def __call__(self, out: Path) -> str:
        self.calls.append(out)
        if self.source is not None:
            shutil.copytree(self.source, out)
        return self.error


def refuse_host(*_: object) -> NoReturn:
    raise AssertionError("a host was read")


def settings() -> tuple[str, str]:
    return HOST, USERFILES


def run(pi: FakePi | None = None, sts: FakeSts | None = None, **kw: object) -> tuple[list[Side], list[live.Source]]:
    return live.collect(
        operating=lambda: None,
        settings=settings,
        fetch=pi or FakePi(),
        pull=sts or FakeSts(),
        now=lambda: WHEN,
        **kw,  # type: ignore[arg-type]
    )


def numbers(side: Side) -> tuple[object, ...]:
    return (side.kind, side.name, side.compared, side.count, side.missing, side.extra, side.mismatches, side.duplicates)


class OperatingFlagTests(unittest.TestCase):
    def test_the_flag_refuses_before_any_host_is_read(self) -> None:
        with self.assertRaisesRegex(live.LiveError, "operating flag is set \\(owner session\\)"):
            live.collect(operating=lambda: "owner session", settings=refuse_host, fetch=refuse_host, pull=refuse_host)

    def test_an_unreadable_flag_counts_as_set(self) -> None:
        def broken() -> str | None:
            raise live.sts_snapshot.SnapshotError("cannot read the operating flag")

        with mock.patch.object(live.sts_snapshot, "operating_reason", broken):
            self.assertEqual(live.operating_reason(), "cannot read the operating flag")

    def test_a_flag_set_with_an_empty_reason_refuses(self) -> None:
        with self.assertRaisesRegex(live.LiveError, "operating flag is set"):
            live.collect(operating=lambda: "", settings=refuse_host, fetch=refuse_host, pull=refuse_host)

    def test_a_flag_set_with_no_reason_text_reads_as_set(self) -> None:
        done = subprocess.CompletedProcess([], 0, "operating: by=owner since=x reason=\n", "")
        with mock.patch.object(live.sts_snapshot.car_live_sts().subprocess, "run", return_value=done):
            self.assertEqual(live.operating_reason(), "set, no reason given")
        with self.assertRaisesRegex(live.LiveError, "operating flag is set \\(set, no reason given\\)"):
            with mock.patch.object(live.sts_snapshot.car_live_sts().subprocess, "run", return_value=done):
                live.collect(settings=refuse_host, fetch=refuse_host, pull=refuse_host)

    def test_make_drift_live_exits_2_with_the_reason(self) -> None:
        refused = functools.partial(
            live.collect, operating=lambda: "owner session", settings=refuse_host, fetch=refuse_host, pull=refuse_host
        )
        err, out = StringIO(), StringIO()
        with mock.patch.object(live, "collect", refused), redirect_stderr(err), redirect_stdout(out):
            self.assertEqual(drift.main(["--live"]), 2)
        self.assertIn("the operating flag is set (owner session); no host is read", err.getvalue())
        self.assertEqual(out.getvalue(), "")


class LiveReportTests(unittest.TestCase):
    def test_copies_equal_to_the_repo_files_give_the_repo_report(self) -> None:
        sides, sources = run()
        self.assertEqual([s.error for s in sources], [""] * 6)
        repo = registry.collect()
        self.assertEqual([numbers(s) for s in sides], [numbers(s) for s in repo])

    def test_each_live_side_is_named_by_its_host_file(self) -> None:
        sides, _ = run()
        paths = {s.path for s in sides}
        for remote in REPO_FILES:
            self.assertIn(f"{HOST}:{remote}", paths)
        self.assertFalse([p for p in paths if p.startswith(tempfile.gettempdir())])
        self.assertNotIn("jmri/layouts/hart/operations/OperationsCarRoster.xml", paths)
        self.assertIn("ops/hart-ops/data/OperationsCarRoster.xml", paths)

    def test_one_scp_reads_the_five_files_from_the_configured_folder(self) -> None:
        pi = FakePi()
        run(pi)
        [(host, remote, _)] = pi.calls
        self.assertEqual(host, HOST)
        self.assertEqual(sorted(remote), sorted(REPO_FILES))

    def test_the_header_says_what_was_live_and_when(self) -> None:
        _, sources = run()
        text = "\n".join(live.header(sources))
        self.assertIn(
            f"Pi OperationsEngineRoster.xml ({HOST}:{USERFILES}/operations/OperationsEngineRoster.xml): fetched {WHEN}",
            text,
        )
        meta = json.loads((STS_SNAPSHOT / "meta.json").read_text(encoding="utf-8"))
        self.assertIn(f"STS ({meta['source']}", text)
        self.assertIn(f"fetched {meta['taken_at']}", text)

    def test_the_temporary_folder_is_gone_after_the_report(self) -> None:
        pi = FakePi()
        run(pi)
        dest = pi.calls[0][2]
        self.assertFalse(dest.parent.exists())
        self.assertFalse(dest.is_relative_to(HART_ROOT.resolve()))

    def test_a_temporary_folder_inside_the_repo_is_refused_before_any_host(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            with (
                mock.patch.object(live, "HART_ROOT", Path(name)),
                self.assertRaisesRegex(live.LiveError, "inside the repo"),
            ):
                live.collect(
                    operating=lambda: None, settings=refuse_host, fetch=refuse_host, pull=refuse_host, parent=Path(name)
                )


class HostDownTests(unittest.TestCase):
    def test_a_pi_that_does_not_answer_leaves_its_copies_not_compared_and_the_sts_compared(self) -> None:
        sides, sources = run(FakePi(files={}, error=NOT_FETCHED))
        by_path = {s.path: s for s in sides}
        for remote in REPO_FILES:
            side = by_path[f"{HOST}:{remote}"]
            self.assertFalse(side.compared)
            self.assertEqual(side.note, f"not fetched from the Pi: {NOT_FETCHED}")
        self.assertTrue(any(s.compared and s.kind.startswith("STS ") for s in sides))
        self.assertIn("not compared, not fetched from the Pi", "\n".join(live.header(sources)))

    def test_one_missing_and_one_broken_file_leave_the_others_compared(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            broken = Path(name) / "OperationsTrainRoster.xml"
            broken.write_text("<operations><trains>", encoding="utf-8")
            files = dict(REPO_FILES)
            files.pop(f"{USERFILES}/roster.xml")
            files[f"{USERFILES}/operations/OperationsTrainRoster.xml"] = broken
            sides, _ = run(FakePi(files, error="scp: roster.xml: No such file or directory"))
        by_path = {s.path: s for s in sides}
        self.assertIn("No such file", by_path[f"{HOST}:{USERFILES}/roster.xml"].note)
        trains = by_path[f"{HOST}:{USERFILES}/operations/OperationsTrainRoster.xml"]
        self.assertFalse(trains.compared)
        self.assertIn("does not parse", trains.note)
        self.assertTrue(by_path[f"{HOST}:{USERFILES}/operations/OperationsEngineRoster.xml"].compared)

    def test_an_sts_that_does_not_answer_leaves_its_sides_not_compared(self) -> None:
        sides, sources = run(sts=FakeSts(None, "sts_snapshot: cannot read STS at http://sts.invalid"))
        sts = [s for s in sides if s.name == "STS snapshot"]
        self.assertTrue(sts)
        for side in sts:
            self.assertFalse(side.compared)
            self.assertIn("the STS did not answer: sts_snapshot: cannot read STS", side.note)
        self.assertTrue(any(s.compared and s.kind == "loco" for s in sides))
        self.assertIn("STS (STS_API_URL): not compared", "\n".join(live.header(sources)))


class KindsTests(unittest.TestCase):
    def test_the_pi_files_are_the_five_host_copies_at_their_pi_paths(self) -> None:
        self.assertEqual(sorted(live.pi_path(copy, USERFILES) for copy in live.PI_COPIES), sorted(REPO_FILES))

    def test_a_copy_with_no_host_original_stays_the_repo_file(self) -> None:
        def stub() -> list[Side]:
            return [Side("stub", "Stub copy", str(copy_path(HART_ROOT / "stub.xml")))]

        sides, sources = run(sides_of=stub)
        self.assertEqual(sides[0].path, str(HART_ROOT / "stub.xml"))
        self.assertIn("Every other copy below is the repo's file.", live.header(sources))

    def test_the_redirects_end_with_the_report(self) -> None:
        run()
        self.assertEqual(REDIRECTS, {})
        self.assertEqual(copy_path(STS_SNAPSHOT), STS_SNAPSHOT)

    def test_the_sts_sides_read_the_fetched_snapshot(self) -> None:
        sides, _ = run(sides_of=sts_sides)
        self.assertEqual([numbers(s) for s in sides], [numbers(s) for s in sts_sides()])


class ShellTests(unittest.TestCase):
    def test_pi_settings_come_from_load_env(self) -> None:
        env = os.environ | {"HART_PI_SSH": HOST, "HART_PI_USERFILES": USERFILES + "/"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(live.pi_settings(), (HOST, USERFILES))

    def test_a_load_env_that_hangs_exits_2_with_the_reason(self) -> None:
        hang = subprocess.TimeoutExpired(["bash"], 30)
        refused = functools.partial(live.collect, operating=lambda: None, settings=live.pi_settings)
        err, out = StringIO(), StringIO()
        with (
            mock.patch.object(live.subprocess, "run", side_effect=hang),
            mock.patch.object(live, "collect", refused),
            redirect_stderr(err),
            redirect_stdout(out),
        ):
            self.assertEqual(drift.main(["--live"]), 2)
        self.assertIn("cannot run tools/env/load_env.sh", err.getvalue())

    def test_scp_only_copies_from_the_host_with_batch_mode(self) -> None:
        done = subprocess.CompletedProcess([], 1, "", "ssh: connect to host fakepi.invalid: timed out")
        with mock.patch.object(live.subprocess, "run", return_value=done) as runner:
            error = live.scp_fetch(HOST, [f"{USERFILES}/roster.xml"], Path("/nowhere"))
        cmd = runner.call_args.args[0]
        self.assertEqual(cmd[0], "scp")
        self.assertIn("BatchMode=yes", cmd)
        self.assertEqual(cmd[-2:], [f"{HOST}:{USERFILES}/roster.xml", "/nowhere/"])
        self.assertIn("timed out", error)

    def test_the_sts_pull_is_sts_snapshot_pull_into_the_folder(self) -> None:
        done = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(live.subprocess, "run", return_value=done) as runner:
            self.assertEqual(live.sts_pull(Path("/nowhere/sts")), "")
        self.assertEqual(runner.call_args.args[0][-3:], ["pull", "--out", "/nowhere/sts"])
        self.assertTrue(runner.call_args.args[0][-4].endswith("sts_snapshot.py"))


class MainTests(unittest.TestCase):
    def collect(self) -> object:
        return functools.partial(
            live.collect, operating=lambda: None, settings=settings, fetch=FakePi(), pull=FakeSts(), now=lambda: WHEN
        )

    def test_the_text_report_starts_with_the_live_header(self) -> None:
        out = StringIO()
        with mock.patch.object(live, "collect", self.collect()), redirect_stdout(out):
            self.assertEqual(drift.main(["--live"]), 0)
        lines = out.getvalue().splitlines()
        self.assertTrue(lines[0].startswith("Live copies, read only"))
        self.assertIn("Drift of the masters against their copies", out.getvalue())

    def test_the_json_summary_lists_the_live_sources(self) -> None:
        out = StringIO()
        with mock.patch.object(live, "collect", self.collect()), redirect_stdout(out):
            self.assertEqual(drift.main(["--live", "--json", "-"]), 0)
        data = json.loads(out.getvalue())
        self.assertEqual(len(data["live"]), 6)
        self.assertEqual(data["live"][0]["fetched_at"], WHEN)

    @unittest.skipUnless(shutil.which("make"), "make is not installed")
    def test_live_1_passes_live_and_the_pi_sts_url(self) -> None:
        root = next(p for p in Path(__file__).resolve().parents if (p / "Makefile").is_file())
        out = subprocess.run(
            ["make", "--no-print-directory", "-n", "-C", str(root), "drift", "LIVE=1"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        words = shlex.split(out)
        self.assertIn("--live", words)
        self.assertTrue(words[0].startswith("STS_API_URL="))
        plain = subprocess.run(
            ["make", "--no-print-directory", "-n", "-C", str(root), "drift"], capture_output=True, text=True, check=True
        ).stdout
        self.assertNotIn("--live", plain)
        self.assertNotIn("STS_API_URL", plain)
        off = subprocess.run(
            ["make", "--no-print-directory", "-n", "-C", str(root), "drift", "LIVE=0"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertNotIn("--live", off)


if __name__ == "__main__":
    unittest.main()
