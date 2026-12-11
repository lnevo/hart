"""check_soq_frozen on a fixture tree (R49): wiki/projects/repo-trim.md, lane R3."""

from __future__ import annotations

import contextlib
import hashlib
import io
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

PDF = b"%PDF-1.4 submitted"


def submitted(digest: str) -> str:
    return (
        "| Copy | Where | SHA-256 |\n|------|-------|---------|\n"
        f"| Public build | `docs/ap/electrical/MRE-Electrical-SOQ.pdf`, commit 18eb9478 | `{digest}` |\n"
        f"| Member copy | `~/Documents/submitted.pdf` (outside the repo) | `{'a' * 64}` |\n"
    )


class SoqFrozen(unittest.TestCase):
    def tree(self, pdf: bytes | None, md: str | None) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        folder = root / "docs/ap/electrical"
        folder.mkdir(parents=True)
        if pdf is not None:
            (folder / "MRE-Electrical-SOQ.pdf").write_bytes(pdf)
        if md is not None:
            (folder / "SUBMITTED.md").write_text(md, encoding="utf-8")
        return root

    def run_on(self, root: Path) -> tuple[int, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = C.main([str(root)])
        return code, err.getvalue()

    def test_the_pinned_file_unchanged_passes(self):
        self.assertEqual(self.run_on(self.tree(PDF, submitted(hashlib.sha256(PDF).hexdigest()))), (0, ""))

    def test_a_changed_file_fails(self):
        code, err = self.run_on(self.tree(PDF + b" tidied", submitted(hashlib.sha256(PDF).hexdigest())))
        self.assertEqual(code, 1)
        self.assertIn("MRE-Electrical-SOQ.pdf: SHA-256", err)
        self.assertIn("frozen (R49)", err)

    def test_a_noted_edit_with_its_new_hash_passes(self):
        edited = PDF + b" evaluator fix"
        md = submitted(hashlib.sha256(edited).hexdigest()) + "\nEvaluator asked for a fix on page 3; edited by hand.\n"
        self.assertEqual(self.run_on(self.tree(edited, md))[0], 0)

    def test_a_deleted_file_fails(self):
        code, err = self.run_on(self.tree(None, submitted(hashlib.sha256(PDF).hexdigest())))
        self.assertEqual(code, 1)
        self.assertIn("cannot read it", err)

    def test_no_submitted_page_fails(self):
        self.assertEqual(self.run_on(self.tree(PDF, None))[0], 1)

    def test_a_page_that_pins_nothing_fails(self):
        code, err = self.run_on(self.tree(PDF, "The SOQ was submitted.\n"))
        self.assertEqual(code, 1)
        self.assertIn("no row names", err)

    def test_files_outside_the_repo_are_not_pinned(self):
        self.assertEqual([rel for rel, _ in C.pins(submitted("b" * 64))], ["docs/ap/electrical/MRE-Electrical-SOQ.pdf"])


if __name__ == "__main__":
    unittest.main()
