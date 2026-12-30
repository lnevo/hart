"""sml_ui.py, signal_coordinator.py's Swing side: the main-window button, and an override dialog that fails counts as
a no. Run against an in-memory JMRI (jmri_fake)."""

from __future__ import annotations

import contextlib
import io
import sys
import types
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/tests")
import jmri_fake as jf  # noqa: E402
from test_signal_coordinator_behaviour import FakeLogic, _Space  # noqa: E402

SCRIPT = hartlib.root.REPO_ROOT / "jmri/scripts/signal_coordinator.py"


class SmlUi(unittest.TestCase):
    def setUp(self) -> None:
        import __main__

        saved = getattr(__main__, "digicon_sml_controller", None)
        if saved is not None:
            del __main__.digicon_sml_controller

        def restore() -> None:
            if saved is not None:
                __main__.digicon_sml_controller = saved
            elif hasattr(__main__, "digicon_sml_controller"):
                del __main__.digicon_sml_controller

        self.addCleanup(restore)
        self.layout = jf.Layout(mqtt=False)
        self.sc = jf.load_script(SCRIPT, self.layout)
        stack = contextlib.ExitStack()
        stack.enter_context(jf.running(self.layout))
        self.addCleanup(stack.close)
        self.mast = self.layout.masts.add(jf.FakeMast("IF$shsm:basic:one-searchlight(IH432)", "Mast 6LB"))
        self.logic = FakeLogic(self.mast, "Mast 8RA", "Mast 8RB")
        c = self.sc["DigiconMqttSml"]()
        c._masts = [self.mast]
        c._sml_by_mast = {self.mast: self.logic}
        self.labels: list[int] = []
        c._set_button_label = lambda: self.labels.append(1)
        self.c = c
        self.ui: Any = sys.modules["sml_ui"]
        jf.Thread.started.clear()

    def run_attach(self) -> list[str]:
        """_add_toggle_button from its first attempt, every retry thread run in turn; the lines it printed."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.c._add_toggle_button()
            jf.run_threads()
        return out.getvalue().splitlines()

    def test_the_button_goes_on_the_strip(self) -> None:
        space = self.layout.button_space = _Space()
        lines = self.run_attach()
        self.assertEqual(space.components, [self.c._button])
        self.assertEqual(self.c._button.getText(), "SML Disabled")
        self.assertEqual(lines, ["mqtt_signalhead: SML toggle on PanelPro button strip"])
        self.assertEqual(self.labels, [1])
        clicks = []
        self.c._on_toggle = lambda: clicks.append(1)
        self.c._button.click()
        self.assertEqual(clicks, [1])

    def test_an_override_dialog_that_fails_counts_as_no(self) -> None:
        swing: Any = sys.modules["jmri.util.swing"]
        saved = swing.JmriJOptionPane
        swing.JmriJOptionPane = types.SimpleNamespace(
            YES_NO_OPTION=0,
            WARNING_MESSAGE=2,
            showConfirmDialog=lambda *a: (_ for _ in ()).throw(RuntimeError("headless")),
        )
        self.addCleanup(setattr, swing, "JmriJOptionPane", saved)
        plain = types.SimpleNamespace(
            YES_NO_OPTION=0,
            WARNING_MESSAGE=2,
            YES_OPTION=0,
            NO_OPTION=1,
            showConfirmDialog=lambda *a: (_ for _ in ()).throw(RuntimeError("headless")),
        )
        saved_plain = self.ui.JOptionPane
        self.ui.JOptionPane = plain
        self.addCleanup(setattr, self.ui, "JOptionPane", saved_plain)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertFalse(self.c._ask_force_override_edt())
        self.assertIn("mqtt_signalhead: override dialog failed: headless", out.getvalue())


if __name__ == "__main__":
    unittest.main()
