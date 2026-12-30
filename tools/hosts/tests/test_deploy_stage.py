"""The layout deploy in --stage-only mode, with fake hosts and no ssh.

The package is what lands on the Pi and Windows. Its layout must not change when the
repo moves the scripts around (ADR-007 amendment 2026-11-12): the host scripts stay at
cats/scripts/pi and cats/scripts/windows inside it.
"""

from __future__ import annotations

import atexit
import filecmp
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import ClassVar, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/tests", "factory/audit/tests")
    from pi_drop import LOGGER, applied, jython_rows
    from stage_harness import FAKE_BROKER, git, read_stamp, stage_env, tree
    from stand_in import source as stand_in_source, stand_in
    from win_jython import windows_jython

SYNC = ROOT / "tools/hosts/sync_hart_package.sh"
STEPS = (
    ROOT / "tools/hosts/deploy"
)  # the entry point's steps: gate, stage, ship_mac, ship_pi, ship_win; common.sh is shared
WRAPPER = ROOT / "cats/scripts/sync_hart_package.sh"
PI_SRC = ROOT / "tools/hosts/pi"
WIN_SRC = ROOT / "tools/hosts/windows"
FILLED = "patch_windows_mqtt.ps1"
STAMP_KEYS = (
    "commit",
    "branch",
    "dirty",
    "dirty_paths",
    "tables_sha256",
    "tables_modified_by_deploy",
    "date",
    "deployed_from",
    "target",
    "source",
    "redeploy_from",
)


def run(script: Path, out: Path, env: dict[str, str], *flags: str, cwd: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(script), *flags, "--stage-only", str(out)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )  # about 10 s alone with the stage reuse (measured 2026-12-19)


