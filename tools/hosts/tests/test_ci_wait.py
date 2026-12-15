"""The deploy waits of docs/hosts/DEPLOY.md, G0c (ci_wait.py, site_wait.py)."""

from __future__ import annotations

import io
import json
import sys
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from ci_pass_fixtures import RUN_ID, SLUG, GhRepoCase, git
from hartlib import root

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/deploy")
    import ci_pass
    import ci_wait
    import site_wait

URL = f"https://github.com/{SLUG}/actions/runs/{RUN_ID}"


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0
        self.slept: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += max(s, 1.0)


class WaitCase(GhRepoCase):
    def answers(self, *runs: dict | None) -> None:
        # why: each poll reads the next answer (None: no run yet), the last one from then on
        replies = [
            {"total_count": 0, "workflow_runs": []}
            if r is None
            else {"total_count": 1, "workflow_runs": [self.gh.run(html_url=URL, **r)]}
            for r in runs
        ]
        real = self.gh.__call__

        def gh(args: list[str], timeout: int) -> str:
            self.gh.runs = replies.pop(0) if len(replies) > 1 else replies[0]
            return real(args, timeout)

        self.ask = gh

    def wait(self, limits: ci_wait.Limits = ci_wait.Limits()) -> tuple[bool, str, str, FakeClock]:
        clock = FakeClock()
        err = io.StringIO()
        with redirect_stderr(err):
            red, line = ci_wait.wait_for_main(
                self.sha, self.repo, self.ask, limits, ci_wait.Clock(clock.now, clock.sleep)
            )
        return red, line, err.getvalue(), clock


PENDING = {"status": "in_progress", "conclusion": None}


class PiWaitTest(WaitCase):
    def test_pending_then_success_goes_on(self) -> None:
        self.answers(PENDING, PENDING, {})
        red, line, err, clock = self.wait()
        self.assertFalse(red)
        self.assertEqual(f"main red check: main's push run for {self.sha[:12]} passed ({URL})", line)
        self.assertIn(f"waiting for main's push run for {self.sha[:12]}: it is in_progress ({URL})", err)
        self.assertEqual([ci_wait.POLL_SECONDS] * 2, clock.slept)

    def test_pending_then_failure_stops(self) -> None:
        self.answers(PENDING, {"conclusion": "failure"})
        red, line, _, _ = self.wait()
        self.assertTrue(red)
        self.assertTrue(line.startswith("STOP: main is red: "), line)

    def test_a_finished_run_is_not_waited_for(self) -> None:
        self.answers({})
        red, line, err, clock = self.wait()
        self.assertFalse(red)
        self.assertIn("passed", line)
        self.assertEqual(("", []), (err, clock.slept))

    def test_a_run_still_going_at_the_limit_stops(self) -> None:
        self.answers(PENDING)
        red, line, _, clock = self.wait(ci_wait.Limits(wait=600, poll=20, no_run=90))
        self.assertTrue(red)
        self.assertEqual(
            f"STOP: main's push run of .github/workflows/check.yml for {self.sha[:12]} is still in_progress after "
            f"10 min ({URL}). Nothing was sent to any host. Deploy again once it finishes "
            "(HART_CI_WAIT_MINUTES=<n> waits longer).",
            line,
        )
        self.assertEqual(600, clock.t)

    def test_no_run_waits_the_grace_then_goes_on(self) -> None:
        self.answers(None)
        red, line, err, clock = self.wait(ci_wait.Limits(wait=600, poll=20, no_run=90))
        self.assertFalse(red)
        self.assertEqual(
            f"main red check: no push run of check.yml on main for {self.sha[:12]} after 90 s; not blocking", line
        )
        self.assertIn("has not started yet", err)

    def test_a_run_that_appears_is_waited_for(self) -> None:
        self.answers(None, PENDING, {"conclusion": "cancelled"})
        red, line, _, _ = self.wait()
        self.assertTrue(red)
        self.assertIn("ended cancelled", line)

    def test_github_unreadable_does_not_block(self) -> None:
        self.answers(PENDING)
        self.gh.fail["/workflows/check.yml/runs"] = ci_pass.Unreadable("gh is not installed")
        red, line, _, _ = self.wait()
        self.assertFalse(red)
        self.assertEqual("main red check: could not ask GitHub (gh is not installed); not blocking", line)

    def test_the_cli_exits_4_on_a_stop_and_0_otherwise(self) -> None:
        for runs, rc in (((PENDING, {"conclusion": "timed_out"}), 4), (({},), 0)):
            with self.subTest(rc=rc):
                self.answers(*runs)
                clock = FakeClock()
                out = io.StringIO()
                with redirect_stdout(out), redirect_stderr(io.StringIO()):
                    got = ci_wait.main(
                        ["--commit", self.sha], self.repo, self.ask, ci_wait.Clock(clock.now, clock.sleep)
                    )
                self.assertEqual(rc, got, out.getvalue())

    def test_a_bad_commit_or_call_does_not_block(self) -> None:
        for argv in (["--commit", "abc"], ["--nope"]):
            with self.subTest(argv=argv):
                out = io.StringIO()
                with redirect_stdout(out), redirect_stderr(io.StringIO()):
                    self.assertEqual(0, ci_wait.main(argv, self.repo, self.gh))
                self.assertIn("not blocking", out.getvalue())


