#!/usr/bin/env hart-python
"""Add switch-only CTC columns for USS plants that currently have only a Local lock.

Eight Digicon yard plants (Switches 9, 11, 17, 19, 21, 25, 27, 29) already have
LOCKTOGGLE icons on the 20-column board. They were never given switch levers, so
the field can still throw them while the dispatcher has no N/R handle. This
module inserts the missing CTC internals + code-button data. Code-button sensor
fields store the sensor display name (the user name). The CTC editor combo
boxes only list display names; a system name such as IS32:CB does not match
and the box falls back to the first sensor.

Safe to re-run. Parked with the USS CTC machine. tables.xml is generated since R9c (ADR-029), so --apply refuses to
write it (hartlib.layout.tables_build.refuse_generated); on unpark these columns go into the sources instead.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import paths  # noqa: E402

ROOT = paths.REPO_ROOT
hartlib.root.use("jmri/layouts/hart/scripts")

# Turnout userName → OS occupancy sensor. Single-sensor plants only.
OS_SENSOR = {
    "Switch 9": "BS Switch 9",
    "Switch 11": "BS Switch 11",
    "Switch 17": "BS Switch 17",
    "Switch 19": "BS Switch 19",
    "Switch 21": "BS Switch 21",
    "Switch 25": "BS Switch 25",
    "Switch 27": "BS Switch 27",
    "Switch 29": "BS Switch 29",
}

# slot, SwitchNumber (IS odd), SignalEtcNumber (existing LOCKTOGGLE), UniqueID, GUIColumn, turnout
NEW_COLUMNS = (
    (4, 31, 32, 28, 5, "Switch 9"),
    (5, 33, 34, 29, 9, "Switch 11"),
    (8, 35, 36, 30, 13, "Switch 17"),
    (9, 37, 38, 31, 17, "Switch 19"),
    (10, 39, 40, 32, 18, "Switch 21"),
    (12, 13, 14, 33, 19, "Switch 25"),
    (13, 15, 16, 34, 20, "Switch 27"),
    (14, 19, 20, 35, 21, "Switch 29"),
)

ODD_SUFFIXES = ("LEVER", "SWNI", "SWRI")
EVEN_SUFFIXES = (
    "CB",
    "CALLON",
    "LDGK",
    "NGK",
    "RDGK",
    "LDGL",
    "NGL",
    "RDGL",
    "UNLOCKEDINDICATOR",
)

COLUMN_XML = """    <ctcCodeButtonData>
      <UniqueID>{uid}</UniqueID>
      <SwitchNumber>{sw}</SwitchNumber>
      <SignalEtcNumber>{sig}</SignalEtcNumber>
      <GUIColumnNumber>{col}</GUIColumnNumber>
      <CodeButtonInternalSensor>{cb}</CodeButtonInternalSensor>
      <OSSectionOccupiedExternalSensor>{os}</OSSectionOccupiedExternalSensor>
      <OSSectionOccupiedExternalSensor2 />
      <OSSectionSwitchSlavedToUniqueID>-1</OSSectionSwitchSlavedToUniqueID>
      <GUIGeneratedAtLeastOnceAlready>false</GUIGeneratedAtLeastOnceAlready>
      <CodeButtonDelayTime>0</CodeButtonDelayTime>
      <SIDI_Enabled>false</SIDI_Enabled>
      <SIDI_LeftInternalSensor>{sidi_l}</SIDI_LeftInternalSensor>
      <SIDI_NormalInternalSensor>{sidi_n}</SIDI_NormalInternalSensor>
      <SIDI_RightInternalSensor>{sidi_r}</SIDI_RightInternalSensor>
      <SIDI_CodingTimeInMilliseconds>2000</SIDI_CodingTimeInMilliseconds>
      <SIDI_TimeLockingTimeInMilliseconds>3000</SIDI_TimeLockingTimeInMilliseconds>
      <SIDI_TrafficDirection>RIGHT</SIDI_TrafficDirection>
      <SIDI_LeftRightTrafficSignals />
      <SIDI_RightLeftTrafficSignals />
      <SIDL_Enabled>false</SIDL_Enabled>
      <SIDL_LeftInternalSensor>{sidl_l}</SIDL_LeftInternalSensor>
      <SIDL_NormalInternalSensor>{sidl_n}</SIDL_NormalInternalSensor>
      <SIDL_RightInternalSensor>{sidl_r}</SIDL_RightInternalSensor>
      <SWDI_Enabled>true</SWDI_Enabled>
      <SWDI_NormalInternalSensor>{swdi_n}</SWDI_NormalInternalSensor>
      <SWDI_ReversedInternalSensor>{swdi_r}</SWDI_ReversedInternalSensor>
      <SWDI_ExternalTurnout>{turnout}</SWDI_ExternalTurnout>
      <SWDI_CodingTimeInMilliseconds>2000</SWDI_CodingTimeInMilliseconds>
      <SWDI_FeedbackDifferent>false</SWDI_FeedbackDifferent>
      <SWDI_GUITurnoutType>0</SWDI_GUITurnoutType>
      <SWDI_GUITurnoutLeftHand>false</SWDI_GUITurnoutLeftHand>
      <SWDI_GUICrossoverLeftHand>false</SWDI_GUICrossoverLeftHand>
      <SWDL_Enabled>true</SWDL_Enabled>
      <SWDL_InternalSensor>{swdl}</SWDL_InternalSensor>
      <CO_Enabled>false</CO_Enabled>
      <CO_CallOnToggleInternalSensor>{callon}</CO_CallOnToggleInternalSensor>
      <CO_GroupingsList />
      <TRL_Enabled>false</TRL_Enabled>
      <TRL_LeftRules />
      <TRL_RightRules />
      <TUL_Enabled>true</TUL_Enabled>
      <TUL_DispatcherInternalSensorLockToggle>{lock}</TUL_DispatcherInternalSensorLockToggle>
      <TUL_ExternalTurnout>{turnout}</TUL_ExternalTurnout>
      <TUL_ExternalTurnoutFeedbackDifferent>false</TUL_ExternalTurnoutFeedbackDifferent>
      <TUL_DispatcherInternalSensorUnlockedIndicator>{unlocked}</TUL_DispatcherInternalSensorUnlockedIndicator>
      <TUL_NoDispatcherControlOfSwitch>false</TUL_NoDispatcherControlOfSwitch>
      <TUL_ndcos_WhenLockedSwitchStateIsClosed>true</TUL_ndcos_WhenLockedSwitchStateIsClosed>
      <TUL_GUI_IconsEnabled>true</TUL_GUI_IconsEnabled>
      <TUL_LockImplementation>0</TUL_LockImplementation>
      <TUL_AdditionalExternalTurnouts />
      <IL_Enabled>false</IL_Enabled>
      <IL_Signals />
    </ctcCodeButtonData>
