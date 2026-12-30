from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci", "factory/pipeline")
import changed_kind  # noqa: E402
import unit_decls  # noqa: E402
from manifest import covers  # noqa: E402

FOLDERS = {folder: job for folder, job in unit_decls.TEST_FOLDERS.items() if job}
LOCAL = {
    "unit-hosts",
    "unit-guards",
    "unit-jmri",
    "unit-jmri-scripts",
    "unit-mimic",
}  # CI selects none of these by its reads
# why: archived code; check.sh does not run it
NOT_RUN = {"archive/code/wiring-refresh/tests"}
PER_FILE = ("jmri/build/schematic/tests",)


def jobs(root: Path = ROOT) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for folder, kind in FOLDERS.items():
        if kind in LOCAL:
            continue
        files = sorted(p.relative_to(root).as_posix() for p in (root / folder).rglob("test*.py"))
        if folder in PER_FILE:
            for f in files:
                out[f"{kind} {Path(f).stem}"] = [f]
        else:
            out[kind] = files
    return out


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
    def undeclared(self, root: Path) -> list[str]:
        missing = []
        folder_jobs = jobs(root)
        imports = changed_kind.import_closures((f for files in folder_jobs.values() for f in files), root)
        for name, files in folder_jobs.items():
            pats = unit_decls.declared(name)
            assert pats is not None, f"{name}: unit_decls gives every unit_folders.csv kind CODE"
            for f in files:
                missing += [
                    f"{name}: {f} imports {mod}" for mod in sorted(imports[f]) if not any(covers(p, mod) for p in pats)
                ]
        return missing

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

    def test_every_line_of_the_solo_list_names_a_tracked_test_file_of_its_kind(self) -> None:
        tracked = set(
            subprocess.run(
                ["git", "ls-files", "*/tests/test*.py"], cwd=ROOT, capture_output=True, text=True, check=True
            ).stdout.split()
        )
        folder_of = {kind: folder for folder, kind in FOLDERS.items() if kind not in LOCAL}
        lines = [
            x for x in (ROOT / "factory/ci/unit_solo.txt").read_text(encoding="utf-8").splitlines() if x[:1] != "#"
        ]
        self.assertTrue(lines)
        self.assertEqual(len(lines), len(set(lines)), "a line twice")
        for line in lines:
            with self.subTest(line=line):
                kind, _, stem = line.partition(" ")
                self.assertIn(f"{folder_of[kind]}/{stem}.py", tracked)

    def test_one_list_of_test_folders_feeds_the_runners_and_the_declarations(self) -> None:
        self.assertEqual(sorted(set(unit_decls.TEST_FOLDERS) - set(FOLDERS)), [])

    def test_every_job_in_the_folder_list_is_a_job_check_sh_runs(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        self.assertEqual([], unknown_jobs(FOLDERS, text), "a job in factory/ci/unit_folders.csv is a check.sh job")
        csv_kinds = {job.split(" ", 1)[0] for job in FOLDERS.values()}
        self.assertEqual(set(), unit_decls.LISTED_KINDS - csv_kinds, "a BY_KIND key is a kind in unit_folders.csv")

    def test_a_misspelt_job_in_the_folder_list_is_found(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        self.assertEqual(["tools/hosts/tests: unit-hosst"], unknown_jobs({"tools/hosts/tests": "unit-hosst"}, text))
        self.assertEqual(
            ["ops/lib/hartops/tests: unit-hartlib op"],
            unknown_jobs({"ops/lib/hartops/tests": "unit-hartlib op"}, text),
        )

    def test_a_listed_kind_with_no_reads_of_its_own_reads_the_code(self) -> None:
        self.assertEqual(unit_decls.BY_KIND["unit-mimic"], unit_decls.CODE)
        self.assertIn("ops/hart-ops/card_pipeline/**/*", unit_decls.BY_KIND["unit-cats"])

    def test_every_imported_module_is_declared(self) -> None:
        self.assertEqual([], self.undeclared(ROOT), "declare each in factory/ci/unit_decls.py (BY_KIND or EXTRA)")

    def test_an_undeclared_import_is_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs/wiring/scripts/tests").mkdir(parents=True)
            (root / "www/scripts").mkdir(parents=True)
            (root / "www/scripts/thing.py").write_text("", encoding="utf-8")
            (root / "docs/wiring/scripts/tests/test_x.py").write_text("import www.scripts.thing\n", encoding="utf-8")
            self.assertEqual(
                ["unit-wiring: docs/wiring/scripts/tests/test_x.py imports www/scripts/thing.py"], self.undeclared(root)
            )

    def test_an_undeclared_import_of_a_shared_test_helper_is_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs/wiring/scripts/tests").mkdir(parents=True)
            (root / "factory/audit/tests").mkdir(parents=True)
            (root / "factory/audit/tests/no_such_helper.py").write_text("", encoding="utf-8")
            (root / "docs/wiring/scripts/tests/test_x.py").write_text(
                "from no_such_helper import shared\n", encoding="utf-8"
            )
            self.assertEqual(
                ["unit-wiring: docs/wiring/scripts/tests/test_x.py imports factory/audit/tests/no_such_helper.py"],
                self.undeclared(root),
            )


if __name__ == "__main__":
    unittest.main()
