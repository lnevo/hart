from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts"
PARKED = SCRIPTS.parent / "parked"  # apply_nx_layer.py lives with the parked features
from hartlib import tables  # noqa: E402

MARKER = f'<positionablelabel text="{tables.GENERATED_PANEL_MARKER}" hidden="yes" />'


def _load(name: str):
    path = (PARKED if name == "apply_nx_layer" else SCRIPTS) / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


MINIMAL = """\
<?xml version="1.0" encoding="UTF-8"?>
<layout-config>
  <sensors class="jmri.managers.configurexml.InternalSensorManagerXml">
    <sensor inverted="false">
      <systemName>ISNX:100L</systemName>
      <userName>NX Mast 2L</userName>
      <comment>Entry/Exit at mast Mast 2L; Brick east main westbound; lever 4 Left. Full interlock. CATS CTC and USS Logic off while NX is in use.</comment>
    </sensor>
  </sensors>
  <turnouts class="jmri.jmrix.openlcb.configurexml.OlcbTurnoutManagerXml">
  </turnouts>
  <entryexitpairs class="jmri.jmrit.entryexit.configurexml.EntryExitPairsXml">
    <abssignalmode>yes</abssignalmode>
    <layoutPanel name="HART Railroad">
      <source type="sensor" item="NX Mast 2L">
        <destination type="sensor" item="NX Mast 6LB" nxType="signalmastlogic" uniqueid="IN:ee93974c-2a81-46c8-b68c-ac13b097a4bb" />
      </source>
    </layoutPanel>
  </entryexitpairs>
  <LayoutEditor class="jmri.jmrit.display.layoutEditor.configurexml.LayoutEditorXml" name="HART Railroad">
    MARKER
    <signalmasticon signalmast="Mast 2L" x="382" y="242" degrees="0" />
    <layoutturnout ident="TOL3" type="LH_TURNOUT">
      <signalAMast>Mast 2L</signalAMast>
    </layoutturnout>
  </LayoutEditor>
</layout-config>
""".replace("MARKER", MARKER)


class FrozenIsnx(unittest.TestCase):
    def test_contract_uses_ctc_numbers_not_mast_user_names(self) -> None:
        contract = _load("nx_contract")
        self.assertEqual(contract.nx_system_name("Mast 2L"), "ISNX:100L")
        self.assertEqual(contract.nx_system_name("Mast 2035"), "ISNX:120L")
        self.assertEqual(contract.nx_user_name("Mast 2L"), "NX Mast 2L")
        self.assertNotIn("ISNX:Mast 2L", contract.ISNX_SYSTEM.values())
        self.assertEqual(len(contract.ISNX_SYSTEM), 23)

    def test_apply_does_not_mint_isnx_mast_user_names(self) -> None:
        apply_nx = _load("apply_nx_layer")
        out, counts = apply_nx.apply_text(MINIMAL, mode="sml")
        self.assertNotIn("ISNX:Mast 2L", out)
        self.assertIn("<systemName>ISNX:100L</systemName>", out)
        self.assertEqual(out.count("<systemName>ISNX:"), 23)
        self.assertNotIn("SML mode: throws the path", out)
        self.assertNotIn("Full interlock. CATS CTC", out)
        self.assertIn("<sensorA>NX Mast 2L</sensorA>", out)
        self.assertEqual(counts["sensors"], 22)
        self.assertEqual(counts["comments"], 1)

    def test_layer_masts_match_frozen_map(self) -> None:
        apply_nx = _load("apply_nx_layer")
        contract = _load("nx_contract")
        self.assertEqual(set(apply_nx.CTC_MASTS), set(contract.ISNX_SYSTEM))
        self.assertEqual(contract.nx_system_name("Mast 24RA"), "ISNX:111RA")
        self.assertEqual(contract.nx_system_name("Mast 32R"), "ISNX:110R")
        self.assertEqual(contract.nx_system_name("Mast 34L"), "ISNX:112L")
        self.assertEqual(contract.nx_system_name("Mast 36RA"), "ISNX:113RA")
        self.assertEqual(contract.nx_system_name("Mast 40LB"), "ISNX:115LB")


class Slots(unittest.TestCase):
    """A sensor bound once stays bound once; the panel's icons are left where they stand."""

    PANEL = MINIMAL.replace(
        '<signalmasticon signalmast="Mast 2L" x="382" y="242" degrees="0" />',
        '<signalmasticon signalmast="Mast 2L" x="700" y="100" degrees="270" />\n'
        '    <signalmasticon signalmast="Mast 6LA" x="900" y="100" degrees="270" />\n'
        '    <sensoricon sensor="NX Mast 2L" x="650" y="90" level="11" />\n'
        '    <positionablepoint ident="A1" type="ANCHOR" x="10.0" y="10.0" westboundsignalmast="Mast 2L" '
        'class="x" />',
    )

    def test_a_mast_whose_sensor_is_bound_gets_no_second_slot(self) -> None:
        apply_nx = _load("apply_nx_layer")
        out, counts = apply_nx.apply_text(self.PANEL, mode="sml")
        self.assertEqual(out.count("NX Mast 2L</sensorA>"), 1)
        self.assertNotIn('westboundsensor="NX Mast 2L"', out)
        self.assertEqual(counts["points"], 0)

    def test_icons_stay_and_none_is_added(self) -> None:
        apply_nx = _load("apply_nx_layer")
        out, _counts = apply_nx.apply_text(self.PANEL, mode="sml")
        self.assertIn('<sensoricon sensor="NX Mast 2L" x="650" y="90"', out)
        self.assertIn('<signalmasticon signalmast="Mast 2L" x="700" y="100"', out)
        # NX Mast 6LA has no icon and gets none (owner, 2026-11-16)
        self.assertNotIn('<sensoricon sensor="NX Mast 6LA"', out)

    def test_the_main_panel_ends_at_its_own_closing_tag(self) -> None:
        # the Dispatcher System panel parked or not, a binding never lands in the panel after the main one
        apply_nx = _load("apply_nx_layer")
        after = (
            '  <LayoutEditor class="jmri.jmrit.display.layoutEditor.configurexml.LayoutEditorXml" '
            'name="Dispatcher System">\n    <layoutturnout ident="X1" type="RH_TURNOUT">\n'
            "      <signalAMast>Mast 6LA</signalAMast>\n    </layoutturnout>\n  </LayoutEditor>\n"
        )
        out, counts = apply_nx.apply_text(MINIMAL.replace("</layout-config>", after + "</layout-config>"))
        self.assertEqual(counts["turnouts"], 1)
        self.assertNotIn("<sensorA>NX Mast 6LA</sensorA>", out)

    def test_a_panel_that_is_not_generated_is_refused(self) -> None:
        apply_nx = _load("apply_nx_layer")
        with self.assertRaisesRegex(SystemExit, "^x.xml: the 'HART Railroad' panel is not a generated one"):
            apply_nx.apply_text(self.PANEL.replace(MARKER, ""), mode="sml", what="x.xml")
        # the marker text anywhere else (a comment) does not make the panel generated
        quoted = self.PANEL.replace(MARKER, f"<!-- {tables.GENERATED_PANEL_MARKER} -->")
        with self.assertRaisesRegex(SystemExit, "not a generated one"):
            apply_nx.apply_text(quoted, mode="sml")


if __name__ == "__main__":
    unittest.main()
