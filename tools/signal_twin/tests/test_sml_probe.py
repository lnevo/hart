"""jython/sml_probe.py's logic under CPython, with stand-ins for the JMRI classes it reads (no JMRI runs)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPT = hartlib.root.REPO_ROOT / "tools/signal_twin/jython/sml_probe.py"


def bean(name: str, **getters: Any) -> mock.Mock:
    b = mock.Mock(name=name)
    b.getDisplayName.return_value = name
    b.getSystemName.return_value = "SYS " + name
    b.getUserName.return_value = name
    for getter, value in getters.items():
        getattr(b, getter).return_value = value
    return b


def load(profile: Path) -> tuple[types.ModuleType, mock.Mock]:
    jmri = mock.Mock(name="jmri")
    jmri.util.FileUtil.getProfilePath.return_value = str(profile)
    lang = types.ModuleType("java.lang")
    lang.Thread = mock.Mock(name="Thread")  # type: ignore[attr-defined]
    java = types.ModuleType("java")
    java.lang = lang  # type: ignore[attr-defined]
    spec = importlib.util.spec_from_file_location("sml_probe_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {"jmri": jmri, "java": java, "java.lang": lang}):
        spec.loader.exec_module(module)
    return module, jmri


class SmlProbeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module, self.jmri = load(Path(tempfile.mkdtemp()))
        sensor = bean("ILB1107", getKnownState=4)
        sensor.getSystemName.return_value = "ILB1107"
        facing = bean("Track 227-231", getOccupancy=4, getOccupancySensor=sensor, getOccupancySensorName="ILB1107")
        facing.getBlock.return_value = bean("Track 227-231 block", getState=4)
        sensor.getUserName.return_value = "BS 231 sensor"
        other = bean("BS Switch 231", getOccupancySensorName="ILB1107")
        by_user_name = bean("Track 229", getOccupancySensorName="BS 231 sensor")  # the same sensor, by user name
        self.block = bean("OS Switch 225", getState=2, getSensor=sensor)
        self.turnout = bean("Switch 225", getKnownState=4)
        self.source = bean("Mast 228RA", getAspect="Stop", getHeld=False, getLit=True)
        self.dest = bean("Mast 224LA", getAspect="Approach", getHeld=False, getLit=True)
        sml = mock.Mock(name="sml")
        sml.isEnabled.return_value, sml.isActive.return_value, sml.isDestinationValid.return_value = True, False, True
        sml.getActiveDestination.return_value = None
        sml.getDestinationList.return_value = [self.dest]
        sml.getMaximumSpeed.return_value = 0.0
        sml.getFacingBlock.return_value = facing
        sml.getProtectingBlock.side_effect = RuntimeError("no such getter")
        sml.getAutoBlocks.return_value = [self.block]
        sml.getAutoBlockState.return_value = 4
        sml.getBlocks.return_value = []
        sml.getAutoTurnouts.return_value = [self.turnout]
        sml.getAutoTurnoutState.return_value = 4
        sml.getTurnouts.return_value = []
        sml.getSensors.side_effect = RuntimeError("boom")
        sml.getAutoMasts.return_value = []
        sml.getSignalMasts.return_value = []
        self.sml = sml
        masts = mock.Mock(name="smm")
        masts.getSignalMast.side_effect = {"IF$228RA": self.source, "Mast 224LA": self.dest}.get
        logics = mock.Mock(name="smlm")
        logics.getSignalMastLogic.return_value = sml
        blocks = mock.Mock(name="lbm")
        blocks.getNamedBeanSet.return_value = [facing, other, by_user_name]
        managers = {
            id(self.jmri.SignalMastManager): masts,
            id(self.jmri.SignalMastLogicManager): logics,
            id(self.jmri.jmrit.display.layoutEditor.LayoutBlockManager): blocks,
        }
        self.jmri.InstanceManager.getDefault.side_effect = lambda cls: managers[id(cls)]

    def test_probe_reads_the_pair(self) -> None:
        out = self.module._probe({"source": "IF$228RA", "dest": "Mast 224LA"})
        json.dumps(out)
        self.assertEqual((out["enabled"], out["active"], out["valid"], out["max_speed"]), (True, False, True, 0.0))
        self.assertEqual(out["protecting_block"], {"error": "getProtectingBlock: no such getter"})
        self.assertEqual(out["facing_block"]["sensor_shared_with"], ["BS Switch 231", "Track 229"])
        self.assertEqual(out["source"], {"name": "Mast 228RA", "aspect": "Stop", "held": False, "lit": True})
        checks = [(c["kind"], c.get("name"), c.get("want"), c.get("have")) for c in out["checks"]]
        self.assertEqual(checks[:2], [("block", "OS Switch 225", 4, 2), ("turnout", "Switch 225", 4, 4)])
        self.assertIn("boom", out["checks"][2]["error"])
        self.assertEqual(
            self.module._probe({"source": "Mast 9", "dest": "Mast 224LA"}), {"error": "no signal mast named Mast 9"}
        )

    def test_it_only_reads(self) -> None:
        self.module._probe({"source": "IF$228RA", "dest": "Mast 224LA"})
        for b in (self.block, self.turnout, self.source, self.dest, self.sml):
            called = {c[0].split(".")[0] for c in b.mock_calls}
            self.assertEqual([n for n in called if not n.startswith(("get", "is"))], [], b)


if __name__ == "__main__":
    unittest.main()
