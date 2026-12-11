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
_spec = importlib.util.spec_from_file_location("check_boundaries", ROOT / "factory/audit/check_boundaries.py")
assert _spec is not None and _spec.loader is not None
CB = importlib.util.module_from_spec(_spec)
sys.modules["check_boundaries"] = CB
_spec.loader.exec_module(CB)
D = CB.domains
import boundary_writes as W  # noqa: E402

TRACKED = (
    "a/make.py",
    "a/out.json",
    "a/shared/own.txt",
    "a/shared/theirs.txt",
    "b/make.py",
    "b/out.json",
    "c/run.py",
    "archive/old.py",
)
MANIFEST = D.Manifest(
    (
        D.Domain("a", "A", ("a/**",), (), exclude=("a/shared/theirs.txt",)),
        D.Domain("b", "B", ("b/**", "a/shared/theirs.txt"), ("a/shared/theirs.txt",)),
        D.Domain("c", "C", ("c/**",), ()),
    ),
    ("archive/**",),
)
FILES = {p: o for p in TRACKED if (o := MANIFEST.owner(p))}


def node(path: str, kind: str) -> dict[str, str]:
    return {"id": path, "path": path, "kind": kind}


def edge(src: str, dst: str, **more: str) -> dict[str, str]:
    return {"from": src, "to": dst, **more}


def judged(*edges: dict[str, str]) -> list[tuple[str, str, str, str]]:
    kinds = {"a/make.py": "generator", "b/make.py": "generator", "c/run.py": "generator", "archive/old.py": "generator"}
    data = {"nodes": [node(p, kinds.get(p, "output")) for p in (*TRACKED, "a/shared", "media")], "edges": list(edges)}
    return W.judge(W.writes(data), FILES, MANIFEST)


class Writes(unittest.TestCase):
    def test_a_script_writing_its_own_domains_file_passes(self) -> None:
        self.assertEqual(judged(edge("a/make.py", "a/out.json")), [])

    def test_a_script_writing_another_domains_file_is_a_crossing(self) -> None:
        self.assertEqual(judged(edge("b/make.py", "a/out.json")), [("b/make.py", "a/out.json", "b", "a")])

    def test_a_shared_folder_is_written_only_by_a_domain_that_owns_all_of_it(self) -> None:
        self.assertEqual(judged(edge("a/make.py", "a/shared")), [("a/make.py", "a/shared", "a", "b")])
        self.assertEqual(judged(edge("c/run.py", "a/shared")), [("c/run.py", "a/shared", "c", "a")])

    def test_a_target_that_no_domain_owns_is_a_crossing_to_none(self) -> None:
        self.assertEqual(judged(edge("a/make.py", "media")), [("a/make.py", "media", "a", W.NONE)])

    def test_a_side_link_a_read_and_a_script_target_are_not_writes(self) -> None:
        self.assertEqual(judged(edge("b/make.py", "a/out.json", side="pull")), [])
        self.assertEqual(judged(edge("a/out.json", "b/out.json")), [])
        self.assertEqual(judged(edge("b/make.py", "a/make.py")), [])

    def test_archive_is_not_judged(self) -> None:
        self.assertEqual(judged(edge("archive/old.py", "a/out.json"), edge("a/make.py", "archive/old.py")), [])


class MixedFolder(unittest.TestCase):
    repo = CB.build(TRACKED, MANIFEST)

    def reach(self, source: str, target: str = "a/shared") -> list[tuple[str, str]]:
        c = self.repo.judge(CB.Reach(source, 1, target, "path"))
        return [(c.source_domain, c.target_domain)] if c else []

    def test_a_folder_of_an_exclude_is_judged_by_its_files_owners(self) -> None:
        self.assertEqual(sorted(self.repo.mixed), ["a/shared"])
        self.assertEqual(self.reach("c/run.py"), [("c", "a")])

    def test_a_domain_owning_part_of_the_folder_is_not_judged_for_naming_it(self) -> None:
        self.assertEqual(self.reach("a/make.py"), [])
        self.assertEqual(self.reach("b/make.py"), [])

    def test_a_published_folder_passes(self) -> None:
        manifest = D.Manifest(
            tuple(D.Domain(d.id, d.label, d.paths, ("a/shared",), exclude=d.exclude) for d in MANIFEST.domains),
            MANIFEST.no_domain,
        )
        repo = CB.build(TRACKED, manifest)
        self.assertIsNone(repo.judge(CB.Reach("c/run.py", 1, "a/shared", "path")))


class Seeding(unittest.TestCase):
    row = ("b/make.py", "a/out.json", "write")
    crossing = CB.Crossing(CB.Reach("b/make.py", 0, "a/out.json", "write"), "b", "a")

    def test_a_listed_write_passes_when_the_base_has_no_write_rows(self) -> None:
        self.assertEqual(CB.compare([self.crossing], [self.row], frozenset({("a", "b", "path")})), [])

    def test_a_new_write_row_fails_once_the_base_has_write_rows(self) -> None:
        base = frozenset({("c/run.py", "c/x", "write")})
        out = CB.compare([self.crossing], [self.row], base)
        self.assertEqual(len(out), 1)
        self.assertIn("only shrinks", out[0])

    def test_an_unlisted_write_names_the_fix_and_a_fixed_one_must_leave_the_list(self) -> None:
        out = CB.compare([self.crossing], [], None)
        self.assertIn("A file has one owner and only its owner writes it", out[0])
        out = CB.compare([], [self.row], None)
        self.assertIn("no longer occurs; remove the row", out[0])


if __name__ == "__main__":
    unittest.main()
