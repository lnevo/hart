import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT  # noqa: E402

REQUIREMENTS = REPO_ROOT / "ops/hart-ops/requirements.txt"
# why: torchvision 0.N requires torch==2.(N-15).x exactly; CI installs only requirements-test.txt (Dependabot #1672)
MINOR_OFFSET = 15


def pins(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        m = re.match(r"\s*([A-Za-z0-9_.\-]+)\s*==\s*([^\s;#]+)", line)
        if m:
            out[m.group(1).lower()] = m.group(2)
    return out


def pair_problem(torch: str, torchvision: str) -> str | None:
    t = torch.split("+")[0].split(".")
    v = torchvision.split("+")[0].split(".")
    if t[0] != "2" or v[0] != "0":
        return f"torch {torch} / torchvision {torchvision}: only torch 2.x with torchvision 0.x is known here"
    if int(v[1]) - int(t[1]) != MINOR_OFFSET:
        want = f"0.{int(t[1]) + MINOR_OFFSET}"
        return f"torch {torch} needs torchvision {want}.x, not {torchvision}"
    return None


class PairTest(unittest.TestCase):
    def test_the_file_pins_a_pair_that_installs(self) -> None:
        p = pins(REQUIREMENTS.read_text())
        self.assertIn("torch", p)
        self.assertIn("torchvision", p)
        self.assertIsNone(pair_problem(p["torch"], p["torchvision"]))

    def test_a_torch_bump_without_torchvision_is_caught(self) -> None:
        self.assertIsNone(pair_problem("2.12.1", "0.27.1"))
        self.assertIsNone(pair_problem("2.13.0", "0.28.0"))
        self.assertEqual(pair_problem("2.13.0", "0.27.1"), "torch 2.13.0 needs torchvision 0.28.x, not 0.27.1")

    def test_pins_reads_only_exact_pins(self) -> None:
        text = "# c\ntorch==2.13.0\nTorchVision == 0.28.0  # note\nnumpy>=2\n"
        self.assertEqual(pins(text), {"torch": "2.13.0", "torchvision": "0.28.0"})


if __name__ == "__main__":
    unittest.main()