def common_sh(tmp: Path, script: str, *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """`script` run in bash after sourcing deploy/common.sh, as a deploy step does, in stage_env(`tmp`)."""
    return subprocess.run(
        ["bash", "-c", f'set -euo pipefail\nsource "$1"\n{script}', "common_sh", str(STEPS / "common.sh")],
        cwd=ROOT,
        env=env or stage_env(tmp),
        capture_output=True,
        text=True,
        timeout=60,
    )


def live_panels() -> list[str]:
    """The panels the deploy ships: common.sh's LIVE_PANELS, as a step that sources it reads them."""
    with tempfile.TemporaryDirectory() as name:
        done = common_sh(Path(name), 'printf "%s\\n" "${LIVE_PANELS[@]}"')
    if done.returncode != 0:
        raise RuntimeError(f"sourcing common.sh failed (exit {done.returncode}): {done.stderr.strip()}")
    return done.stdout.split()


class StageOnly(unittest.TestCase):
    tmp: ClassVar[Path]
    env: ClassVar[dict[str, str]]
    out: ClassVar[Path]
    done: ClassVar[subprocess.CompletedProcess[str]]

    shared: ClassVar[SharedStage]

    @classmethod
    def setUpClass(cls) -> None:
        cls.shared = SharedClone.get()
        cls.tmp, cls.env, cls.out, cls.done = cls.shared.tmp, cls.shared.env, cls.shared.out, cls.shared.done

    def test_runs_without_the_network(self) -> None:
        self.assertEqual(self.done.returncode, 0, self.done.stderr[-2000:])
        self.assertFalse((self.tmp / "network.log").exists(), "stage-only called ssh or scp")
        self.assertIn("DONE (stage only)", self.done.stdout)

    def test_the_pi_package_holds_every_script_its_jython_list_names(self) -> None:
        """The Pi apply step reads cats/scripts/pi/jython_scripts.txt from the package and stops on a row whose
        script the package lacks: a real staged package holds each one, unchanged."""
        listing = self.out / "pi/cats/scripts/pi/jython_scripts.txt"
        self.assertTrue(listing.is_file())
        rows = jython_rows(listing)
        self.assertGreater(len(rows), 10, rows)
        for row in rows:
            staged = self.out / "pi" / row.path
            self.assertTrue(staged.is_file(), f"pi package lacks {row.path}")
            self.assertTrue(filecmp.cmp(ROOT / row.path, staged, shallow=False), row.path)

    def test_the_windows_package_holds_its_jython_list_and_reader(self) -> None:
        """The Windows apply step reads the same cats/scripts/pi/jython_scripts.txt with jython_list.ps1 and stops on
        a row it installs whose script the package lacks: the staged list is the repo's, the reader is staged, and
        each row Windows installs is in the package."""
        pkg = self.out / "win"
        listing = pkg / "cats/scripts/pi/jython_scripts.txt"
        self.assertTrue(filecmp.cmp(ROOT / "tools/hosts/pi/jython_scripts.txt", listing, shallow=False))
        self.assertTrue(
            filecmp.cmp(WIN_SRC / "jython_list.ps1", pkg / "cats/scripts/windows/jython_list.ps1", shallow=False)
        )
        rows = windows_jython(listing, pkg)
        self.assertGreater(len(rows), 10, rows)
        self.assertEqual([r for r in rows if not (pkg / r).is_file()], [])

    def test_builds_both_packages(self) -> None:
        for host in ("pi", "win"):
            pkg = self.out / host
            self.assertTrue((pkg / "tables.xml").is_file(), host)
            self.assertTrue((pkg / "cats/panels/HART_CTC.xml").is_file(), host)
            self.assertTrue((pkg / "operations/Operations.xml").is_file(), host)

    def test_profile_resources_are_staged_where_the_apply_steps_read_them(self) -> None:
        """The panel background and the USS sensor icons tables.xml loads through preference: sit under cats/ in
        both packages, unchanged (test_package_contents.py installs them from there)."""
        for host in ("pi", "win"):
            for rel in ("resources/misc/hart_panel_bg_plain.jpg", "resources/icons/USS/sensor/yellow-on.gif"):
                staged = self.out / host / "cats" / rel
                self.assertTrue(staged.is_file(), f"{host}: {rel}")
                self.assertTrue(filecmp.cmp(ROOT / "jmri" / rel, staged, shallow=False), f"{host}: {rel}")

    def test_signal_coordinator_ships_with_its_modules(self) -> None:
        """The script and every sibling module it loads (hartlib.layout.coordinator) land, unchanged, in both packages."""
        from hartlib.layout import coordinator

        files = coordinator.files()
        self.assertGreater(len(files), 1)
        for host in ("pi", "win"):
            for path in files:
                staged = self.out / host / path.relative_to(ROOT)
                self.assertTrue(staged.is_file(), f"{host}: {staged.name}")
                self.assertTrue(filecmp.cmp(path, staged, shallow=False), f"{host}: {staged.name}")

    def test_panel_status_ships_with_its_parts(self) -> None:
        """panel_status.py and every part it runs (its PARTS, hartlib.layout.coordinator) land, unchanged, in both
        packages, in the folder the host apply scripts copy them from."""
        from hartlib.layout import coordinator

        files = coordinator.files(coordinator.PANEL_STATUS)
        self.assertGreater(len(files), 1)
        for host in ("pi", "win"):
            for path in files:
                staged = self.out / host / path.relative_to(ROOT)
                self.assertTrue(staged.is_file(), f"{host}: {staged.name}")
                self.assertTrue(filecmp.cmp(path, staged, shallow=False), f"{host}: {staged.name}")

    def test_host_scripts_keep_their_package_paths(self) -> None:
        """tools/hosts/pi and tools/hosts/windows land at cats/scripts/pi and cats/scripts/windows."""
        for host in ("pi", "win"):
            for src, dest in ((PI_SRC, "cats/scripts/pi"), (WIN_SRC, "cats/scripts/windows")):
                staged = self.out / host / dest
                names = self.shared.host_scripts[src.name]
                self.assertEqual(tree(staged), names, f"{host}:{dest}")
                for name in names:
                    if (src / name).is_file() and not (src == WIN_SRC and name == FILLED):
                        self.assertTrue(filecmp.cmp(src / name, staged / name, shallow=False), name)
            for name in (
                "install_ops_files.sh",
                "patch_jmri_startup.py",
                "panel_window_sizes.py",
                "rewrite_button_icon_paths.py",
                "install_jmri_web_override.sh",
            ):
                self.assertTrue((self.out / host / "cats/scripts" / name).is_file(), name)
        self.assertTrue(os.access(self.out / "pi/cats/scripts/pi/apply_hart_package_local.sh", os.X_OK))

    def test_the_windows_mqtt_patch_carries_this_machines_broker(self) -> None:
        src = (WIN_SRC / FILLED).read_bytes()
        self.assertEqual(src.count(b"@HART_MQTT_BROKER@"), 1)
        want = src.replace(b"@HART_MQTT_BROKER@", FAKE_BROKER.encode())
        for host in ("pi", "win"):
            self.assertEqual((self.out / host / "cats/scripts/windows" / FILLED).read_bytes(), want, host)

    def test_the_profile_scripts_run_from_the_package_on_the_hartlib_it_carries(self) -> None:
        """patch_jmri_startup.py and panel_window_sizes.py find hartlib in the package (no checkout there), which
        holds only the modules they import, unchanged."""
        from pi_drop import HARTLIB_HOST_MODULES

        for host in ("pi", "win"):
            pkg = self.out / host
            staged = pkg / "tools/hartlib/src/hartlib"
            folders = {str(Path(n).parent) for n in HARTLIB_HOST_MODULES} - {"."}
            self.assertEqual(tree(staged), sorted({*HARTLIB_HOST_MODULES, *folders}), host)
            for name in HARTLIB_HOST_MODULES:
                self.assertTrue(
                    filecmp.cmp(ROOT / "tools/hartlib/src/hartlib" / name, staged / name, shallow=False),
                    f"{host}: {name}",
                )
            profile = self.tmp / f"{host}-profile.xml"
            profile.write_text(
                '<startup><perform class="jmri.util.startup.configurexml.PerformFileModelXml" '
                'name="preference:tables.xml"/></startup>',
                encoding="utf-8",
            )
            for argv in (
                [
                    "patch_jmri_startup.py",
                    "load-tables",
                    "--profile",
                    str(profile),
                    "--tables",
                    "preference:tables.xml",
                ],
                ["panel_window_sizes.py", "--help"],
            ):
                with self.subTest(host=host, script=argv[0]):
                    # -B: no __pycache__ left in the package the other tests read
                    done = subprocess.run(
                        [sys.executable, "-I", "-B", str(pkg / "cats/scripts" / argv[0]), *argv[1:]],
                        cwd=self.tmp,
                        capture_output=True,
                        text=True,
                        timeout=60,
                    )
                    self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn('name="preference:tables.xml"', profile.read_text(encoding="utf-8"))

    def test_parked_features_stay_out_of_the_package(self) -> None:
        """The Dispatcher System and USS CTC files outside tables.xml are not shipped, so the host apply scripts
        install none of them and leave the copies already on a host alone."""
        for host in ("pi", "win"):
            pkg = self.out / host
            self.assertFalse((pkg / "jmri/layouts/hart/dispatcher").exists(), host)
            self.assertFalse((pkg / "jmri/layouts/hart/scripts/repair_dispatcher_traininfo.py").exists(), host)
            self.assertFalse((pkg / "ctc").exists(), host)
            self.assertTrue((pkg / "jmri/layouts/hart/scripts/hide_cats_desk_windows.py").is_file(), host)

    def test_apply_scripts_are_in_the_package(self) -> None:
        """Where the ship steps call them from: test_deploy_gates_ship.LiveCheckoutRuns."""
        self.assertTrue((self.out / "pi/cats/scripts/pi/apply_hart_package_local.sh").is_file())
        self.assertTrue((self.out / "win/cats/scripts/windows/apply_hart_package_local.ps1").is_file())

    def test_the_wrapper_hands_over_to_the_script(self) -> None:
        # why: the wrapper is one exec line, so a refusal through it is the script's own, and no second staging is needed
        # why: if the wrapper dropped "$@" this would become a Mac install; the isolated env keeps it out of the real HOME
        done = subprocess.run(
            ["bash", str(WRAPPER), "--stage-only"], cwd=ROOT, capture_output=True, text=True, env=self.env
        )
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("--stage-only needs a folder", done.stderr)
        self.assertIn("tools/hosts/sync_hart_package.sh", WRAPPER.read_text(encoding="utf-8"))

    def test_one_build_for_both_hosts(self) -> None:
        calls = self.shared.python_calls
        self.assertIn("build_tables.py --check", self.shared.tables_check)
        self.assertEqual(1, sum("build_mimic_web.py" in c for c in calls), calls)
        self.assertEqual(1, sum("publish_live.py --build-page" in c for c in calls), calls)
        panels = live_panels()
        rewrites = [c for c in calls if "rewrite_button_icon_paths.py" in c]
        self.assertEqual(2 * len(panels), len(rewrites), calls)
        for p in panels:
            self.assertEqual(2, sum(f"/cats/panels/{p} " in c for c in rewrites), (p, rewrites))
        for host in ("pi", "win"):
            self.assertEqual(read_stamp(self.out / host / "cats/deploy_stamp.txt")["target"], host)

    def test_pi_and_windows_differ_only_in_panels_and_stamp(self) -> None:
        """What makes building the package once safe: the host's user files reach only the panels."""
        pi, win = self.out / "pi", self.out / "win"
        self.assertEqual(tree(pi), tree(win))
        differ = [n for n in tree(pi) if (pi / n).is_file() and not filecmp.cmp(pi / n, win / n, shallow=False)]
        panels = {f"cats/panels/{p}" for p in live_panels()}
        self.assertTrue(panels)
        self.assertLessEqual(set(differ), {"cats/deploy_stamp.txt"} | panels)
        self.assertIn("cats/deploy_stamp.txt", differ)


STAGE_FOLDERS = ("cats", "jmri", "tools")


def private_clone(tmp: Path) -> tuple[Path, dict[str, str]]:
    """A clone of HEAD at `tmp`/repo, only the folders a stage reads, with this checkout's uncommitted edits, tools/hosts
    and roster master copied in, and stage_env for it. A test that writes into the tree it stages from uses one, never the live checkout."""
    repo = tmp / "repo"
    git("clone", "-q", "--shared", "--sparse", str(ROOT), str(repo))
    git("sparse-checkout", "set", *STAGE_FOLDERS, repo=repo)
    edited = git("diff", "--name-only", "--no-renames", "HEAD", "--", *STAGE_FOLDERS).splitlines()
    for rel in edited + git("ls-files", "-o", "--exclude-standard", "--", *STAGE_FOLDERS).splitlines():
        if (ROOT / rel).is_file():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, repo / rel)
        else:
            (repo / rel).unlink(missing_ok=True)
    skip = shutil.ignore_patterns("__pycache__")
    shutil.copytree(ROOT / "tools/hosts", repo / "tools/hosts", ignore=skip, dirs_exist_ok=True)
    # the DecoderPro roster master the stage packs (stage.sh), as this checkout has it
    shutil.copytree(ROOT / "jmri/layouts/hart/roster", repo / "jmri/layouts/hart/roster", dirs_exist_ok=True)
    env = stage_env(tmp)
    env["SCHEMATIC_PLUGIN"] = os.environ.get("SCHEMATIC_PLUGIN") or str(
        ROOT / "external/model-railroad-skills/plugins/schematic-maps"
    )
    return repo, env


