from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import unit_decls  # noqa: E402

FOLDERS = {folder: job for folder, job in unit_decls.TEST_FOLDERS.items() if job}
# why: archived code; check.sh does not run it
NOT_RUN = {"archive/code/wiring-refresh/tests"}


def queued_pairs(check_sh: str) -> set[tuple[str, str]]:
    """The (folder, job) pairs check.sh queues: a folder is one job, or its kind's files (unit_files), or a unit call."""
    jmri = re.search(r"^JMRI_TESTS=(\S+)$", check_sh, re.M)
    pairs = set()
    for kind, folder in re.findall(r"^\s*unit_(?:folder|files) (unit-[\w-]+) (\S+)", check_sh, re.M):
        pairs.add((jmri[1] if jmri and folder == '"$JMRI_TESTS"' else folder, kind))
    for job, folder in re.findall(
        r'^\s*unit "?(unit-[\w-]+(?: [a-z_]\w*)?)\b[^\n]*?discover -b -q -s (\S+)', check_sh, re.M
    ):
        pairs.add((folder, job))
    return {(f, j) for f, j in pairs if "$" not in f}


def unknown_jobs(folders: dict[str, str], check_sh: str) -> list[str]:
    pairs = queued_pairs(check_sh)
    return [f"{folder}: {job}" for folder, job in folders.items() if (folder, job) not in pairs]


class UnitImportsTest(unittest.TestCase):
    def test_every_tracked_test_folder_runs_or_says_why_not(self) -> None:
        listed = subprocess.run(
            ["git", "ls-files", "*/tests/test*.py"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.split()
        folders = {str(Path(p).parent) for p in listed if not p.startswith(("external/", "reference/"))}
        known = set(unit_decls.TEST_FOLDERS) | NOT_RUN
        self.assertEqual(sorted(folders - known), [])
        self.assertEqual(sorted(known - folders), [])

    def test_check_sh_runs_no_test_folder_this_does_not_know(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        self.assertEqual(set(FOLDERS.items()), queued_pairs(text), "a folder and its job are a row of unit_folders.csv")

    def test_a_folder_given_another_folders_kind_is_found(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        swapped = {**FOLDERS, "tools/hosts/tests": "unit-guards", "factory/audit/tests": "unit-hosts"}
        self.assertEqual(
            ["tools/hosts/tests: unit-guards", "factory/audit/tests: unit-hosts"], unknown_jobs(swapped, text)
        )

    def test_one_list_of_test_folders_feeds_the_runners_and_the_declarations(self) -> None:
        self.assertEqual(sorted(set(unit_decls.TEST_FOLDERS) - set(FOLDERS)), [])

    def test_every_job_in_the_folder_list_is_a_job_check_sh_runs(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        self.assertEqual([], unknown_jobs(FOLDERS, text), "a job in factory/ci/unit_folders.csv is a check.sh job")

    def test_a_misspelt_job_in_the_folder_list_is_found(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        self.assertEqual(["tools/hosts/tests: unit-hosst"], unknown_jobs({"tools/hosts/tests": "unit-hosst"}, text))
        self.assertEqual(
            ["ops/lib/hartops/tests: unit-hartlib op"],
            unknown_jobs({"ops/lib/hartops/tests": "unit-hartlib op"}, text),
        )


if __name__ == "__main__":
    unittest.main()
