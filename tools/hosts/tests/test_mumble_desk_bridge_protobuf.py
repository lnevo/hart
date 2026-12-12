from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT  # noqa: E402

BRIDGE = REPO_ROOT / "tools/hosts/mac/mumble/desk_bridge.py"
REQUIREMENTS = BRIDGE.with_name("requirements.txt")
SETUP = BRIDGE.with_name("mumble.sh")
VAR = "PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION"


class ProtobufBackend(unittest.TestCase):
    def test_backend_is_set_before_the_pymumble_import(self) -> None:
        set_at = pymumble_at = 0
        for node in ast.parse(BRIDGE.read_text()).body:
            if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == f"os.environ['{VAR}']":
                self.assertEqual(ast.literal_eval(node.value), "python")
                set_at = node.lineno
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            if not pymumble_at and any(n.startswith("pymumble") for n in names):
                pymumble_at = node.lineno
        self.assertTrue(set_at, f"{VAR} is not set in desk_bridge.py")
        self.assertTrue(pymumble_at, "desk_bridge.py no longer imports pymumble")
        self.assertLess(set_at, pymumble_at)

    def test_pymumble_installs_without_its_protobuf_pin(self) -> None:
        self.assertIn("protobuf==5.29.6", REQUIREMENTS.read_text().split())
        self.assertNotIn("pymumble", REQUIREMENTS.read_text())
        self.assertRegex(SETUP.read_text(), r"pip\" install -q --no-deps \"pymumble @ ")


if __name__ == "__main__":
    unittest.main()
