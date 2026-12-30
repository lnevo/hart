"""check_name_copies.py catches a hand-kept copy left behind by a rename.

The rename is made in a temporary copy of the device master the way ADR-005 does it (the row takes the new name; the
master keeps no alias row, so the old name is simply no longer anything's). The check of the real checkout is the
name-copies job of factory/pipeline/checks.toml.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
import check_name_copies as check  # noqa: E402

from hartlib.layout import devices  # noqa: E402

TABLES = ROOT / check.TABLES_REL


def renamed_map(path: Path, renames: dict[str, str]) -> str:
    """The text of the master at `path` after renaming each old user name to its new one (ADR-005)."""
    rows = [dict(r.cells(), user_name=renames.get(r.user_name, r.user_name)) for r in devices.load(path)]
    return devices.master_text(rows)


class NameCopiesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.map = (self.tmp / check.DEVICES_REL).with_name(devices.ONE_FILE)  # a one-file copy of the master
        self.map.parent.mkdir(parents=True)
        devices.one_file_copy(self.map)  # the master as one file (no field file beside it)
        self.tables = self.tmp / check.TABLES_REL
        self.tables.parent.mkdir(parents=True)
        self.tables.write_text(TABLES.read_text(encoding="utf-8"), encoding="utf-8")

    def write(self, rel: str, text: str) -> str:
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return rel

    def rename(self, **renames: tuple[str, str]) -> None:
        """Rename in the map copy (ADR-005) and, for a block, in the tables.xml copy (PanelPro)."""
        pairs = dict(renames.values())
        self.map.write_text(renamed_map(self.map, pairs), encoding="utf-8")
        text = self.tables.read_text(encoding="utf-8")
        for old, new in pairs.items():
            text = text.replace(f"<userName>{old}</userName>", f"<userName>{new}</userName>")
        self.tables.write_text(text, encoding="utf-8")

    def test_rename_in_a_copy_of_the_repo_names_the_hand_kept_copies(self):
        """Step 3 of the hand-off: rename one mast and one track in a checkout; every hand-kept copy of the mast is
        found, and no generated file, test, Markdown page or untracked file is read."""
        mast, track = "Mast 24RB", "Track Scale"
        sch = "jmri/layouts/hart/data/schematic/"
        hand = {
            "tools/x.py": f'M = "{mast}"\n',
            "jmri/layouts/hart/data/block_lengths.csv": f"mast\n{mast}\n",
            "tools/y.py": f'T = "{track}"\n',
        }
        # masts.csv held the lower level masts' copies as staging_masts.csv did; it is generated now (build_masts.py
        # --check names a stale one), as are signals.json and www/data/
        not_read = {
            sch + "masts.csv": f"mast\n{mast}\n",
            sch + "signals.json": f'{{"m": "{mast}"}}\n',
            "www/data/x.json": f'{{"m": "{mast}"}}\n',
            "tools/tests/test_x.py": f'M = "{mast}"\n',
            "wiki/x.md": f"{mast} was renamed.\n",
        }
        for rel, text in (*hand.items(), *not_read.items()):
            self.write(rel, text)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}  # a hook's GIT_DIR must not leak in
        subprocess.run(["git", "init", "-q", str(self.tmp)], check=True, env=env)
        subprocess.run(
            ["git", "-C", str(self.tmp), "add", "--", *hand, *not_read, check.TABLES_REL], check=True, env=env
        )
        self.write("tools/untracked.py", f'M = "{mast}"\n')  # not in git: never read

        def stale() -> list[str]:
            with mock.patch.dict(os.environ, env, clear=True):  # tracked_files' git ls-files too
                hits, _counts, _used = check.run(self.tmp, devices_csv=self.map)
            return sorted(str(h) for h in hits)

        self.assertEqual([], stale(), "both names are current before the rename")
        self.assertIn(f"<userName>{track}</userName>", self.tables.read_text(encoding="utf-8"))
        self.rename(mast=(mast, "Mast 24RBX"), track=(track, "Track Weigh"))  # PanelPro renames the block too
        # The master keeps no alias rows, so the renamed track's old name is no longer matched (tools/y.py); a mast
        # is matched by its shape. tables.xml, a source, is tracked here and not read.
        self.assertEqual(
            [
                f"jmri/layouts/hart/data/block_lengths.csv:2: '{mast}' is not a current name",
                f"tools/x.py:1: '{mast}' is not a current name",
            ],
            stale(),
        )

    def test_main_fails_a_scan_that_found_almost_no_names(self):
        """The name-copies job runs main() on the checkout: it fails on a stale copy, and on a scan that found names in
        fewer files than MIN_NAME_FILES (a broken file list), not only on a hit."""
        hit = check.Hit("tools/x.py", 1, "Mast 99X")
        many = {f"tools/f{i}.py": 1 for i in range(check.MIN_NAME_FILES)}
        used = {(k, n) for k, (names, _r) in check.ALLOW.items() for n in (names or {"x"})}
        cases = (
            ([], many, 0, "OK: every track"),
            ([hit], many, 1, "1 stale name copies"),
            ([], dict(list(many.items())[:-1]), 1, "the scan read almost nothing"),
            ([hit], {"tools/x.py": 1}, 1, "1 stale name copies"),
        )  # a stale copy is named first
        for hits, counts, code, line in cases:
            with (
                self.subTest(line),
                mock.patch.object(check, "run", return_value=(hits, counts, used)),
                mock.patch("sys.stdout", new_callable=io.StringIO) as out,
            ):
                self.assertEqual(code, check.main([]))
                self.assertIn(line, out.getvalue())


if __name__ == "__main__":
    unittest.main()
