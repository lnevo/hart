"""check_soq_frozen on a fixture git tree (R49): wiki/projects/repo-trim.md, lane R3."""

from __future__ import annotations

import contextlib
import hashlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import check_soq_frozen as C  # noqa: E402

FILES = {"docs/ap/electrical/MRE-Electrical-SOQ.pdf": b"%PDF-1.4 submitted", "docs/ap/electrical/soq.css": b"p{}"}


def manifest(files: dict[str, bytes]) -> str:
    return "".join(f"{hashlib.sha256(data).hexdigest()}  {rel}\n" for rel, data in sorted(files.items()))


class SoqFrozen(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for rel, data in FILES.items():
            self.put(rel, data)
        self.put(C.SUBMITTED, b"Submitted 2026-11-15.\n")
        self.put(C.MANIFEST, manifest(FILES).encode())
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True).stdout

    def put(self, rel: str, data: bytes) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_bytes(data)

    def run_check(self) -> tuple[int, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = C.main([str(self.root), self.base])
        return code, err.getvalue()

    def test_the_frozen_tree_passes(self):
        self.assertEqual(self.run_check(), (0, ""))

    def test_a_changed_file_fails(self):
        self.put("docs/ap/electrical/soq.css", b"p{margin:0}")
        code, err = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("soq.css: SHA-256", err)

    def test_an_added_file_fails(self):
        self.put("docs/ap/electrical/drawings/new.svg", b"<svg/>")
        code, err = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("drawings/new.svg: in the folder but not in", err)

    def test_a_removed_file_fails(self):
        (self.root / "docs/ap/electrical/soq.css").unlink()
        self.git("rm", "-q", "--cached", "docs/ap/electrical/soq.css")
        code, err = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("soq.css: in", err)
        self.assertIn("but not in the folder", err)

    def test_a_manifest_change_without_a_note_fails(self):
        edited = FILES | {"docs/ap/electrical/MRE-Electrical-SOQ.pdf": b"%PDF-1.4 evaluator fix"}
        self.put("docs/ap/electrical/MRE-Electrical-SOQ.pdf", edited["docs/ap/electrical/MRE-Electrical-SOQ.pdf"])
        self.put(C.MANIFEST, manifest(edited).encode())
        code, err = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("did not: note the evaluator's hand edit", err)

    def test_a_manifest_change_with_a_note_passes(self):
        edited = FILES | {"docs/ap/electrical/MRE-Electrical-SOQ.pdf": b"%PDF-1.4 evaluator fix"}
        self.put("docs/ap/electrical/MRE-Electrical-SOQ.pdf", edited["docs/ap/electrical/MRE-Electrical-SOQ.pdf"])
        self.put(C.MANIFEST, manifest(edited).encode())
        self.put(C.SUBMITTED, b"Submitted 2026-11-15.\nEvaluator asked for a fix on page 3; edited by hand.\n")
        self.assertEqual(self.run_check(), (0, ""))

    def test_upper_case_hashes_compare_equal(self):
        upper = "".join(f"{line[:64].upper()}{line[64:]}\n" for line in manifest(FILES).splitlines())
        self.put(C.MANIFEST, upper.encode())
        self.put(C.SUBMITTED, b"Submitted 2026-11-15.\nHashes written in upper case.\n")
        self.assertEqual(self.run_check(), (0, ""))

    def test_an_empty_manifest_fails(self):
        self.put(C.MANIFEST, b"")
        code, err = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("pins no file", err)

    def test_a_bad_manifest_line_fails(self):
        self.put(C.MANIFEST, manifest(FILES).encode() + b"not a line\n")
        self.assertEqual(self.run_check()[0], 1)

    def test_an_unknown_base_fails(self):
        self.base = "0" * 40
        code, err = self.run_check()
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