class SharedStage(NamedTuple):
    tmp: Path
    repo: Path
    env: dict[str, str]
    changes: list[str]
    out: Path
    done: subprocess.CompletedProcess[str]
    host_scripts: dict[str, list[str]]
    python_calls: list[str]
    tables_check: str


class SharedClone:
    # why: one clone, staged once with the real checks and page builds, serves every case; a case that edits it restores it

    MARKER = "stamp-test-untracked.txt"
    PLANTED = (
        "jmri/resources/jmri-web/.DS_Store",
        "jmri/resources/jmri-web/servlet/.DS_Store",
        "tools/hosts/pi/.DS_Store",
        "tools/hosts/windows/._apply_hart_package_local.ps1",
    )
    made: ClassVar[SharedStage | None] = None

    @classmethod
    def get(cls) -> SharedStage:
        if cls.made is None:
            tmp = Path(tempfile.mkdtemp())
            atexit.register(shutil.rmtree, tmp, True)
            repo, env = private_clone(tmp)
            # why: the python3 calls are logged, then handed to the shared stub, so test_one_build_for_both_hosts counts them
            tool, stub = tmp / "bin/python3", tmp / "bin/python3-stub"
            stand_in(stub, stand_in_source(tool).read_text(encoding="utf-8"))
            stand_in(tool, f'#!/bin/bash\necho "$*" >>"{tmp}/python.log"\nexec "{stub}" "$@"\n')
            host_scripts = {d.name: tree(repo / d.relative_to(ROOT)) for d in (PI_SRC, WIN_SRC)}
            (repo / cls.MARKER).write_text("untracked\n", encoding="utf-8")
            for rel in cls.PLANTED:
                assert (repo / rel).parent.is_dir(), rel  # a folder the stage copies
                (repo / rel).write_bytes(b"\0")
            changes = git("status", "--porcelain", repo=repo).splitlines()
            out = tmp / "stage"
            done = run(repo / WRAPPER.relative_to(ROOT), out, env, cwd=repo)
            if done.returncode != 0:
                raise RuntimeError("staging from the clone failed:\n" + done.stderr[-2000:])
            python_calls = (tmp / "python.log").read_text(encoding="utf-8").splitlines()
            tables_check = (tmp / "tables_check.log").read_text(encoding="utf-8")
            cls.made = SharedStage(tmp, repo, env, changes, out, done, host_scripts, python_calls, tables_check)
        return cls.made._replace(env=dict(cls.made.env))

    @staticmethod
    def edited(case: unittest.TestCase, path: Path, text: str | None) -> None:
        original = path.read_bytes()
        case.addCleanup(path.write_bytes, original)
        if text is None:
            path.unlink()
        else:
            path.write_text(text, encoding="utf-8")