"""

SENSOR_XML = """    <sensor inverted="false">
      <systemName>{sys}</systemName>
      <userName>{user}</userName>
      <comment>{comment}</comment>
    </sensor>
"""


def _needed_sensors() -> list[str]:
    names: list[str] = []
    for _slot, sw, sig, _uid, _col, _to in NEW_COLUMNS:
        for suffix in ODD_SUFFIXES:
            names.append("IS%d:%s" % (sw, suffix))
        for suffix in EVEN_SUFFIXES:
            names.append("IS%d:%s" % (sig, suffix))
    return names


def ensure_columns(text: str) -> str:
    from check_bean_comments import ctc_comment, ctc_user_name, refresh_comments

    missing_sensors = [name for name in _needed_sensors() if "<systemName>%s</systemName>" % name not in text]
    if missing_sensors:
        blobs = []
        for name in missing_sensors:
            blobs.append(
                SENSOR_XML.format(
                    sys=name,
                    user=ctc_user_name(name) or name,
                    comment=ctc_comment(name) or "",
                )
            )
        insert = "".join(blobs)
        marker = "      <systemName>IS40:LOCKTOGGLE</systemName>"
        idx = text.find(marker)
        if idx < 0:
            raise RuntimeError("IS40:LOCKTOGGLE sensor not found")
        end = text.find("</sensor>", idx) + len("</sensor>")
        text = text[:end] + "\n" + insert + text[end:]

    added = 0
    for _slot, sw, sig, uid, col, turnout in NEW_COLUMNS:
        if re.search(
            r"<ctcCodeButtonData>\s*<UniqueID>%d</UniqueID>" % uid,
            text,
        ):
            continue
        if re.search(
            r"<SwitchNumber>%d</SwitchNumber>" % sw,
            text,
        ):
            continue

        def display(number: int, suffix: str) -> str:
            system = "IS%d:%s" % (number, suffix)
            return ctc_user_name(system) or system

        xml = COLUMN_XML.format(
            uid=uid,
            sw=sw,
            sig=sig,
            col=col,
            turnout=turnout,
            os=OS_SENSOR[turnout],
            cb=display(sig, "CB"),
            sidi_l=display(sig, "LDGK"),
            sidi_n=display(sig, "NGK"),
            sidi_r=display(sig, "RDGK"),
            sidl_l=display(sig, "LDGL"),
            sidl_n=display(sig, "NGL"),
            sidl_r=display(sig, "RDGL"),
            swdi_n=display(sw, "SWNI"),
            swdi_r=display(sw, "SWRI"),
            swdl=display(sw, "LEVER"),
            callon=display(sig, "CALLON"),
            lock=display(sig, "LOCKTOGGLE"),
            unlocked=display(sig, "UNLOCKEDINDICATOR"),
        )
        if "</ctcdata>" not in text:
            raise RuntimeError("no </ctcdata>")
        text = text.replace("</ctcdata>", xml + "  </ctcdata>", 1)
        added += 1

    text = re.sub(
        r"<NextUniqueNumber>\d+</NextUniqueNumber>",
        "<NextUniqueNumber>36</NextUniqueNumber>",
        text,
        count=1,
    )
    text, _n = refresh_comments(text)
    return text


def main() -> int:
    write = "--apply" in sys.argv
    if write:
        paths.exit_if_overridden(Path(__file__).name)
    from hartlib.layout import parked

    if "uss" in parked.PARKED:  # its sensors and panel are in the parked file (hartlib.layout.parked)
        print("SKIPPED: the USS CTC machine is parked (hartlib.layout.parked.PARKED); tables.xml holds none of it")
        return 0
    for path in [paths.TABLES_XML]:
        if not path.is_file():
            continue
        updated = ensure_columns(path.read_text(encoding="utf-8"))
        print("%s: columns ready" % path.relative_to(ROOT))
        if write:
            from hartlib.layout import tables_build

            try:
                tables_build.refuse_generated(path, Path(__file__).name)
            except tables_build.GeneratedTablesError as exc:
                print(exc, file=sys.stderr)
                return 1
            path.write_text(updated, encoding="utf-8")
    if not write:
        print("dry-run (pass --apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
