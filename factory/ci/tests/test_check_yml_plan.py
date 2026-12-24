"""Lane L5 of wiki/projects/ci-trim.md."""

from __future__ import annotations

import unittest

from test_check_yml_caches import jobs, pyenv_key


def step(job: str, name: str) -> str:
    # why: one step's text, from its `- ` line (holding `name: <name>` or `id: <name>`) to the next step
    parts = job.split("\n      - ")
    found = [p for p in parts if f"name: {name}\n" in p + "\n" or f"id: {name}\n" in p + "\n"]
    if len(found) != 1:
        raise AssertionError(f"{len(found)} steps named {name!r}, not one")
    return found[0]


class SlimJoin(unittest.TestCase):
    def test_the_join_checks_out_factory_ci_alone_and_sets_up_no_python(self) -> None:
        check = jobs()["check"]
        self.assertIn("sparse-checkout: factory/ci", check)
        self.assertIn("filter: blob:none", check)
        self.assertIn("fetch-depth: 2", check)
        self.assertNotIn("setup-python", check)
        self.assertNotIn("factory/bin", check)
        for line in check.splitlines():
            if "python3 " in line:
                self.assertRegex(line, r"python3 factory/ci/(shards|green_tree|ci_wall)\.py")


class OneInstallCache(unittest.TestCase):
    def test_every_job_that_installs_restores_installed_packages_and_no_wheel_cache(self) -> None:
        for name, text in jobs().items():
            with self.subTest(job=name):
                self.assertNotIn("cache: pip", text)
                if "pip install -r ops/hart-ops/requirements-test.txt" in text:
                    self.assertIn("key: pyenv-", text)

    def test_the_saved_packages_hold_mypy_for_the_shards(self) -> None:
        warm = jobs()["pyenv-warm"]
        self.assertIn('pip install "mypy==$v"', warm)
        self.assertIn("pyenv-report-cards-mypy-", pyenv_key(warm))

    def test_the_docs_and_warm_jobs_share_the_key_pyenv_warm_saves(self) -> None:
        found = jobs()
        saved = pyenv_key(found["pyenv-warm"])
        for name in ("docs-light", "schematic-warm"):
            self.assertEqual(saved, pyenv_key(found[name]), name)


class ShardWeights(unittest.TestCase):
    def test_a_push_warns_on_stale_weights_in_a_job_nothing_waits_for(self) -> None:
        found = jobs()
        job = found["shard-weights"]
        self.assertIn("    if: github.event_name == 'push'\n", job)
        self.assertIn("    continue-on-error: true\n", job)
        self.assertNotIn("needs:", job)
        self.assertNotIn("Shard weights current", found["plan"])
        self.assertNotIn("shard-weights", found["check"])
        stale = step(job, "Shard weights current")
        self.assertIn('python3 factory/ci/shards.py stale "$logs"/*.log', stale)
        self.assertIn("::warning title=shard weights stale::", stale)


class ShuffledOrder(unittest.TestCase):
    def test_a_pull_request_gets_one_seed_the_shards_share(self) -> None:
        found = jobs()
        seed = step(found["plan"], "Test order seed")
        self.assertIn("if: github.event_name == 'pull_request'", seed)
        self.assertIn('echo "seed=$seed" >> "$GITHUB_OUTPUT"', seed)
        self.assertIn("test_seed: ${{ steps.seed.outputs.seed }}", found["plan"])
        self.assertIn("CHECK_TEST_SEED: ${{ needs.plan.outputs.test_seed }}", found["shard"])


if __name__ == "__main__":
    unittest.main()
