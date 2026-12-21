"""check.yml's caches: pip installs and the report cards' per-file cache, lane CI of wiki/projects/ci-repeat-work.md."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github/workflows/check.yml").is_file())
WORKFLOW = ROOT / ".github/workflows/check.yml"
NIGHTLY = ROOT / ".github/workflows/nightly.yml"
JOB = re.compile(r"^  ([\w-]+):\s*$")
REQUIREMENTS = ("requirements.txt", "ops/hart-ops/requirements-test.txt")
CARDS_KEY = "key: report-cards-${{ steps.ruff.outputs.pin }}-${{ github.sha }}"
CARDS_RESTORE = "restore-keys: report-cards-${{ steps.ruff.outputs.pin }}-"


def jobs(workflow: Path = WORKFLOW) -> dict[str, str]:
    out: dict[str, list[str]] = {}
    inside, name = False, ""
    for line in workflow.read_text(encoding="utf-8").splitlines():
        if line.startswith("jobs:"):
            inside = True
        elif inside and (m := JOB.match(line)):
            name = m.group(1)
            out[name] = []
        elif inside and name and not line.lstrip().startswith("#"):
            out[name].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


def pyenv_key(text: str) -> str:
    found = set(re.findall(r"key: (pyenv-[^\n]+)", text))
    if len(found) != 1:
        raise AssertionError(f"{len(found)} different pyenv keys in the job, not one")
    return found.pop()


def cache_steps(text: str) -> list[str]:
    # why: each step that names a pyenv key, from its `- ` line to the key
    return re.findall(r"      - (?:(?!\n      - ).)*?key: pyenv-", text, re.S)


class Caches(unittest.TestCase):
    def setUp(self) -> None:
        self.jobs = jobs()

    def test_every_pip_cache_is_keyed_on_both_requirements_files(self) -> None:
        for name, text in self.jobs.items():
            for block in re.findall(r"cache: pip\n((?:          .*\n?)+)", text + "\n"):
                with self.subTest(job=name):
                    for req in REQUIREMENTS:
                        self.assertIn(req, block)

    def test_the_installed_packages_cache_is_keyed_on_python_image_and_requirements(self) -> None:
        for name in ("shard", "report-cards", "report-cards-warm"):
            with self.subTest(job=name):
                key = pyenv_key(self.jobs[name])
                for part in ("steps.python.outputs.python-version", "env.ImageOS", *REQUIREMENTS):
                    self.assertIn(part, key)
                self.assertIn("pip install -r ops/hart-ops/requirements-test.txt", self.jobs[name])

    def test_a_pull_request_restores_the_packages_the_push_saved(self) -> None:
        self.assertEqual(pyenv_key(self.jobs["report-cards"]), pyenv_key(self.jobs["report-cards-warm"]))
        (cards,) = cache_steps(self.jobs["report-cards"])
        self.assertIn("actions/cache/restore@", cards)
        (warm,) = cache_steps(self.jobs["report-cards-warm"])
        self.assertIn("actions/cache@", warm)

    def test_a_pull_requests_shard_never_saves_the_packages(self) -> None:
        steps = cache_steps(self.jobs["shard"])
        saving = [st for st in steps if "actions/cache@" in st]
        restoring = [st for st in steps if "actions/cache/restore@" in st]
        self.assertEqual((1, 1), (len(saving), len(restoring)), steps)
        self.assertIn("if: github.event_name != 'pull_request'", saving[0])
        self.assertIn("if: github.event_name == 'pull_request'", restoring[0])

    def test_the_push_saves_the_per_file_cache_under_the_pull_requests_key_scheme(self) -> None:
        warm, cards = self.jobs["report-cards-warm"], self.jobs["report-cards"]
        for text in (warm, cards):
            self.assertIn(CARDS_KEY, text)
            self.assertIn(CARDS_RESTORE, text)
            self.assertIn("HART_REPORT_CARDS_CACHE: ${{ runner.temp }}/report-cards", text)
        self.assertIn("if: ${{ !cancelled() && github.event_name == 'push' }}", warm)
        self.assertIn("report_cards_gate.py --warm", warm)
        self.assertIn("report_cards_gate.py --ci", cards)

    def test_the_warm_job_cannot_change_a_verdict(self) -> None:
        warm = self.jobs["report-cards-warm"]
        self.assertRegex(warm, r"\n    continue-on-error: true\n")
        needs = re.search(r"needs: \[([^\]]*)\]", self.jobs["check"])
        assert needs is not None
        self.assertNotIn("report-cards-warm", needs.group(1))


class SchematicCacheKeys(unittest.TestCase):
    # why: entries are keyed on sys.version, so a cache key without it keeps hitting entries that all miss

    def test_every_schematic_cache_key_names_the_python_version_and_its_job_sets_the_id(self) -> None:
        seen = 0
        every = {**jobs(), **{f"nightly {k}": v for k, v in jobs(NIGHTLY).items()}}
        for name, text in every.items():
            keys = re.findall(r"key: (schematic-[^\n]+)", text)
            for key in keys:
                seen += 1
                with self.subTest(job=name, key=key[:40]):
                    self.assertIn("schematic-py${{ steps.python.outputs.python-version }}-", key)
                    self.assertIn("      - id: python\n        uses: actions/setup-python@", text)
            for fallback in re.findall(r"^\s+(schematic-[^\n]*-)$", text, re.M):
                with self.subTest(job=name, restore=fallback):
                    self.assertTrue(fallback.startswith("schematic-py${{ steps.python.outputs.python-version }}-"))
        self.assertEqual(6, seen)

    def test_every_schematic_cache_key_in_check_yml_is_the_same(self) -> None:
        found = set(re.findall(r"key: (schematic-[^\n]+)", WORKFLOW.read_text(encoding="utf-8")))
        self.assertEqual(1, len(found), found)


# why: one cold solve per run, not one per shard (lane JOB14 of wiki/projects/test-cleanup.md)
SCHEMATIC_STEP = re.compile(r"      - (?:(?!\n      - ).)*?path: \.cache/hart/schematic\n(?:(?!\n      - ).)*", re.S)


class SchematicWarmJob(unittest.TestCase):
    def setUp(self) -> None:
        self.jobs = jobs()

    def test_plan_looks_the_exact_key_up_without_a_download(self) -> None:
        plan = self.jobs["plan"]
        (step,) = SCHEMATIC_STEP.findall(plan)
        self.assertIn("- id: schematic\n", step)
        self.assertIn("actions/cache/restore@", step)
        self.assertIn("lookup-only: true", step)
        self.assertNotIn("restore-keys", step)
        self.assertIn("continue-on-error: true", step)
        self.assertIn("schematic_hit: ${{ steps.schematic.outputs.cache-hit }}", plan)
        # why: the steps before it keep the runner's own Python
        self.assertLess(plan.index("python3 factory/ci/shards.py labels"), plan.index("uses: actions/setup-python@"))

    def test_the_warm_job_runs_on_the_full_path_when_the_exact_key_missed(self) -> None:
        warm = self.jobs["schematic-warm"]
        self.assertIn("    needs: plan\n", warm)
        self.assertIn(
            "    if: (needs.plan.outputs.kind == 'full' || needs.plan.outputs.kind == 'passed')"
            " && needs.plan.outputs.schematic_hit != 'true'\n",
            warm,
        )
        self.assertRegex(warm, r"\n    continue-on-error: true\n")

    def test_the_warm_job_alone_saves_the_cache_on_the_full_path(self) -> None:
        restore, save = SCHEMATIC_STEP.findall(self.jobs["schematic-warm"])
        self.assertIn("actions/cache/restore@", restore)
        self.assertIn("restore-keys:", restore)
        self.assertIn("actions/cache/save@", save)
        self.assertIn("key: ${{ steps.schematic-cache.outputs.cache-primary-key }}", save)
        for name in self.jobs:
            if name not in ("schematic-warm", "docs-light"):  # why: docs-light saves on the light path only
                with self.subTest(job=name):
                    for step in SCHEMATIC_STEP.findall(self.jobs[name]):
                        self.assertNotRegex(step, r"actions/cache(/save)?@")
        (shard,) = SCHEMATIC_STEP.findall(self.jobs["shard"])
        self.assertIn("actions/cache/restore@", shard)
        self.assertNotIn("if:", shard)
        self.assertIn("restore-keys:", shard)

    def test_the_warm_job_saves_only_after_a_passing_warm_up(self) -> None:
        warm = self.jobs["schematic-warm"]
        step = warm_step(warm)
        self.assertIn("        id: warm\n", step)
        self.assertIn("|| { ok=false;", step)
        self.assertIn('echo "ok=$ok" >> "$GITHUB_OUTPUT"', step)
        (save,) = re.findall(
            r"      - name: Save the schematic cache under its exact key\n(?:(?!\n      - ).)*", warm, re.S
        )
        self.assertIn("if: steps.warm.outputs.ok == 'true'", save)
        self.assertLess(warm.index(WARM_NAME), warm.index("actions/cache/save@"))

    def test_the_warm_job_adds_the_merged_pull_requests_entries_before_it_warms(self) -> None:
        warm, shard = self.jobs["schematic-warm"], self.jobs["shard"]
        name = "- name: Schematic cache from the merged pull request"
        self.assertNotIn(name, shard)
        self.assertLess(warm.index("key: schematic-"), warm.index(name))
        self.assertLess(warm.index(name), warm.index(WARM_NAME))
        self.assertIn("SCHEMATIC_CACHE: ${{ github.workspace }}/.cache/hart/schematic", warm_step(warm))
        self.assertLess(warm.index("pip install -r ops/hart-ops/requirements-test.txt"), warm.index(WARM_NAME))

    def test_the_shards_wait_for_it_and_run_when_it_is_skipped_or_failed(self) -> None:
        shard = self.jobs["shard"]
        self.assertIn("    needs: [plan, schematic-warm]\n", shard)
        self.assertIn(
            "    if: ${{ !cancelled() && needs.plan.result == 'success' && needs.plan.outputs.kind == 'full' }}\n",
            shard,
        )
        self.assertNotIn("always()", shard.split("    steps:")[0])

    def test_the_warm_job_gives_no_verdict(self) -> None:
        needs = re.search(r"needs: \[([^\]]*)\]", self.jobs["check"])
        assert needs is not None
        self.assertNotIn("schematic-warm", needs.group(1))


# why: a missed exact key left test_panel_steps solving cold, 171 s against 1.7 s (wiki/projects/test-cleanup.md lane E)
WARM_NAME = "- name: Warm the schematic cache when its exact key missed"
WARM_RUN = "bash jmri/build/schematic/build_panels.sh --check > /tmp/warm.log 2>&1"


def warm_step(text: str) -> str:
    found = re.findall(r"      " + re.escape(WARM_NAME) + r"\n(?:(?!\n      - ).)*", text, re.S)
    if len(found) != 1:
        raise AssertionError(f"{len(found)} warm steps in the job, not one")
    return found[0]


class SchematicCacheWarm(unittest.TestCase):
    def test_every_job_that_runs_suites_on_the_cache_warms_it(self) -> None:
        jobs_ = ((WORKFLOW, "schematic-warm"), (WORKFLOW, "shard"), (WORKFLOW, "trim-measure"), (NIGHTLY, "order"))
        for workflow, name in jobs_:
            text = jobs(workflow)[name]
            with self.subTest(job=name):
                step = warm_step(text)
                self.assertIn(WARM_RUN, step)
                self.assertIn('SCHEMATIC_REQUIRED: "1"', step)
                ids = re.findall(r"steps\.([\w-]+)\.outputs\.cache-hit != 'true'", step)
                self.assertTrue(ids, step)
                for step_id in ids:
                    self.assertRegex(text, rf"id: {re.escape(step_id)}\n\s+uses: actions/cache(/restore)?@")
                self.assertLess(text.index("key: schematic-"), text.index(WARM_NAME))

    def test_trim_measure_installs_the_packages_before_the_warm_step(self) -> None:
        text = jobs()["trim-measure"]
        install = text.index("pip install -r ops/hart-ops/requirements-test.txt")
        self.assertLess(install, text.index(WARM_NAME))
        self.assertLess(text.index(WARM_NAME), text.index("trim_coverage.py"))

    def test_nightly_installs_the_packages_before_the_warm_step(self) -> None:
        text = jobs(NIGHTLY)["order"]
        self.assertLess(text.index("pip install -r ops/hart-ops/requirements-test.txt"), text.index(WARM_NAME))
        self.assertLess(text.index(WARM_NAME), text.index("random_order.py"))


class DocsLightJob(unittest.TestCase):
    # why: the docs and light checks run beside guards and report-cards, not after them (lane JOB16-2 of wiki/projects/test-cleanup.md)
    def setUp(self) -> None:
        self.jobs = jobs()

    def test_it_starts_after_plan_alone_and_only_on_the_docs_and_light_paths(self) -> None:
        job = self.jobs["docs-light"]
        self.assertIn("    needs: plan\n", job)
        self.assertIn("    if: needs.plan.outputs.kind == 'docs' || needs.plan.outputs.kind == 'light'\n", job)
        self.assertIn("bash factory/ci/docs_checks.sh", job)
        self.assertIn("bash factory/ci/light_checks.sh", job)

    def test_check_waits_for_it_and_requires_its_pass_on_those_paths_only(self) -> None:
        check = self.jobs["check"]
        needs = re.search(r"needs: \[([^\]]*)\]", check)
        assert needs is not None
        self.assertIn("docs-light", [n.strip() for n in needs.group(1).split(",")])
        self.assertIn("    if: always()\n", check)
        self.assertIn("DOCS_LIGHT: ${{ needs.docs-light.result }}", check)
        self.assertIn("full:success:success:skipped)", check)
        self.assertIn("docs:success:skipped:success|light:success:skipped:success)", check)
        self.assertNotIn("docs_checks.sh", check)
        self.assertNotIn("light_checks.sh", check)


if __name__ == "__main__":
    unittest.main()
