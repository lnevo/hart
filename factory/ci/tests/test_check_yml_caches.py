"""check.yml's caches: pip installs and the report cards' per-file cache, lane CI of wiki/projects/ci-repeat-work.md."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github/workflows/check.yml").is_file())
WORKFLOW = ROOT / ".github/workflows/check.yml"
JOB = re.compile(r"^  ([\w-]+):\s*$")
REQUIREMENTS = ("requirements.txt", "ops/hart-ops/requirements-test.txt")
CARDS_KEY = "key: report-cards-${{ steps.ruff.outputs.pin }}-${{ github.sha }}"
CARDS_RESTORE = "restore-keys: report-cards-${{ steps.ruff.outputs.pin }}-"


def jobs() -> dict[str, str]:
    out: dict[str, list[str]] = {}
    inside, name = False, ""
    for line in WORKFLOW.read_text(encoding="utf-8").splitlines():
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
        self.assertIn("if: github.event_name == 'push'", warm)
        self.assertIn("report_cards_gate.py --warm", warm)
        self.assertIn("report_cards_gate.py --ci", cards)

    def test_the_warm_job_cannot_change_a_verdict(self) -> None:
        warm = self.jobs["report-cards-warm"]
        self.assertRegex(warm, r"\n    continue-on-error: true\n")
        needs = re.search(r"needs: \[([^\]]*)\]", self.jobs["check"])
        assert needs is not None
        self.assertNotIn("report-cards-warm", needs.group(1))


class SchematicCacheKeys(unittest.TestCase):
    """Entries hold sys.version in their key: a cache key without the Python version keeps hitting a cache whose
    entries all miss, and is never saved again (CI waste report, item 1)."""

    def test_every_schematic_cache_key_names_the_python_version_and_its_job_sets_the_id(self) -> None:
        seen = 0
        for name, text in jobs().items():
            keys = re.findall(r"key: (schematic-[^\n]+)", text)
            for key in keys:
                seen += 1
                with self.subTest(job=name, key=key[:40]):
                    self.assertIn("schematic-py${{ steps.python.outputs.python-version }}-", key)
                    self.assertIn("      - id: python\n        uses: actions/setup-python@", text)
            for fallback in re.findall(r"^\s+(schematic-[^\n]*-)$", text, re.M):
                with self.subTest(job=name, restore=fallback):
                    self.assertTrue(fallback.startswith("schematic-py${{ steps.python.outputs.python-version }}-"))
        self.assertEqual(4, seen)


if __name__ == "__main__":
    unittest.main()
