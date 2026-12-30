import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import block_lengths, layer_files, railroad as R, track_names  # noqa: E402
from hartlib.layout import devices as _devices  # noqa: E402
from filled_copy import filled_text  # noqa: E402
from master_edit import add  # noqa: E402  the master is changed through hartlib.layout.devices

REPO = R.Sources.under()
DATA_FILES = ("switches", "devices", "interlockings", "lcos_nodes", "plan_overrides", "block_lengths", "masts")
FILLED = ("switches", "interlockings", "plan_overrides")  # edited in the tests by switch number and ID


class Copy(unittest.TestCase):
    """A copy of the fact files in a temporary data folder, which a test may edit."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.src = R.Sources.under(self.tmp / "data", tables_xml=REPO.tables)
        self.src = self.src.but(devices=self.src.devices.with_name(_devices.ONE_FILE))  # a one-file copy
        for name in DATA_FILES:
            dst = getattr(self.src, name)
            dst.parent.mkdir(parents=True, exist_ok=True)
            if name == "devices":  # the master as one file (no field file beside it), edited row by row
                _devices.one_file_copy(dst)
            elif name in FILLED:
                dst.write_text(filled_text(getattr(REPO, name)), encoding="utf-8")
            else:
                shutil.copyfile(getattr(REPO, name), dst)
        shutil.copyfile(block_lengths.MEASURED, block_lengths.measured_path(self.src.block_lengths))
        prefs = layer_files.path("preferences", REPO.plan_overrides.parent)  # the helix tracks' labels
        shutil.copyfile(prefs, self.src.plan_overrides.parent / prefs.name)
        # the name store's plan graphs and owner rows (the one-file copy has no field file): the repo's, by opt-in
        track_names.repo_inputs(self.src.plan_overrides.parent)

    def edit(self, name: str, old: str, new: str, count: int = 1) -> None:
        path = getattr(self.src, name)
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text, f"{old!r} not in {path.name}")
        path.write_text(text.replace(old, new, count), encoding="utf-8")

    def append(self, name: str, line: str) -> None:
        with getattr(self.src, name).open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def key(self, layer: str, user: str, levels: tuple[str, ...] = ("2", "3")) -> tuple[str, str, str]:
        """(level, layer, user_name) of the master row of a main or upper device (or of `levels`)."""
        from hartlib.layout import devices

        hit = [
            (r.level_cell, layer, user)
            for r in devices.load(self.src.devices)
            if r.layer == layer and r.user_name == user and r.level_cell in levels
        ]
        self.assertEqual(len(hit), 1, f"{layer} {user}: {len(hit)} rows")
        return hit[0]

    def add_lower_level_row(self, **columns: str) -> None:
        """A lower level (level 1) row of the master copy."""
        add(self.src.devices, **{"level": "1", **columns})

    def lower_level_row(self, **columns: str) -> dict[str, str]:
        """A row in read_lower_level_rows' form (railroad_facts.LOWER_LEVEL_COLUMNS), blank but for `columns`."""
        return {**dict.fromkeys(R.LOWER_LEVEL_COLUMNS, ""), **columns}

    def problems(self, invariant: str, upto: str = "masts") -> list[str]:
        """The problems one invariant finds in the copy (the tables layer reads the checkout's tables.xml)."""
        rr = R.Railroad(self.src, upto=upto)
        inv = next(i for i in R.INVARIANTS if i.name == invariant)
        return inv.run(rr)

    def fails(self, reader, pattern: str) -> None:
        with self.assertRaisesRegex(R.FactsError, pattern):
            reader()
