"""panel_status.py's Turnouts lamp: the icon that lost its head is found by its tooltip, its colour and its click.
Its modules' text never commands a turnout and stays ASCII. Run against jmri_fake."""

from __future__ import annotations

import re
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
from hartlib.layout import coordinator, hand_lists  # noqa: E402  (jmri_fake puts hartlib on sys.path)

FILES = coordinator.files(coordinator.PANEL_STATUS)


class TurnoutsIconRebind(unittest.TestCase):
    """_rebind_turnout_fb_icons re-points the SignalHeadIcon whose tooltip is the Turnouts lamp's."""

    def setUp(self) -> None:
        self.layout = jf.Layout(mqtt=False)
        self.ps = jf.load_script(coordinator.PANEL_STATUS, self.layout)
        self.turnouts = sys.modules["panel_status_turnouts"]
        running = jf.running(self.layout)
        running.__enter__()
        self.addCleanup(running.__exit__, None, None, None)

    def icon(self, tip, head=None, fail=None):
        display = sys.modules["jmri.jmrit.display"]
        set_to = []

        class Icon(display.SignalHeadIcon):
            def getSignalHead(self):
                return head

            def getToolTip(self):
                if fail:
                    raise RuntimeError(fail)
                return None if tip is None else types.SimpleNamespace(getText=lambda: tip)

            def setSignalHead(self, value):
                set_to.append(value)

        icon = Icon()
        icon.set_to = set_to
        return icon

    def rebind(self, *icons):
        self.layout.editors.append(types.SimpleNamespace(getContents=lambda: list(icons)))
        self.turnouts._rebind_turnout_fb_icons(self.ps["_ensure_turnout_fb_head"]())

    def test_the_icon_with_the_lamps_tooltip_gets_the_head(self) -> None:
        lamp = self.icon(self.turnouts.TURNOUT_FB_TOOLTIP)
        other = self.icon("another lamp")
        bare = self.icon(None)
        self.rebind(other, bare, lamp)
        self.assertEqual(lamp.set_to, ["IH9990"])
        self.assertEqual(other.set_to, [])
        self.assertEqual(bare.set_to, [])
        self.assertTrue(self.turnouts._icon_rebound)

    def test_an_icon_that_already_shows_the_head_is_left_alone(self) -> None:
        head = self.ps["_ensure_turnout_fb_head"]()
        lamp = self.icon(self.turnouts.TURNOUT_FB_TOOLTIP, head=head)
        self.rebind(lamp)
        self.assertEqual(lamp.set_to, [])
        self.assertTrue(self.turnouts._icon_rebound)

    def test_the_tooltip_is_the_panels(self) -> None:
        # the key the rebind looks for is the tooltip the panel gives the Turnouts lamp (hand_lists.PANEL_ITEMS)
        items = hand_lists.PANEL_ITEMS.read_text(encoding="utf-8")
        self.assertIn("<tooltip>%s</tooltip>" % self.turnouts.TURNOUT_FB_TOOLTIP, items)


class TurnoutsLamp(unittest.TestCase):
    """The Turnouts lamp's colour from the plants' feedback modes, the click that flips them, and the failures it
    logs instead of hiding."""

    def setUp(self) -> None:
        self.layout = jf.Layout(mqtt=False)
        self.ps = jf.load_script(coordinator.PANEL_STATUS, self.layout)
        self.turnouts = sys.modules["panel_status_turnouts"]
        running = jf.running(self.layout)
        running.__enter__()
        self.addCleanup(running.__exit__, None, None, None)
        jf.Timer.pending.clear()

    def plant(self, name: str, mode: int) -> jf.FakeTurnout:
        fb = (jf.FakeSensor(name + "N"), jf.FakeSensor(name + "R"))
        return self.layout.turnouts.add(jf.FakeTurnout(name, *fb, mode=mode))

    def lamp(self) -> int:
        self.turnouts.sync_turnout_fb_lamp()
        return self.layout.heads.beans[self.turnouts.TURNOUT_FB_HEAD].appearance

    def test_the_colour_follows_the_plants_modes(self) -> None:
        self.assertEqual(self.lamp(), jf.SignalHead.YELLOW)  # no plants
        self.plant("M2T1", jf.Turnout.TWOSENSOR)
        self.plant("MTT2", jf.Turnout.TWOSENSOR)
        self.layout.turnouts.add(jf.FakeTurnout("IT9", mode=jf.Turnout.DIRECT))  # not a plant
        self.plant("IT10", jf.Turnout.DIRECT)  # not a plant either
        self.assertEqual(self.lamp(), jf.SignalHead.GREEN)
        self.plant("M2T3", jf.Turnout.DIRECT)
        self.assertEqual(self.lamp(), jf.SignalHead.YELLOW)
        for name in ("M2T1", "MTT2"):
            self.layout.turnouts.beans[name].mode = jf.Turnout.DIRECT
        self.assertEqual(self.lamp(), jf.SignalHead.RED)

    def test_a_click_flips_every_plant_and_back(self) -> None:
        plants = [self.plant("M2T1", jf.Turnout.TWOSENSOR), self.plant("M2T2", jf.Turnout.TWOSENSOR)]
        self.turnouts.toggle_turnout_fb_mode()
        jf.fire_timers()
        self.assertEqual([t.mode for t in plants], [jf.Turnout.DIRECT] * 2)
        self.turnouts.toggle_turnout_fb_mode()
        jf.fire_timers()
        self.assertEqual([t.mode for t in plants], [jf.Turnout.TWOSENSOR] * 2)
        self.assertEqual([t.commanded for t in plants], [[], []])


class PartText(unittest.TestCase):
    """The rules the script keeps (no plant turnout commands, no yard-ladder paint) hold for each part too."""

    def test_no_part_commands_a_plant_turnout_or_paints_yard_ladders(self) -> None:
        for path in FILES[1:]:
            text = path.read_text(encoding="utf-8")
            with self.subTest(part=path.name):
                self.assertNotIn("setCommandedState(", text)
                self.assertNotIn("IT:HART:YL:", text)
                self.assertNotIn("apply_maintain_mqtt", text)
                self.assertNotIn("_reload_mqtt_retain", text)

    def test_parts_are_ascii_or_declare_utf8_and_import_no_future(self) -> None:
        # Jython 2.7 imports a module under PEP 263: a non-ASCII byte needs a coding line. A __future__ import
        # would stay on in JMRI's shared engine (test_jython_no_print_function.py).
        coding = re.compile(rb"^[ \t\f]*#.*?coding[:=][ \t]*[-\w.]+")
        for path in [*FILES[1:], jf.SIBLING_LOADER]:
            data = path.read_bytes()
            with self.subTest(part=path.name):
                self.assertTrue(data.isascii() or any(coding.match(ln) for ln in data.splitlines()[:2]))
                self.assertNotRegex(data.decode("utf-8"), r"(?m)^\s*from\s+__future__\s+import")


if __name__ == "__main__":
    unittest.main()