class JythonListTheStageCannotShip(unittest.TestCase):
    """A jython_scripts.txt row the package would lack (here a script the stage does not copy) stops the stage,
    naming the row, before any host changes: the Pi apply step would stop on it."""

    ROW = "startup jmri/layouts/hart/scripts/not_in_the_package.py"

    def test_the_stage_stops_naming_the_row(self) -> None:
        shared = SharedClone.get()
        tmp, repo, env = shared.tmp, shared.repo, shared.env
        listing = repo / "tools/hosts/pi/jython_scripts.txt"
        SharedClone.edited(self, listing, listing.read_text(encoding="utf-8") + self.ROW + "\n")
        # why: the real entry point and stage check, without the page builds and folder copies the check does not read
        rsync = tmp / "bin-bad-row/rsync"
        rsync.parent.mkdir()
        rsync.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        rsync.chmod(0o755)
        env.update(PY="true", PATH=f"{rsync.parent}{os.pathsep}{env['PATH']}")
        done = run(repo / "tools/hosts/sync_hart_package.sh", tmp / "bad-row", env, cwd=repo)
        self.assertNotEqual(done.returncode, 0, done.stdout[-2000:])
        self.assertIn("stage: the package lacks jython that tools/hosts/pi/jython_scripts.txt lists", done.stderr)
        self.assertIn(self.ROW, done.stderr)
        self.assertTrue(done.stderr.endswith(f"rows): {self.ROW}\n"), "a row the package holds was named too")
        self.assertNotIn("DONE (stage only)", done.stdout)
        self.assertFalse((tmp / "network.log").exists())


