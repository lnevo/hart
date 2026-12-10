"""The wiring tools read wiring.csv through hartlib.layout (wiki/decisions/ADR-044-platform-domains.md)."""

import contextlib
import io
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import importlib.util  # noqa: E402
from types import ModuleType  # noqa: E402

from hartlib.root import REPO_ROOT, use  # noqa: E402

use("tools/wiring")

import hartlib.wiring  # noqa: E402
from hartlib.layout import lcos_nodes, wiring  # noqa: E402


def load(file: str) -> ModuleType:
    name = Path(file).stem
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "tools/wiring" / file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


check_wiring_frozen = load("check_wiring_frozen.py")
lcos_head_ports = load("lcos_head_ports.py")
lcos_remote_slots = load("lcos_remote_slots.py")


class WiringLayoutCallersTest(unittest.TestCase):
    def test_the_old_name_is_the_layout_module(self) -> None:
        self.assertIs(hartlib.wiring, wiring)
        self.assertEqual(wiring.__name__, "hartlib.layout.wiring")

    def test_the_frozen_check_reads_the_repo_wiring_file(self) -> None:
        self.assertIs(check_wiring_frozen.wiring, wiring)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check_wiring_frozen.main()
        self.assertEqual(code, 0, out.getvalue())

    def test_the_head_ports_use_the_lcos_head_numbers(self) -> None:
        self.assertIs(lcos_head_ports.wiring, wiring)
        self.assertGreater(lcos_head_ports.wiring.LCOS["head"].uid, 0)

    def test_the_remote_slots_zone_every_node(self) -> None:
        self.assertIs(lcos_remote_slots.lcos_nodes, lcos_nodes)
        nodes = lcos_nodes.read_lcos_nodes(lcos_nodes.PATH)
        self.assertEqual(len(lcos_remote_slots.zones(nodes)), len(nodes))


if __name__ == "__main__":
    unittest.main()
