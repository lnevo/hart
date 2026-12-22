"""make land's site deploy and red notice rules: wiki/projects/timings.md, lane speed-land-wait."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import land_case  # noqa: E402
from land_case import LAND, MERGE, FakeGitHub, lander, push_run  # noqa: E402

hartlib.root.use("factory/agent")
import land_merged  # noqa: E402
import land_site as SITE  # noqa: E402

setUpModule, tearDownModule = land_case.setUpModule, land_case.tearDownModule
LIVE = LAND.load_tool(land_case.ROOT / "tools/hosts/live_paths.py", "live_paths")


class Events:
    def __init__(self) -> None:
        self.notices: list[dict[str, Any]] = []

    def append(self, kind: str, text: str, **fields: Any) -> None:
        self.notices.append({"kind": kind, "text": text, **fields})


class Host:
    # why: the main checkout's git and the deploy script, recorded; nothing deploys

    def __init__(self, head: str = MERGE, deploy_code: int = 0, fetched: str = "") -> None:
        self.head, self.deploy_code, self.calls = head, deploy_code, list[list[str]]()
        self.fetched = fetched  # why: origin/main after a fetch; empty keeps it at head

    def __call__(self, args: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(args))
        if args[0] == "git":
            if "fetch" in args and self.fetched:
                self.head = self.fetched
            return subprocess.CompletedProcess(args, 0, self.head + "\n", "")
        return subprocess.CompletedProcess(args, self.deploy_code, "", "holder: hart-x" if self.deploy_code else "")

    def deploys(self) -> list[list[str]]:
        return [c for c in self.calls if c[0] != "git"]


class SiteDeploy(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.events = Events()

    def deploy(self, host: Host, files: list[str]) -> str:
        site = SITE.SiteDeploy(self.tmp / "main", self.events, run=host, state=self.tmp / "state")
        return site(12, MERGE, files)

    def test_a_green_site_change_deploys_once_with_no_flags(self) -> None:
        host = Host()
        line = self.deploy(host, ["www/index.html", "wiki/home.md"])
        self.assertIn("deployed", line)
        self.assertEqual([["bash", str(self.tmp / "main" / SITE.SCRIPT)]], host.deploys())

    def test_a_tests_only_www_change_does_not_deploy(self) -> None:
        host = Host()
        self.assertEqual("", self.deploy(host, ["www/scripts/tests/test_x.py"]))
        self.assertEqual([], host.calls)

    def test_a_held_lock_skips_and_the_next_land_deploys_it(self) -> None:
        line = self.deploy(Host(deploy_code=SITE.LOCK_HELD), ["www/index.html"])
        self.assertIn("another deploy holds the lock", line)
        self.assertEqual([], self.events.notices)
        host = Host()
        self.assertIn("deployed", self.deploy(host, ["factory/x.py"]))
        self.assertEqual(1, len(host.deploys()))
        self.assertEqual("", self.deploy(Host(), ["factory/x.py"]))

    def test_main_moving_during_the_deploy_is_a_skip_not_a_failure(self) -> None:
        line = self.deploy(Host(deploy_code=1, fetched="f" * 40), ["www/index.html"])
        self.assertIn("origin/main moved", line)
        self.assertEqual([], self.events.notices)
        self.assertFalse((self.tmp / "state" / "failed").exists())
        self.assertIn("deployed", self.deploy(Host(), ["wiki/home.md"]))

    def test_a_failed_deploy_sends_one_notice_and_is_not_retried_on_that_head(self) -> None:
        host = Host(deploy_code=1)
        self.assertIn("FAILED", self.deploy(host, ["www/index.html"]))
        self.assertIn("not retried", self.deploy(host, ["www/index.html"]))
        self.assertEqual(1, len(host.deploys()))
        self.assertEqual(
            [(SITE.TRIGGER, f"{SITE.TRIGGER}:{MERGE}")], [(n["trigger"], n["key"]) for n in self.events.notices]
        )
        self.assertIn(["git", "-C", str(self.tmp / "main"), "fetch", "--quiet", "origin", "main"], host.calls)

    def test_a_main_checkout_past_the_merge_leaves_it_to_the_next_land(self) -> None:
        host = Host(head="e" * 40)
        self.assertIn("next green land job deploys it", self.deploy(host, ["www/index.html"]))
        self.assertEqual([], host.deploys())
        later = Host()
        self.assertIn("deployed", self.deploy(later, ["factory/agent/land.py"]))
        self.assertEqual(1, len(later.deploys()))

    def test_layout_hosts_are_never_started(self) -> None:
        host = Host()
        self.deploy(host, ["www/index.html", "jmri/layouts/hart/output/tables.xml", "tools/hosts/pi/x.sh"])
        self.assertTrue(all("sync_hart_package" not in " ".join(c) for c in host.calls), host.calls)
        self.assertEqual(1, len(host.deploys()))


class TheJobRunsItOnlyOnGreen(unittest.TestCase):
    def job(self, gh: FakeGitHub) -> list[tuple[int, str]]:
        called: list[tuple[int, str]] = []
        lnd = lander(gh, site=lambda n, sha, files: called.append((n, sha)) or "site deploy: deployed")
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            LAND.run_job(lnd, 12, log_dir=Path(tmp))
        return called

    def test_green_deploys_red_does_not(self) -> None:
        self.assertEqual([(12, MERGE)], self.job(FakeGitHub()))
        self.assertEqual([], self.job(FakeGitHub(push_runs=[[push_run("completed", "failure")]])))


class RedNotice(unittest.TestCase):
    def test_a_cancelled_run_raises_no_notice(self) -> None:
        why = land_merged.red_notice(lambda a: "[]", {"databaseId": 90, "conclusion": "cancelled"})
        self.assertIn("not a failure", why)

    def test_main_already_red_raises_no_second_notice(self) -> None:
        runs = [{"databaseId": 91, "conclusion": "failure"}, {"databaseId": 90, "conclusion": "failure"}]
        why = land_merged.red_notice(lambda a: json.dumps(runs), {"databaseId": 91, "conclusion": "failure"})
        self.assertIn("already red since run 90", why)

    def test_the_first_red_raises_it(self) -> None:
        runs = [{"databaseId": 91, "conclusion": "failure"}, {"databaseId": 90, "conclusion": "success"}]
        self.assertEqual(
            "", land_merged.red_notice(lambda a: json.dumps(runs), {"databaseId": 91, "conclusion": "failure"})
        )


class LivePaths(unittest.TestCase):
    def test_tests_do_not_count_as_live(self) -> None:
        listed = LIVE.shipped()
        self.assertFalse(LIVE.live("tools/hartlib/src/hartlib/layout/tests/test_x.py", listed))
        self.assertTrue(LIVE.live("tools/hartlib/src/hartlib/root.py", listed))
        self.assertTrue(LIVE.live("jmri/layouts/hart/output/tables.xml", listed))
        self.assertFalse(LIVE.live("www/index.html", listed))


if __name__ == "__main__":
    unittest.main()