class MacStepStopsOnAMissingScript(unittest.TestCase):
    """The Mac step stops, naming the script, when a listed jython file is not in the repo, before this Mac
    changes (HOME and JMRI_HOME point into the test's folder)."""

    def mac_step(self, env: dict[str, str], repo: Path, tmp: Path) -> subprocess.CompletedProcess[str]:
        home = tempfile.mkdtemp(dir=tmp)
        env.update(HOME=home, JMRI_HOME=f"{home}-jmri", HART_EVENTS_DIR="off")
        return subprocess.run(
            ["bash", str(repo / "tools/hosts/deploy/ship_mac.sh")],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )

    def test_names_the_script_and_installs_nothing(self) -> None:
        shared = SharedClone.get()
        env = shared.env
        gone = next(r.path for r in jython_rows() if r.role == "sibling")
        SharedClone.edited(self, shared.repo / gone, None)
        done = self.mac_step(env, shared.repo, shared.tmp)
        self.assertEqual(done.returncode, 1, done.stdout[-2000:] + done.stderr[-2000:])
        self.assertIn(f"names jython the repo lacks: {gone}", done.stderr)
        self.assertFalse((Path(env["HOME"]) / "JMRI_UserFiles").exists(), "the Mac install began")
        self.assertFalse(Path(env["JMRI_HOME"]).exists())

    def test_the_mac_install_stamps_the_mac_and_leaves_parked_folders_out(self) -> None:
        shared = SharedClone.get()
        env = shared.env
        done = self.mac_step(env, shared.repo, shared.tmp)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        home = Path(env["HOME"]) / "JMRI_UserFiles"
        self.assertIn("target=mac", (home / "cats/deploy_stamp.txt").read_text(encoding="utf-8"))
        self.assertFalse((home / "dispatcher").exists())
        self.assertFalse((home / "ctc").exists())


