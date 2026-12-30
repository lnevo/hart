"""The unit jobs' declarations (factory/ci/unit_decls.py BY_KIND) name the files each suite reads,
not whole folders. For each narrowed declaration: a file the suite reads is covered, and a file beside it that the
suite does not read is not covered."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci", "factory/pipeline")
import unit_decls  # noqa: E402
from manifest import covers  # noqa: E402

LCOS_LOGIC = "docs/wiring/lcos/lcos_signal_logic.csv"  # an LCOS master with a sidecar
LCOS_NOTES = "docs/wiring/lcos/lcos_signal_plan_notes.csv"
TRAINS = "ops/hart-ops/data/trains.csv"
LOCOS = "ops/hart-ops/data/locos.csv"
CREW = "ops/hart-ops/data/crew.json"  # the crew master

# job -> (files it reads, files beside them it does not read): each a tracked file, from a traced run of the job
CASES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "unit-portal": (
        ("ops/hart-ops/data/industries.csv", "docs/ops/schematic-system-draft.svg"),
        (TRAINS, LCOS_LOGIC, LCOS_NOTES),
    ),
    "unit-hart-ops": (
        (
            "ops/hart-ops/data/image_metadata.csv",
            "ops/hart-ops/data/OperationsCarRoster.xml",
            LOCOS,
            "ops/hart-ops/operator_logos/party_logo_map.json",
            "ops/hart-ops/requirements-test.txt",
            "docs/ops/HART Railroad Scale Operating Instructions.docx",
            "www/data/crew.json",
        ),
        (LCOS_NOTES, LCOS_LOGIC, TRAINS, "ops/packages/README.md", "www/data/site.json"),
    ),
    "unit-schematic": (
        (
            CREW,
            "ops/hart-ops/data/industries.csv",
            "ops/hart-ops/publications/crew_master.py",
            "docs/ops/stations/barn.svg",
            "www/data/publications.json",
            "www/crew/maps/barn/index.html",
        ),
        (TRAINS, "ops/hart-ops/data/image_metadata.csv", "www/data/site.json"),
    ),
    "unit-anyrail": (("www/build/track-plan.html",), (LCOS_NOTES,)),
}


class NarrowedDeclarations(unittest.TestCase):
    def declared(self, job: str) -> tuple[str, ...]:
        pats = unit_decls.declared(job)
        assert pats is not None, job
        return pats

    def covered(self, job: str, path: str) -> bool:
        return any(covers(pat, path) for pat in self.declared(job))

    def test_the_examples_are_tracked_files(self) -> None:
        examples = tuple(p for reads, unread in CASES.values() for p in (*reads, *unread))
        for path in examples:
            with self.subTest(path=path):
                self.assertTrue((ROOT / path).is_file(), path)

    def test_each_hart_ops_data_name_is_a_file(self) -> None:
        """A renamed or removed master left in UNIT_HART_OPS_DATA would match nothing."""
        for name in unit_decls.UNIT_HART_OPS_DATA:
            with self.subTest(name=name):
                self.assertTrue((ROOT / "ops/hart-ops/data" / name).is_file(), name)

    def test_each_job_covers_what_it_reads_and_not_the_files_beside_them(self) -> None:
        for job, (reads, unread) in CASES.items():
            with self.subTest(job=job):
                self.assertEqual([], [p for p in reads if not self.covered(job, p)], "read but not declared")
                self.assertEqual([], [p for p in unread if self.covered(job, p)], "declared but not read")


if __name__ == "__main__":
    unittest.main()
