from __future__ import annotations

import unittest

from ci_pass_fixtures import SHARD_IDS, SLUG, FakeGitHub, GhRepoCase


class ShardNameTest(GhRepoCase):
    def test_shard_names_with_a_label_count(self) -> None:
        jobs = self.gh.jobs["jobs"]
        jobs[0]["name"] = "check shard 1/3: panels, hartlib tests, hosts tests"
        jobs[1]["name"] = "check shard 2/3: jmri tests, hosts tests, audit tests"
        rc, out = self.verdict()
        self.assertEqual(0, rc, out)
        read = [a[-1] for a in self.gh.calls if a[-1].endswith("/logs")]
        self.assertEqual([f"repos/{SLUG}/actions/jobs/{k}/logs" for k in SHARD_IDS.values()], read)
        logs = [a for a in self.gh.calls if a[-1].endswith("/logs")]
        self.assertTrue(
            all("--allow-escape-sequences" in a for a in logs), "gh api refuses a log with escapes without it"
        )

    def test_a_name_that_only_starts_like_a_shard_does_not_count(self) -> None:
        for name in (
            "check shard 3/3:",
            "check shard 3/3: ",
            "check shard 3/3 extra",
            "check shard 3/3x",
            "x check shard 3/3",
        ):
            with self.subTest(name=name):
                self.gh = FakeGitHub(self.sha)
                self.gh.jobs["jobs"][2]["name"] = name
                self.assert_runs_g4("hold the shards 1/3, 2/3: one is missing")

    def test_a_labelled_and_a_plain_job_for_one_shard_are_unreadable(self) -> None:
        self.gh.jobs["jobs"].append({**self.gh.jobs["jobs"][0], "id": 999, "name": "check shard 1/3: panels"})
        self.assert_runs_g4("hold two jobs named 'check shard 1/3...'", lead="CI record unreadable")


if __name__ == "__main__":
    unittest.main()
