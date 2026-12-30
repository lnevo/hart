"""hide_cats_desk_windows.py: it hides HART Railroad under CATS alone, leaves every window of PanelPro, and commands
nothing. The script runs as it loads, so each test gives it fake Java and JMRI modules."""

from __future__ import annotations

import contextlib
import io
import sys
import types
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/tests")
import jmri_fake as jf  # noqa: E402

SCRIPT = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts/hide_cats_desk_windows.py"
PANELPRO, CATS = "apps.PanelPro.PanelPro", "cats.apps.Crandic"


class Frame:
    def __init__(self, title):
        self.title, self.visible = title, True

    def getClass(self):
        return types.SimpleNamespace(getName=lambda: "jmri.util.JmriJFrame")

    def getTitle(self):
        return self.title

    def setVisible(self, value):
        self.visible = value


class HideCatsDeskWindows(unittest.TestCase):
    def load(self, command, *titles):
        """The script run in a JVM started by `command` with these windows: ({title: frame}, GUI calls queued)."""
        frames, calls = {t: Frame(t) for t in titles}, []

        def mod(name, **attrs):
            m = types.ModuleType(name)
            m.__dict__.update(attrs)
            return m

        def now(function):
            calls.append("now")
            function()

        threads = types.SimpleNamespace(runOnGUI=now, runOnGUIDelayed=lambda function, ms: calls.append(ms))
        window = types.SimpleNamespace(getWindows=lambda: list(frames.values()))
        fakes = [
            mod("java"),
            mod("java.awt", Frame=Frame, Window=window),
            mod("java.awt.event", ActionListener=object),
            mod("java.lang", System=types.SimpleNamespace(getProperty={"sun.java.command": command}.get)),
            mod("javax"),
            mod("javax.swing", JButton=object),
            mod("jmri"),
            mod("jmri.util", JmriJFrame=types.SimpleNamespace(getFrame=frames.get), ThreadingUtil=threads),
            mod("apps", Apps=types.SimpleNamespace(buttonSpace=lambda: None)),
        ]
        with jf.fake_modules({m.__name__: m for m in fakes}), contextlib.redirect_stdout(io.StringIO()):
            exec(compile(SCRIPT.read_text(encoding="utf-8"), str(SCRIPT), "exec"), {"__name__": "under_test"})
        return frames, calls

    def test_panelpro_keeps_every_window_and_schedules_nothing(self):
        frames, calls = self.load(PANELPRO, "HART Railroad", "CTC Panel")
        self.assertTrue(all(f.visible for f in frames.values()))
        self.assertEqual(calls, [])

    def test_cats_hides_hart_railroad_and_leaves_every_other_window(self):
        frames, _calls = self.load(CATS, "HART Railroad", "CTC Panel", "HART Railroad Staging")
        self.assertEqual([t for t, f in frames.items() if not f.visible], ["HART Railroad"])

    def test_script_stays_ascii_and_commands_nothing_on_the_layout(self):
        text = SCRIPT.read_bytes().decode("ascii")  # Jython 2.7 fails the whole file on a non-ASCII byte
        for word in ("setCommandedState", "mqtt", "publish", "setKnownState", "dispose("):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
