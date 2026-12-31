"""factory/pipeline/step_timings.sh: the log lines the runners append, its log and error files and the mode it reads."""

from __future__ import annotations

import datetime
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HELPER = ROOT / "factory/pipeline/step_timings.sh"
TIME_RE = re.compile(r"(\d{4}-\d{2}-\d{2})T\d{2}:\d{2}:\d{2}Z?")


def line(step="hands", secs="4", result="ok", mode="warm", runner="panels", when="2026-11-25T10:00:00Z"):
    return "\t".join((when, runner, step, secs, result, mode))


class Shell(unittest.TestCase):
    """step_timings.sh as the runners source it."""

    def bash(self, script, cwd=ROOT, **env):
        drop = ("HART_STEP_TIMINGS_LOG", "SCHEMATIC_CACHE", "HART_CACHE_DIR")
        full = {**{k: v for k, v in os.environ.items() if k not in drop}, **env}
        return subprocess.run(
            ["bash", "-c", f'source "{HELPER}"; {script}'], env=full, capture_output=True, text=True, cwd=cwd
        )

    def test_lines_it_appends_read_back_as_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "new" / "step-timings.tsv"
            r = self.bash(
                'step_timings_open "$PWD"; step_timing panels hands 3 ok warm; step_timing check ruff "" failed ""',
                HART_STEP_TIMINGS_LOG=str(log),
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            text = log.read_text(encoding="utf-8")
        self.assertEqual(
            [tuple(row.split("\t")[1:6]) for row in text.splitlines()],
            [("panels", "hands", "3", "ok", "warm"), ("check", "ruff", "", "failed", "")],
        )
        self.assertEqual([ROOT.name] * 2, [row.split("\t")[6] for row in text.splitlines()])

    def test_a_line_names_its_host_in_the_detail_and_keeps_via_in_column_8(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "step-timings.tsv"
            r = self.bash(
                'step_timings_open "$PWD"; step_timing panels hands 3 ok warm; step_timing check ruff 2 ok warm static',
                HART_STEP_TIMINGS_LOG=str(log),
                HART_TIMINGS_HOST="windows",
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            text = log.read_text(encoding="utf-8")
        rows = [row.split("\t") for row in text.splitlines()]
        self.assertEqual(
            [(len(c), c[7], c[10]) for c in rows], [(11, "", "host=windows"), (11, "static", "host=windows")]
        )

    def test_the_cpu_of_a_step_is_column_12_with_or_without_a_host(self):
        burn = f'"{sys.executable}" -c "import time\nwhile time.process_time() < 0.5: pass" | cat'
        for host in ("mac", ""):
            with self.subTest(host=host), tempfile.TemporaryDirectory() as tmp:
                log = Path(tmp) / "step-timings.tsv"
                r = self.bash(
                    f'step_timings_open "$PWD"; step_timings_cpu; a=$STEP_TIMINGS_CPU; {burn}; '
                    'step_timings_cpu_since "$a"; step_timing panels hands 1 ok warm "" "$STEP_TIMINGS_CPU"',
                    HART_STEP_TIMINGS_LOG=str(log),
                    HART_TIMINGS_HOST=host,
                )
                self.assertEqual((r.returncode, r.stderr), (0, ""))
                cols = log.read_text(encoding="utf-8").rstrip("\n").split("\t")
                self.assertEqual((len(cols), cols[7], cols[10]), (12, "", "host=mac" if host else ""))
                self.assertRegex(cols[11], r"^\d+\.\d$")
                self.assertGreaterEqual(float(cols[11]), 0.4)

    def test_an_unknown_host_ends_the_line_at_via_as_before(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "step-timings.tsv"
            r = self.bash(
                'step_timings_open "$PWD"; step_timing panels hands 3 ok warm; step_timing check ruff 2 ok warm static',
                HART_STEP_TIMINGS_LOG=str(log),
                HART_TIMINGS_HOST="linux",
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            rows = [row.split("\t") for row in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([len(c) for c in rows], [7, 8])

    def test_the_host_rule_matches_run_progress(self):
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("HART_TIMINGS_HOST", "CLAUDE_CODE_REMOTE", "WSL_DISTRO_NAME")
        }
        cases = [{}, {"CLAUDE_CODE_REMOTE": "true"}, {"CLAUDE_CODE_REMOTE": "0"}, {"WSL_DISTRO_NAME": "Ubuntu-24.04"}]
        cases += [{"HART_TIMINGS_HOST": "mac"}, {"HART_TIMINGS_HOST": ""}, {"HART_TIMINGS_HOST": "x"}]
        hartlib.root.use("factory/agent")
        import run_progress

        for extra in cases:
            with self.subTest(extra=extra):
                full = {**env, **extra}
                r = subprocess.run(
                    ["bash", "-c", f'source "{HELPER}"; step_timings_host'], env=full, capture_output=True, text=True
                )
                self.assertEqual(r.stdout.strip(), run_progress.host(full))

    def test_a_log_it_cannot_write_or_one_turned_off_fails_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocked = Path(tmp) / "file"
            blocked.write_text("", encoding="utf-8")
            err = Path(tmp) / ".cache" / "hart" / "step-timings.err"  # tmp is no checkout: its own main checkout
            for value, errs in ((str(blocked / "sub" / "log.tsv"), 1), ("", 0), ("   ", 0)):
                with self.subTest(value=value):
                    err.unlink(missing_ok=True)
                    r = self.bash(
                        'step_timings_open "$PWD" panels; step_timing panels hands 1 ok warm; echo done',
                        cwd=tmp,
                        HART_STEP_TIMINGS_LOG=value,
                        HART_CACHE_DIR=f"{tmp}/cache",
                    )
                    self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "done\n", ""))
                    lines = err.read_text(encoding="utf-8").splitlines() if err.exists() else []
                    self.assertEqual(len(lines), errs, lines)
                    self.assertTrue(all(line.split("\t")[1] == "panels" for line in lines), lines)

    def test_a_log_named_with_spaces_and_tilde_is_the_file_under_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self.bash(
                'step_timings_open "$PWD" panels; step_timing panels hands 2 ok warm',
                HART_STEP_TIMINGS_LOG="  ~/logs/t.tsv \t",
                HOME=tmp,
                HART_CACHE_DIR=f"{tmp}/cache",
            )
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            text = (Path(tmp) / "logs/t.tsv").read_text(encoding="utf-8")
            hartlib.root.use("factory/agent")
            import run_progress

            with mock.patch.dict(os.environ, {"HART_STEP_TIMINGS_LOG": "  ~/logs/t.tsv ", "HOME": tmp}):
                self.assertEqual(run_progress.store(), Path(tmp) / "logs/t.tsv")
            with mock.patch.dict(os.environ, {"HART_STEP_TIMINGS_LOG": "   "}):
                self.assertIsNone(run_progress.store())
        self.assertEqual([row.split("\t")[2] for row in text.splitlines()], ["hands"])

    def test_check_sh_jobs_are_read_from_its_job_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            jobs, log = Path(tmp) / "jobs", Path(tmp) / "log.tsv"
            jobs.mkdir()
            for i, rc, secs in ((0, "0", "12"), (1, "1", "3"), (2, "0", "9"), (3, "0", "2")):
                (jobs / f"{i}.rc").write_text(rc + "\n", encoding="utf-8")
                (jobs / f"{i}.time").write_text(secs + "\n", encoding="utf-8")
                (jobs / f"{i}.log").write_text("SKIPPED: no plugin\n" if i == 3 else "fine\n", encoding="utf-8")
            r = self.bash(
                f'step_timings_jobs "$PWD" "{jobs}" " mypy panels-cats layout-docs " mypy '
                f'panels-cats "unit-jmri test_x" layout-docs',
                HART_STEP_TIMINGS_LOG=str(log),
                SCHEMATIC_CACHE="",
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            text = log.read_text(encoding="utf-8")
        rows = [ln.split("\t") for ln in text.splitlines()]
        self.assertEqual({c[7] for c in rows}, {"check.sh"})
        self.assertEqual(len({c[0][:10] for c in rows}), 1)
        self.assertEqual(
            [tuple(c[2:6]) for c in rows],
            [
                ("mypy", "12", "ok", "cold"),
                ("panels-cats", "3", "failed", "cold"),
                ("layout-docs", "2", "skipped", "cold"),
            ],
        )

    def test_a_log_it_cannot_write_leaves_one_err_line_and_the_run_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache, jobs = Path(tmp) / "cache", Path(tmp) / "jobs"
            jobs.mkdir()
            for i in (0, 1):
                (jobs / f"{i}.rc").write_text("0\n", encoding="utf-8")
                (jobs / f"{i}.time").write_text("5\n", encoding="utf-8")
            # why: a folder under a plain file cannot be made by anyone; chmod 0o500 does not stop root (a cloud box)
            locked = Path(tmp) / "locked"
            locked.write_text("not a folder\n", encoding="utf-8")
            folder_log = Path(tmp) / "a-folder"
            folder_log.mkdir()
            try:
                for log, said in (
                    (locked / "sub" / "log.tsv", "cannot make the log's folder"),
                    (folder_log, "cannot append to"),
                ):
                    with self.subTest(said):
                        err = Path(tmp) / ".cache" / "hart" / "step-timings.err"
                        err.unlink(missing_ok=True)
                        r = self.bash(
                            f'step_timings_jobs "$PWD" "{jobs}" " ruff mypy " ruff mypy; echo rc=$?',
                            cwd=tmp,
                            HART_STEP_TIMINGS_LOG=str(log),
                            HART_CACHE_DIR=str(cache),
                        )
                        self.assertEqual((r.stdout, r.stderr), ("rc=0\n", ""))
                        lines = err.read_text(encoding="utf-8").splitlines()
                        self.assertEqual(len(lines), 1, lines)  # once per run, not once per job
                        when, runner, what = lines[0].split("\t")
                        self.assertRegex(when, TIME_RE)
                        self.assertEqual(runner, "check")
                        self.assertIn(said, what)
            finally:
                locked.unlink()

    def test_a_helper_that_does_not_source_leaves_an_err_line_and_make_panels_unchanged(self):
        guard = (ROOT / "tools/hosts/profile_tables_guard.sh").read_text(encoding="utf-8")
        fake = (
            '#!/bin/sh\ncase "$1" in */manifest.py) echo "step hands 1 --check python3 tools/x.py"; exit 0 ;; '
            "esac\nexit 0\n"
        )
        runs = {}
        for helper in ("good", "broken"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "repo"
                for rel, text in (
                    (
                        "jmri/build/schematic/build_panels.sh",
                        (ROOT / "jmri/build/schematic/build_panels.sh").read_text(encoding="utf-8"),
                    ),
                    ("tools/hosts/profile_tables_guard.sh", guard),
                    (
                        "factory/pipeline/step_timings.sh",
                        HELPER.read_text(encoding="utf-8")
                        if helper == "good"
                        else "step_timings_open() { :; }\nif then fi\n",
                    ),
                ):
                    (root / rel).parent.mkdir(parents=True, exist_ok=True)
                    (root / rel).write_text(text, encoding="utf-8")
                subprocess.run(["git", "init", "-q", str(root)], check=True)
                (Path(tmp) / "python3").write_text(fake, encoding="utf-8")
                (Path(tmp) / "python3").chmod(0o755)
                env = {
                    **{k: v for k, v in os.environ.items() if k != "HART_STEP_TIMINGS_LOG"},
                    "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
                    "HART_CACHE_DIR": f"{tmp}/cache",
                    "SCHEMATIC_CACHE": "",
                }
                r = subprocess.run(
                    ["bash", "jmri/build/schematic/build_panels.sh"], cwd=root, env=env, capture_output=True, text=True
                )
                cache = root / ".cache" / "hart"  # the log's home, not HART_CACHE_DIR
                runs[helper] = (
                    r.returncode,
                    re.sub(r"\d+ s\b", "N s", r.stdout),
                    r.stderr,
                    {p.name: p.read_text(encoding="utf-8") for p in cache.glob("step-timings.*")},
                )
        self.assertEqual(runs["good"][:3], runs["broken"][:3])
        self.assertEqual(runs["good"][0], 0, runs["good"])
        self.assertEqual(sorted(runs["good"][3]), ["step-timings.tsv"])
        self.assertEqual(sorted(runs["broken"][3]), ["step-timings.err"])
        self.assertRegex(
            runs["broken"][3]["step-timings.err"], r"^\S+\tpanels\tsource factory/pipeline/step_timings.sh failed\n$"
        )

    def test_an_old_log_is_cut_to_30_days_on_open_and_a_recent_one_is_left(self):
        def day(n):
            now = datetime.datetime.now(datetime.UTC)
            return (now - datetime.timedelta(days=n)).strftime("%Y-%m-%dT10:00:00Z")

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "step-timings.tsv"
            rows = [line(when=day(n)) for n in (40, 35, 29, 3)]
            log.write_text("\n".join(rows) + "\n", encoding="utf-8")
            r = self.bash('step_timings_open "$PWD" check', HART_STEP_TIMINGS_LOG=str(log))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(log.read_text(encoding="utf-8").splitlines(), rows[2:])
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["step-timings.tsv"])
            before = log.read_text(encoding="utf-8")
            self.bash('step_timings_open "$PWD" check', HART_STEP_TIMINGS_LOG=str(log))
            self.assertEqual(log.read_text(encoding="utf-8"), before)

    def test_the_log_and_its_err_stay_in_the_main_checkout_whatever_hart_cache_dir_says(self):
        with tempfile.TemporaryDirectory() as tmp:
            main, cache = Path(os.path.realpath(tmp)) / "repo", Path(tmp) / "cache"
            subprocess.run(["git", "init", "-q", str(main)], check=True)
            subprocess.run(
                ["git", "-C", str(main), "commit", "-q", "--allow-empty", "-m", "x"],
                check=True,
                env={
                    **os.environ,
                    "GIT_AUTHOR_NAME": "t",
                    "GIT_AUTHOR_EMAIL": "t@x.invalid",
                    "GIT_COMMITTER_NAME": "t",
                    "GIT_COMMITTER_EMAIL": "t@x.invalid",
                },
            )
            wt = Path(os.path.realpath(tmp)) / "wt"
            subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", str(wt)], check=True)
            r = self.bash(
                'step_timings_open "$PWD" panels; echo "$STEP_TIMINGS_LOG"; step_timing panels hands 1 ok warm; '
                "step_timings_err boom",
                cwd=wt,
                HART_CACHE_DIR=str(cache),
                HART_TIMINGS_HOST="",
            )
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            home = main / ".cache" / "hart"
            self.assertEqual(r.stdout.strip(), str(home / "step-timings.tsv"))
            self.assertEqual(sorted(p.name for p in home.iterdir()), ["step-timings.err", "step-timings.tsv"])
            self.assertFalse(cache.exists(), "nothing goes under HART_CACHE_DIR")
            hartlib.root.use("factory/agent", "factory/pipeline")
            import run_progress
            import timing_rows

            # the Python writer and readers name the same file
            with mock.patch.dict(os.environ, {"HART_CACHE_DIR": str(cache)}):
                os.environ.pop("HART_STEP_TIMINGS_LOG", None)
                want = timing_rows.paths.main_checkout() / ".cache/hart/step-timings.tsv"
                self.assertEqual(run_progress.store(), want)
                self.assertEqual(timing_rows.paths.timings_log(wt), home / "step-timings.tsv")

    def test_the_mode_is_the_real_schematic_cache_of_the_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache, full = Path(tmp) / "cache", Path(tmp) / "full"
            full.mkdir()
            (full / "x").write_text("", encoding="utf-8")
            probe = 'step_timings_cache_mode "$PWD"'
            cases = [
                ({"HART_CACHE_DIR": str(cache)}, "cold"),  # no schematic folder yet
                ({"HART_CACHE_DIR": str(cache), "SCHEMATIC_CACHE": ""}, "cold"),  # set and empty: off
                ({"HART_CACHE_DIR": str(cache), "SCHEMATIC_CACHE": str(full)}, "warm"),
            ]
            for env, want in cases:
                with self.subTest(env=env):
                    self.assertEqual(self.bash(probe, cwd=tmp, **env).stdout.strip(), want)
            (cache / "schematic").mkdir(parents=True)
            self.assertEqual(self.bash(probe, cwd=tmp, HART_CACHE_DIR=str(cache)).stdout.strip(), "cold")  # empty
            (cache / "schematic" / "a.pickle").write_text("", encoding="utf-8")
            self.assertEqual(self.bash(probe, cwd=tmp, HART_CACHE_DIR=str(cache)).stdout.strip(), "warm")

    def test_check_sh_jobs_take_the_mode_check_sh_read_as_it_started(self):
        with tempfile.TemporaryDirectory() as tmp:
            jobs, log, full = Path(tmp) / "jobs", Path(tmp) / "log.tsv", Path(tmp) / "full"
            jobs.mkdir()
            full.mkdir()
            (full / "x").write_text("", encoding="utf-8")
            for name, text in (("0.rc", "0"), ("0.time", "4"), ("0.log", "fine")):
                (jobs / name).write_text(text + "\n", encoding="utf-8")
            run = f'step_timings_jobs "$PWD" "{jobs}" " ruff " ruff'
            for script, want in ((run, "warm"), (f"STEP_TIMINGS_START_MODE=cold; {run}", "cold")):
                with self.subTest(want=want):
                    log.unlink(missing_ok=True)
                    r = self.bash(script, cwd=tmp, HART_STEP_TIMINGS_LOG=str(log), SCHEMATIC_CACHE=str(full))
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertEqual(log.read_text(encoding="utf-8").split("\t")[5], want)

    def test_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty, full = Path(tmp) / "empty", Path(tmp) / "full"
            empty.mkdir()
            full.mkdir()
            (full / "x").write_text("", encoding="utf-8")
            r = self.bash(
                f'step_timings_mode "{full}"; step_timings_mode "{empty}"; step_timings_mode ""; '
                f'step_timings_mode "{tmp}/none"',
                FULL="1",
            )
        self.assertEqual(r.stdout.split(), ["warm", "cold", "cold", "cold"])  # FULL=1 leaves a warm cache warm


if __name__ == "__main__":
    unittest.main()