class StampNamesWhatWasShipped(unittest.TestCase):
    """The stamp, staged from the shared clone of HEAD: other checks write into the live tree while this runs, so
    its dirty flag is read from a tree nothing else touches. The checkout's own tools/hosts is copied in, so
    uncommitted edits to the deploy scripts are what runs, and one untracked file makes the clone dirty on purpose,
    so the dirty stamp and its warning are always exercised."""

    MARKER = SharedClone.MARKER

    @classmethod
    def setUpClass(cls) -> None:
        shared = SharedClone.get()
        cls.repo, cls.changes, cls.out, cls.done = shared.repo, shared.changes, shared.out, shared.done

    def cgit(self, *args: str) -> str:
        return git(*args, repo=self.repo)

    def test_stamp_names_what_was_shipped(self) -> None:
        self.assertIn(f"?? {self.MARKER}", self.changes)
        for host in ("pi", "win"):
            stamp = read_stamp(self.out / host / "cats/deploy_stamp.txt")
            self.assertEqual(tuple(stamp), STAMP_KEYS)
            self.assertEqual(stamp["commit"], self.cgit("rev-parse", "HEAD"))
            self.assertEqual(stamp["branch"], self.cgit("rev-parse", "--abbrev-ref", "HEAD"))
            self.assertEqual(stamp["dirty"], "yes")
            self.assertEqual(stamp["target"], host)
            self.assertEqual((stamp["source"], stamp["redeploy_from"]), ("deploy", "none"))
            self.assertRegex(stamp["date"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d{4}$")
            shipped = hashlib.sha256((self.out / host / "tables.xml").read_bytes()).hexdigest()
            self.assertEqual(stamp["tables_sha256"], shipped)
            committed = git("show", "HEAD:jmri/layouts/hart/output/tables.xml", repo=self.repo, raw=True)
            want = "no" if hashlib.sha256(committed).hexdigest() == shipped else "yes"
            self.assertEqual(stamp["tables_modified_by_deploy"], want)
        self.assertIn(
            f"WARNING: this checkout has {len(self.changes)} uncommitted or untracked path(s).", self.done.stderr
        )


class FinderLitterStaysOut(unittest.TestCase):
    """A gitignored .DS_Store or ._ file in a staged folder must not reach the package."""

    def test_package_has_no_finder_files(self) -> None:
        shared = SharedClone.get()
        out, done = shared.out, shared.done
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertTrue((out / "pi").is_dir() and (out / "win").is_dir(), tree(out)[:20])
        litter = [p for p in tree(out) if Path(p).name == ".DS_Store" or Path(p).name.startswith("._")]
        self.assertEqual(litter, [])


class StageRsyncsSkipLitter(unittest.TestCase):
    """Every rsync in stage.sh skips Finder litter as it copies, so a .DS_Store that vanishes mid-copy (Finder
    writes and removes them in the checkout) is never read and cannot stop rsync with code 24."""

    def rsync_calls(self, script: str) -> list[str]:
        """Every rsync call in a deploy step, with backslash continuations joined and comments dropped, wherever
        rsync sits on the line (after &&, inside if ...; then)."""
        text = re.sub(r"\\\n\s*", " ", (STEPS / script).read_text(encoding="utf-8"))
        lines = [line.split("#", 1)[0] if line.lstrip().startswith("#") else line for line in text.splitlines()]
        return [line.strip() for line in lines if re.search(r"(^|[\s;&|(])rsync\s", line)]

    def test_every_rsync_in_stage_sh_carries_the_litter_excludes(self) -> None:
        text = (STEPS / "stage.sh").read_text(encoding="utf-8")
        self.assertIn("LITTER_EXCLUDES=(--exclude '.DS_Store' --exclude '._*')", text)
        calls = self.rsync_calls("stage.sh")
        self.assertGreater(len(calls), 0)
        for call in calls:
            self.assertIn('"${LITTER_EXCLUDES[@]}"', call, call)

    def test_the_call_finder_sees_chained_and_split_rsyncs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.sh"
            fake.write_text(
                '[[ -d x ]] && rsync -a "$a/" "$b/"\nif true; then rsync \\\n  -a "$c/" "$d/"; fi\n'
                '# rsync -a "$commented/" out\n',
                encoding="utf-8",
            )
            with unittest.mock.patch(f"{__name__}.STEPS", Path(tmp)):
                calls = self.rsync_calls("fake.sh")
        self.assertEqual(len(calls), 2, calls)


class StageOnlyRefusals(unittest.TestCase):
    def test_needs_a_folder(self) -> None:
        done = subprocess.run(["bash", str(SYNC), "--stage-only"], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("--stage-only needs a folder", done.stderr)

    def test_empty_equals_form_never_deploys(self) -> None:
        """--stage-only= (an unset variable) must stop, not fall through to a real deploy."""
        with tempfile.TemporaryDirectory() as tmp:
            env = stage_env(Path(tmp))
            for flags in (["--stage-only="], ["--pi", "--stage-only="], ["--stage-only", ""]):
                done = subprocess.run(
                    ["bash", str(SYNC), *flags], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60
                )
                self.assertNotEqual(done.returncode, 0, flags)
                self.assertIn("--stage-only needs a folder", done.stderr, flags)
            self.assertFalse((Path(tmp) / "network.log").exists())

    def test_the_windows_apply_installs_into_the_user_files_it_is_given(self) -> None:
        """PowerShell does not run on the Mac or in CI, so this reads the Windows apply step's source; the ship steps
        passing the configured folders is tested in test_deploy_gates_ship.LiveCheckoutRuns."""
        win = (WIN_SRC / "apply_hart_package_local.ps1").read_text(encoding="utf-8")
        self.assertIn("[string]$UserFiles = ''", win)
        # Only the default when the deploy passes nothing; every install path uses $UserFiles.
        self.assertEqual(win.count("Join-Path $env:USERPROFILE 'JMRI_UserFiles"), 1)
        self.assertIn("& $desk -UserFiles $UserFiles", win)

    def test_the_mac_profile_read_is_the_temporary_one(self) -> None:
        """stage_env's HOME holds the Mac's JMRI profile the deploy reads: a PanelPro wrapper run's leftover backup
        there stops the stage before anything is staged."""
        with tempfile.TemporaryDirectory() as tmp:
            env = stage_env(Path(tmp))
            profile = Path(env["HOME"]) / "Library/Preferences/JMRI/My_JMRI_Railroad.jmri/profile/profile.xml"
            profile.parent.mkdir(parents=True)
            Path(f"{profile}.hart-run.bak").write_text("<profile/>\n", encoding="utf-8")
            done = run(SYNC, Path(tmp) / "stage", env)
            self.assertEqual(1, done.returncode, done.stderr[-2000:])
            self.assertIn(f"STOP: {profile}.hart-run.bak is left from a PanelPro wrapper run", done.stderr)
            self.assertFalse((Path(tmp) / "stage").exists())
            self.assertFalse((Path(tmp) / "network.log").exists())

    def test_stops_with_no_broker_address_before_writing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = stage_env(Path(tmp))
            del env["HART_MQTT_BROKER"]
            done = subprocess.run(
                ["bash", str(STEPS / "stage.sh"), "--pi", str(Path(tmp) / "stage")],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(1, done.returncode, done.stderr[-2000:])
            self.assertIn("HART_MQTT_BROKER not set", done.stderr)
            self.assertFalse((Path(tmp) / "stage").exists())

    def test_ship_win_alone_stops_with_no_windows_host_before_any_ssh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {**stage_env(Path(tmp)), "HART_WIN_SSH": ""}
            (Path(tmp) / "win").mkdir()
            done = subprocess.run(
                ["bash", str(STEPS / "ship_win.sh"), str(Path(tmp) / "win")],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(1, done.returncode, done.stderr[-2000:])
            self.assertIn("HART_WIN_SSH not set", done.stderr)
            self.assertFalse((Path(tmp) / "network.log").exists())

    def test_refuses_a_folder_with_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            keep = Path(tmp) / "keep.txt"
            keep.write_text("mine", encoding="utf-8")
            done = subprocess.run(["bash", str(SYNC), "--stage-only", tmp], cwd=ROOT, capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("is not empty", done.stderr)
            self.assertEqual(keep.read_text(encoding="utf-8"), "mine")


class HostApplyInstallsStampLast(unittest.TestCase):
    """The deploy stamp lands after every other install step, so a host whose apply stopped part way never claims
    the deploy."""

    def test_pi(self) -> None:
        """The Pi's apply step, run on a made-up drop (pi_drop): its Operations and desktop icon steps log whether the
        stamp is already installed when they run."""
        probe = (
            LOGGER + 'if [[ -e "$JMRI_USERFILES/cats/deploy_stamp.txt" ]]; then where=present; else where=absent; fi\n'
            'echo "stamp $where in $(basename "$0")" >>"$PI_DROP_LOG"\n'
        )
        package = {
            "cats/deploy_stamp.txt": "commit=abc\n",
            "cats/scripts/install_ops_files.sh": probe,
            "cats/scripts/pi/install_desktop_icons.sh": probe,
        }
        with applied(package) as pi:
            self.assertEqual(0, pi.code, pi.out[-2000:])
            self.assertEqual("commit=abc\n", (pi.user_files / "cats/deploy_stamp.txt").read_text(encoding="utf-8"))
            probes = [c for c in pi.calls if c.startswith("stamp ")]
        self.assertEqual(["stamp absent in install_ops_files.sh", "stamp absent in install_desktop_icons.sh"], probes)

    def test_windows(self) -> None:
        """PowerShell does not run on the Mac or in CI, so the Windows apply step's order is read from its source."""
        source = (WIN_SRC / "apply_hart_package_local.ps1").read_text(encoding="utf-8")
        stamp = source.index("'cats\\deploy_stamp.txt'")
        self.assertGreater(stamp, source.index("& $desk"))
        self.assertIn("Join-Path $catsHome 'deploy_stamp.txt'", source)


class DirtyListUnderPipefail(unittest.TestCase):
    """A long dirty-path list must warn, not kill the deploy with SIGPIPE (exit 141): common.sh's deploy_facts, with
    git answering 20000 changed paths."""

    GIT = (
        'git() { case " $* " in *" status "*) seq 1 20000 | sed "s/^/ M file/" ;; '
        '*" --abbrev-ref "*) echo a-branch ;; *) echo 0123456789abcdef0123456789abcdef01234567 ;; esac; }'
    )

    def test_long_list_prints_ten_and_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            done = common_sh(Path(name), f'{self.GIT}\ndeploy_facts 1\necho "done $DEPLOY_DIRTY $DEPLOY_DIRTY_PATHS"')
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertEqual(done.stdout, "done yes 20000\n")
        listed = [line for line in done.stderr.splitlines() if line.startswith("     M file")]
        self.assertEqual(listed, [f"     M file{n}" for n in range(1, 11)])
        self.assertIn("WARNING: this checkout has 20000 uncommitted or untracked path(s).", done.stderr)
        self.assertEqual(done.stderr.splitlines()[-1], "    ...")


if __name__ == "__main__":
    unittest.main()
