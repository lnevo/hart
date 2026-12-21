"""make ready's portal check on the golden gate's site: docs/pipeline-map/checks-and-remote.md, "make remote"."""

from __future__ import annotations

import os
import subprocess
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

hartlib.root.use("factory/pipeline", "factory/agent", "factory/audit/tests")
import ready_tools  # noqa: E402
import snapshot_golden as G  # noqa: E402
import snapshot_outputs as S  # noqa: E402
from ready_text import ReadyError  # noqa: E402
from test_snapshot_golden import git, write  # noqa: E402


class GoldenSite(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        self.commit({"a/src.txt": b"one\n", "www/index.html": b"<p>\n"})
        steps = (
            S.BuildStep("gen", ("sh", "-c", "mkdir -p out && cp a/src.txt out/a.txt"), inputs=("a/**",)),
            S.BuildStep(
                "site",
                ("sh", "-c", "mkdir -p {snapshot}/site && cp www/index.html {snapshot}/site/"),
                keep="site",
                inputs=("www/**",),
            ),
        )
        engine = self.tmp / "engine.py"
        engine.write_text("v1\n", encoding="utf-8")
        self.gate = G.Gate(self.tmp / "cache", S.Contract(), (engine,), S.Build(steps, outputs=lambda copy: []))

    def commit(self, files: dict[str, bytes]) -> str:
        write(self.repo, files)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "c")
        return git(self.repo, "rev-parse", "HEAD")

    def site(self) -> Path | None:
        return ready_tools.golden_site(self.repo, G, self.gate)

    def test_the_contract_names_the_site_step_and_folder_make_ready_reads(self) -> None:
        site = next(s for s in S.default_contract().steps if s.name == ready_tools.GOLDEN_SITE)
        self.assertEqual(ready_tools.GOLDEN_SITE, site.keep)

    def test_a_site_built_at_head_is_found(self) -> None:
        base = git(self.repo, "rev-parse", "HEAD")
        head = self.commit({"www/index.html": b"<p>two\n"})
        G.golden(self.repo, base, self.gate)
        found = self.site()
        self.assertEqual(G.entry(self.repo, head, self.gate.cache, self.gate.engine) / "site", found)
        assert found is not None
        self.assertEqual("<p>two\n", (found / "index.html").read_text(encoding="utf-8"))

    def test_a_site_step_reused_from_the_base_is_not_used(self) -> None:
        # why: the golden inputs said unchanged; the portal's wider inputs may not, so check.sh builds its own
        base = git(self.repo, "rev-parse", "HEAD")
        self.commit({"a/src.txt": b"two\n"})
        G.golden(self.repo, base, self.gate)
        self.assertIsNone(self.site())

    def test_no_cache_entry_for_head_is_no_site(self) -> None:
        self.assertIsNone(self.site())


class PortalOnGolden(unittest.TestCase):
    def setUp(self) -> None:
        self.site = Path("/cache/abcdef0123456789-e/site")
        self.ran: list[tuple[str, ...]] = []
        self.codes: dict[str, int] = {}

    def fake(self, argv: Any, **_kw: Any) -> subprocess.CompletedProcess[str]:
        if tuple(argv) == ready_tools.PORTAL_JOB:  # why: the manifest's job lines, the portal's among them
            return subprocess.CompletedProcess(argv, 0, "ruff python3 r.py\nportal python3 x/check.py\n", "")
        self.ran.append(tuple(argv))
        key = "inputs" if tuple(argv) == ready_tools.PORTAL_INPUTS else "dist" if "--dist" in argv else "check.sh"
        out = "1 site input changed" if key == "inputs" else "--- portal (60s)\n"
        return subprocess.CompletedProcess(argv, self.codes.get(key, 0), out, "")

    def portal(self, *sites: Path | None) -> str:
        left = list(sites)
        with mock.patch.object(ready_tools.subprocess, "run", self.fake):
            return ready_tools.default_portal(Path("."), lambda _repo: left.pop(0) if len(left) > 1 else left[0])

    def test_the_check_reads_the_golden_site_and_builds_nothing(self) -> None:
        line = self.portal(self.site)
        dist = (ready_tools.PY, "x/check.py", "--dist", str(self.site))
        self.assertEqual([ready_tools.PORTAL_INPUTS, dist], self.ran)
        self.assertEqual("portal build: passed on the golden gate's site build (abcdef012345)", line)

    def test_no_site_input_changed_skips_as_check_sh_does(self) -> None:
        self.codes["inputs"] = ready_tools.NO_SITE_INPUT
        line = self.portal(self.site)
        self.assertEqual([ready_tools.PORTAL_INPUTS], self.ran)
        self.assertEqual("portal build: portal skipped: 1 site input changed (PORTAL_CHECK=1 runs it)", line)

    def test_portal_check_1_runs_the_check_whatever_the_inputs_say(self) -> None:
        self.codes["inputs"] = ready_tools.NO_SITE_INPUT
        with mock.patch.dict(os.environ, {"PORTAL_CHECK": "1"}):
            line = self.portal(self.site)
        self.assertNotIn(ready_tools.PORTAL_INPUTS, self.ran)
        self.assertIn("passed on the golden gate's site build", line)

    def test_a_manifest_without_the_portal_job_falls_back_to_check_sh(self) -> None:
        def no_job(argv: Any, **kw: Any) -> subprocess.CompletedProcess[str]:
            if tuple(argv) == ready_tools.PORTAL_JOB:
                return subprocess.CompletedProcess(argv, 0, "ruff python3 r.py\n", "")
            return self.fake(argv, **kw)

        with mock.patch.object(ready_tools.subprocess, "run", no_job):
            line = ready_tools.default_portal(Path("."), lambda _repo: self.site)
        self.assertEqual(ready_tools.PORTAL.argv, self.ran[-1])
        self.assertEqual("portal build: portal (60s)", line)

    def test_a_failed_check_on_a_site_still_cached_stops_make_ready(self) -> None:
        self.codes["dist"] = 1
        with self.assertRaisesRegex(ReadyError, "portal build failed \\(1\\) on the golden site"):
            self.portal(self.site)
        self.assertNotIn(ready_tools.PORTAL.argv, self.ran)

    def test_a_site_pruned_during_the_check_falls_back_to_check_sh_s_build(self) -> None:
        self.codes["dist"] = 1
        line = self.portal(self.site, None)
        self.assertEqual(ready_tools.PORTAL.argv, self.ran[-1])
        self.assertEqual("portal build: portal (60s)", line)

    def test_the_real_manifest_names_the_portal_script_the_dist_check_runs(self) -> None:
        argv = ready_tools.portal_dist(Path("."), self.site)
        self.assertEqual(ready_tools.PY, argv[0])
        self.assertTrue(argv[1].endswith("check_portal_build.py"), argv)
        self.assertEqual(("--dist", str(self.site)), argv[-2:])

    def test_no_golden_site_runs_check_sh_s_portal_job(self) -> None:
        line = self.portal(None)
        self.assertEqual([ready_tools.PORTAL.argv], self.ran)
        self.assertEqual("portal build: portal (60s)", line)


if __name__ == "__main__":
    unittest.main()