class SiteKindTest(unittest.TestCase):
    OLD = frozenset({"www/data/speedmatch/runs", "www/data", "www"})

    def kind(self, path: str, added: bool = False) -> str | None:
        return site_wait.kind(site_wait.Change(path, added), self.OLD)

    def test_the_deploy_script_and_its_gate_wait(self) -> None:
        for path in (
            "www/scripts/deploy_hartrailroad.sh",
            "tools/hosts/deploy/ci_pass.py",
            "tools/hosts/deploy/site_wait.py",
            "www/scripts/check_portal_build.py",
        ):
            self.assertEqual(site_wait.GATE, self.kind(path), path)

    def test_page_and_data_builders_wait(self) -> None:
        for path in (
            "www/scripts/prepare_site.py",
            "www/scripts/portal_nojs.py",
            "www/scripts/build_exam_answers.js",
            "ops/hart-ops/card_pipeline/site_gallery.py",
        ):
            self.assertEqual(site_wait.BUILDER, self.kind(path), path)

    def test_server_config_waits(self) -> None:
        for path in ("www/.htaccess", "www/robots.txt", "www/sitemap.xml", "www/remote/api.php", "www/_headers"):
            self.assertEqual(site_wait.SERVER, self.kind(path), path)

    def test_a_new_data_feed_waits(self) -> None:
        self.assertEqual(site_wait.FEED, self.kind("www/data/new-feed.json", added=True))
        self.assertEqual(site_wait.FEED, self.kind("www/newfeed/items.xml", added=True))

    def test_a_new_entry_in_a_feed_or_an_edit_to_one_does_not_wait(self) -> None:
        self.assertIsNone(self.kind("www/data/speedmatch/runs/r37.json", added=True))
        self.assertIsNone(self.kind("www/data/crew.json"))

    def test_wording_styles_images_pages_docs_wiki_and_media_never_wait(self) -> None:
        for path in (
            "www/about/index.html",
            "www/css/site.css",
            "www/assets/share/card.png",
            "www/index.html",
            "docs/hosts/DEPLOY.md",
            "wiki/home.md",
            "media/photos/a.jpg",
            "www/scripts/tests/test_deploy_script.py",
            "www/scripts/layout_docs_labels.csv",
        ):
            self.assertIsNone(self.kind(path, added=True), path)

    def test_every_generator_that_writes_www_data_is_listed(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("pq", ci_pass.ROOT / "factory/repo/pipeline_query.py")
        assert spec and spec.loader
        pq = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pq)
        graph = pq.load_graph(pq.BUILD.GRAPH)
        nodes = {n["id"]: n for n in graph["nodes"]}
        writers = {
            nodes[e["from"]]["path"]
            for e in graph["edges"]
            if (nodes[e["to"]].get("path") or "").startswith("www/data")
            and nodes[e["from"]]["kind"] == "generator"
            and nodes[e["from"]].get("path")
        }
        self.assertTrue(writers)
        missing = sorted(p for p in writers if site_wait.kind(site_wait.Change(p), frozenset()) != site_wait.BUILDER)
        self.assertEqual([], missing, "add them to site_wait.BUILDER_PATHS")


class SiteNeedsWaitTest(GhRepoCase):
    def commit(self, files: dict[str, str]) -> str:
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text, encoding="utf-8")
        git(self.repo, "add", *files)
        git(self.repo, "commit", "-q", "-m", "change")
        return git(self.repo, "rev-parse", "HEAD")

    def manifest(self, commit: str | None) -> Path:
        path = self.repo / ".deploy-manifest.json"
        path.write_text(json.dumps({"deploy": {"commit": commit}} if commit else {}), encoding="utf-8")
        return path

    def test_page_text_since_the_last_deploy_does_not_wait(self) -> None:
        base = self.commit({"www/about/index.html": "a\n", "www/data/crew.json": "{}\n"})
        head = self.commit({"www/about/index.html": "b\n", "www/css/x.css": "a{}\n", "www/data/crew.json": "[]\n"})
        wait, why = ci_wait.site_needs_wait(self.repo, head, self.manifest(base))
        self.assertFalse(wait, why)
        self.assertIn(f"none of the 3 path(s) changed since the last deploy ({base[:12]})", why)

    def test_a_builder_or_a_new_feed_since_the_last_deploy_waits(self) -> None:
        base = self.commit({"www/data/crew.json": "{}\n"})
        head = self.commit({"www/scripts/prepare_site.py": "\n", "www/data/new.json": "{}\n"})
        wait, why = ci_wait.site_needs_wait(self.repo, head, self.manifest(base))
        self.assertTrue(wait)
        self.assertIn("www/data/new.json (a new data feed)", why)
        self.assertIn("www/scripts/prepare_site.py (code that builds pages or data)", why)

    def test_no_record_of_the_last_deploy_waits(self) -> None:
        for commit in (None, "f" * 40):
            with self.subTest(commit=commit):
                wait, _ = ci_wait.site_needs_wait(self.repo, self.sha, self.manifest(commit))
                self.assertTrue(wait)

    def test_the_cli_without_a_need_asks_once_and_does_not_wait_for_a_pending_run(self) -> None:
        self.gh.runs = {"total_count": 1, "workflow_runs": [self.gh.run(**PENDING)]}
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            rc = ci_wait.main(["--commit", self.sha, "--site", str(self.manifest(self.sha))], self.repo, self.gh)
        self.assertEqual(0, rc)
        self.assertIn("not waiting for it, not blocking", out.getvalue())
        self.assertEqual(1, len(self.gh.calls))


if __name__ == "__main__":
    unittest.main()
