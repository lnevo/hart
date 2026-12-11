"""Every panel generator writes its occupancy lamps display only (R48): wiki/projects/repo-trim.md, lane R3."""

from __future__ import annotations

import importlib.util
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

LAYOUT = hartlib.root.REPO_ROOT / "jmri/layouts/hart"
hartlib.root.use("jmri/layouts/hart/scripts")


def load(name: str, folder: str):
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, LAYOUT / folder / f"{name}.py")
        assert spec is not None and spec.loader is not None, name
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


class OccupancyLampGenerators(unittest.TestCase):
    def test_the_uss_ctc_board_writes_its_jewels_display_only(self):
        xml = load("ctc_plan_xml", "scripts")
        icon = ET.fromstring(xml.LAMP.split(">", 1)[0] + "/>")
        self.assertEqual(icon.get("forcecontroloff"), "true")

    def test_the_dispatcher_stations_write_their_lamps_display_only_and_move_to_clickable(self):
        stations = load("reconcile_dispatcher_stations", "scripts")
        for kind, want in (("occupancy", "true"), ("progress", "true"), ("move_to", "false")):
            self.assertEqual(stations.icon_element("S", "K-1", 0, 0, kind).get("forcecontroloff"), want, kind)


if __name__ == "__main__":
    unittest.main()
