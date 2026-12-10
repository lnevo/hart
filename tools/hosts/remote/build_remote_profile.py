#!/usr/bin/env python3
"""The remote dispatcher's JMRI profile zip (wiki/projects/remote-dispatch.md, stage 4)."""

from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
TEMPLATE = ROOT / "tools/hosts/remote"
TABLES = ROOT / "jmri/layouts/hart/output/tables.xml"
JYTHON_LIST = ROOT / "tools/hosts/pi/jython_scripts.txt"
RESOURCES = ROOT / "jmri/resources"
OVERLAY = ROOT / "jmri/scripts/mqtt_overlay"
OVERLAY_FILES = ("hart-mqtt-race-fix.jar", "MqttAdapter.java")
FOLDER = "HART_Remote.jmri"
FIXED_DATE = (2026, 1, 1, 0, 0, 0)
LOADED_ROLES = ("sibling", "part")

_STARTUP_SCRIPT = re.compile(r'name="preference:jython/([^"/]+\.py)" type="ScriptFile"')
_PREFERENCE = re.compile(r"""preference:([^"'<>\s]+)""")
_MQTT_ADDRESS = re.compile(r'(<connection [^>]*\baddress=")([^"]*)("[^>]*\bmanufacturer="MQTT")')


class ProfileError(Exception):
    pass


class Entry(NamedTuple):
    name: str
    data: bytes


def startup_scripts(profile_xml: str) -> list[str]:
    return _STARTUP_SCRIPT.findall(profile_xml)


def with_address(profile_xml: str, address: str) -> str:
    new, count = _MQTT_ADDRESS.subn(lambda m: m.group(1) + address + m.group(3), profile_xml)
    if count != 1:
        raise ProfileError("the template has %d MQTT connections, expected 1" % count)
    return new


def jython_files(scripts: list[str]) -> list[Path]:
    rows = [
        line.split()
        for line in JYTHON_LIST.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    by_name = {Path(rel).name: ROOT / rel for _role, rel in rows}
    missing = [s for s in scripts if s not in by_name]
    if missing:
        raise ProfileError("Start Up scripts not in %s: %s" % (JYTHON_LIST.relative_to(ROOT), ", ".join(missing)))
    files = [by_name[s] for s in scripts] + [ROOT / rel for role, rel in rows if role in LOADED_ROLES]
    absent = [str(f.relative_to(ROOT)) for f in files if not f.is_file()]
    if absent:
        raise ProfileError("Jython the list names is not in the repo: " + ", ".join(absent))
    return files


def preference_paths(tables_xml: str) -> tuple[list[str], list[str]]:
    paths = sorted(set(_PREFERENCE.findall(tables_xml)))
    scripts = [p.removeprefix("jython/") for p in paths if p.startswith("jython/") and p.count("/") == 1]
    resources = [p for p in paths if p.startswith("resources/")]
    other = [p for p in paths if p.removeprefix("jython/") not in scripts and p not in resources]
    if other:
        raise ProfileError("tables.xml names preference: paths the profile cannot hold: " + ", ".join(other))
    return scripts, resources


def entries(address: str | None = None) -> list[Entry]:
    profile_xml = (TEMPLATE / "profile/profile.xml").read_text(encoding="utf-8")
    if address is not None:
        profile_xml = with_address(profile_xml, address)
    tables_xml = TABLES.read_text(encoding="utf-8")
    out = [
        Entry(FOLDER + "/profile/profile.xml", profile_xml.encode("utf-8")),
        Entry(FOLDER + "/profile/profile.properties", (TEMPLATE / "profile/profile.properties").read_bytes()),
        Entry(FOLDER + "/tables.xml", tables_xml.encode("utf-8")),
    ]
    named_scripts, resources = preference_paths(tables_xml)
    scripts = startup_scripts(profile_xml)
    scripts += [s for s in named_scripts if s not in scripts]
    out += [Entry(FOLDER + "/jython/" + f.name, f.read_bytes()) for f in jython_files(scripts)]
    for rel in resources:
        src = RESOURCES / rel.removeprefix("resources/")
        if not src.is_file():
            raise ProfileError("tables.xml names preference:%s, which is not in jmri/resources" % rel)
        out.append(Entry(FOLDER + "/" + rel, src.read_bytes()))
    out += [Entry("mqtt-fix/" + name, (OVERLAY / name).read_bytes()) for name in OVERLAY_FILES]
    out.append(Entry("mqtt-fix/README.txt", (TEMPLATE / "mqtt-fix-README.txt").read_bytes()))
    names = [e.name for e in out]
    if len(names) != len(set(names)):
        raise ProfileError("two files would land at the same path in the profile")
    return sorted(out)


def write_zip(out: Path, files: list[Entry]) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for e in files:
            info = zipfile.ZipInfo(e.name, FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, e.data)
    tmp.replace(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the remote dispatcher's JMRI profile zip.")
    parser.add_argument("--out", type=Path, required=True, help="the zip to write")
    parser.add_argument("--address", help="MQTT address in place of the template's (a test inside the house)")
    args = parser.parse_args(argv)
    try:
        files = entries(args.address)
    except (ProfileError, OSError) as e:
        print("build_remote_profile: %s" % e, file=sys.stderr)
        return 1
    write_zip(args.out, files)
    print("Built %s (%d files)" % (args.out, len(files)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
