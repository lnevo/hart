"""The unit jobs' declarations (factory/ci/unit_decls.py BY_KIND and EXTRA) name the files each suite reads,
not whole folders. For each narrowed declaration: a file the suite reads is covered, and a file beside it that the
suite does not read is not covered. The master lists the data checks' tests declare are the ones their sources name."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit", "factory/ci")
import changed_kind  # noqa: E402
import unit_decls  # noqa: E402
from hartlib import hand_tables  # noqa: E402

ENTITIES = hand_tables.ENTITIES.relative_to(ROOT).as_posix()
PROFILE_08 = "docs/jmri/speedmatching/profile-2026-11-08"  # the speed matching runs the jmri tests replay
PROFILE_13 = "docs/jmri/speedmatching/profile-2026-11-13"  # a later profile no test reads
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
    "unit-guards test_check_sh_tables": (("www/assets/layout/HART_le_schematic.png",), ("www/data/site.json",)),
    "unit-guards test_hart_tables_writers": (
        ("www/scripts/build_tables_browser.py",),
        ("www/scripts/share-cards.json",),
    ),
    "unit-guards test_helix_stl_index": (("www/scripts/build_helix_page.py",), ("www/scripts/provenance.json",)),
    "unit-guards test_jmri_process_patterns": (("ops/hart-ops/bin/rebuild_publications.sh",), (TRAINS, LCOS_NOTES)),
    "unit-guards test_manifest_scans": ((ENTITIES,), (LCOS_LOGIC,)),
    "unit-guards test_publish_draft": (("docs/ops/stations/barn.svg", "ops/hart-ops/data/crew.json"), (TRAINS,)),
    "unit-guards test_write_inventory": (("docs/wiring/LCOS_Layout_Inventory_v86.xlsx",), (LCOS_LOGIC,)),
    "unit-guards test_docs_index": ((), (LCOS_NOTES,)),
    "unit-guards test_name_copies": ((), (LCOS_NOTES, LCOS_LOGIC, TRAINS, f"{PROFILE_13}/profile.csv")),
    "unit-guards test_check_data": (
        (LCOS_LOGIC, "docs/wiring/lcos/lcos_signal_logic.columns.csv", TRAINS, ENTITIES),
        ("ops/hart-ops/docs/drift.md", "ops/packages/README.md"),
    ),
    "unit-guards test_check_fleet_gallery": ((LOCOS, "ops/hart-ops/data/image_metadata.csv"), (TRAINS,)),
    "unit-guards test_check_locos": ((LOCOS, "ops/hart-ops/data/loco_queue.csv", TRAINS), (LCOS_NOTES,)),
    "unit-guards test_check_roster": ((LOCOS,), ("ops/hart-ops/data/loco_queue.csv",)),
    "unit-guards test_check_json": (
        (
            "jmri/layouts/hart/data/schematic/panel_items.json",
            "jmri/layouts/hart/data/schematic/plan_overrides.json",
            "jmri/layouts/hart/data/schematic/preferences.json",
            "ops/hart-ops/operator_logos/party_logo_map.json",
            "www/data/gallery.json",
            "www/data/invites.json",
            "www/scripts/provenance.json",
            "www/scripts/published-files.json",
            "www/scripts/share-cards.json",
        ),
        ("www/data/site.json", "ops/hart-ops/data/crew.json"),
    ),
    "unit-hosts test_live_paths": ((), (LCOS_NOTES,)),
    "unit-hosts test_host_copies": (("ops/packages/README.md",), (TRAINS,)),
    "unit-hosts test_pull_tables": ((), (TRAINS,)),
    "unit-hosts test_roster_master": ((LOCOS,), (TRAINS,)),
    "unit-jmri test_speedmatch": ((f"{PROFILE_08}/block_events.csv",), (f"{PROFILE_13}/profile.csv",)),
    "unit-jmri test_infer_block_lengths": ((f"{PROFILE_08}/block_events.csv",), (f"{PROFILE_13}/profile.csv",)),
    "unit-jmri test_speedmatch_distance": (("docs/jmri/speedmatching/RUNBOOK.md",), (f"{PROFILE_13}/profile.csv",)),
    "unit-jmri test_speedmatch_dashboard": ((), (f"{PROFILE_13}/profile.csv",)),
    "unit-jmri test_speedmatch_publish_live": ((), (f"{PROFILE_13}/profile.csv",)),
    "unit-jmri test_speedmatch_site_export": (("www/ai/speed-runs.html",), (f"{PROFILE_13}/profile.csv",)),
    "unit-jmri test_speedmatch_speed_table": (
        (f"{PROFILE_08}/manual_laps.csv", f"{PROFILE_08}/results.csv"),
        (f"{PROFILE_08}/block_summary.csv",),
    ),
}


def load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec is not None and spec.loader is not None, rel
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NarrowedDeclarations(unittest.TestCase):
    d: changed_kind.Units

    @classmethod
    def setUpClass(cls) -> None:
        cls.d = changed_kind.load_units()

    def declared(self, job: str) -> tuple[str, ...]:
        pats = unit_decls.declared(job)
        assert pats is not None, job
        return pats

    def covered(self, job: str, path: str) -> bool:
        return any(self.d.covers(pat, path) for pat in self.declared(job))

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


class MasterLists(unittest.TestCase):
    """unit_decls.SIDECAR_MASTERS are the masters outside the unit jobs' code that the data
    checks' sources name: a new master there must join the declaration."""

    @staticmethod
    def outside_code(paths: list[str]) -> list[str]:
        cover = changed_kind.load_units().covers
        return sorted(p for p in set(paths) if not any(cover(pat, p) for pat in unit_decls.CODE))

    def test_the_sidecar_masters_are_check_data_s(self) -> None:
        check_data = load("check_data_for_declarations", "factory/repo/check_data.py")
        masters = [
            m.relative_to(ROOT).as_posix() for s in check_data.find_sidecars() for m in check_data.master_files(s)
        ]
        self.assertEqual(self.outside_code(masters), sorted(unit_decls.SIDECAR_MASTERS))

    def test_the_json_files_are_check_json_s(self) -> None:
        check_json = load("check_json_for_declarations", "factory/repo/check_json.py")
        declared = unit_decls.EXTRA["unit-guards test_check_json"]
        self.assertEqual(self.outside_code(list(check_json.SCHEMAS)), sorted(declared))


if __name__ == "__main__":
    unittest.main()
