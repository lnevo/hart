"""The signal twin's JMRI profile and settings folder: no connection but the internal one, JSON server on one port.

``write_profile`` makes ``<scratch>/settings/twin.jmri`` with an empty connection list and these startup actions:
load the twin tables copy, run the twin's own read-only Jython scripts if asked (``ALLOWED_SCRIPTS``: the SML dump
the scenarios read and, with their ``--probe``, the SML probe), then start the JSON server. ``check_profile`` is the
safety check the runner calls before JMRI starts: it refuses a profile that names a connection, an MQTT or other
hardware class, a file other than the twin copy, a script outside ``ALLOWED_SCRIPTS``, another startup action, or a
user file that is not an image. A GUI JMRI stops at a modal dialog for a panel icon it cannot find, so
``install_images`` copies the images the twin tables name as ``preference:`` from the repo's ``jmri/`` folder (the
source of JMRI_UserFiles' ``resources/``) into the twin's user files; nothing else goes there, so no Jython a LogixNG
names can run. JMRI is not patched; this is an ordinary profile in a scratch folder.
"""

from __future__ import annotations

import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import NamedTuple

from twin_tables import TwinError, paths

PROFILE_NAME = "twin.jmri"
PROFILE_ID = "HART_signal_twin.5197a1d0"
JSON_ACTION = "jmri.server.json.JsonServerAction"
ALLOWED_ACTIONS = frozenset({JSON_ACTION})
SML_DUMP_SCRIPT = Path(__file__).resolve().parent / "jython" / "sml_dump.py"
SML_PROBE_SCRIPT = Path(__file__).resolve().parent / "jython" / "sml_probe.py"  # scenarios.py --probe only
ALLOWED_SCRIPTS = frozenset({SML_DUMP_SCRIPT, SML_PROBE_SCRIPT})
AUX_NS = "http://www.netbeans.org/ns/auxiliary-configuration/1"
CONNECTIONS_NS = "http://jmri.org/xml/schema/auxiliary-configuration/connections-2-9-6.xsd"
STARTUP_NS = "http://jmri.org/xml/schema/auxiliary-configuration/startup-4-3-5.xsd"
PERFORM = "jmri.util.startup.configurexml.Perform{}ModelXml"
FORBIDDEN_WORDS = ("mqtt", "openlcb", "loconet", "lcc", "jmri.jmrix.")
# JMRI's ShutdownPreferences: with the store check on, quitting compares the panels to the loaded file and offers a
# Store; its displayDialog=SkipDialog goes further and Stores with no dialog. The twin never Stores, so it is off.
STORE_CHECK_OFF = "jmri-configurexml.enableStoreCheck=false"
IMAGE_SUFFIXES = frozenset({".gif", ".png", ".jpg", ".jpeg", ".svg"})
PREFERENCE_REF = re.compile(r'preference:([^"<>\s]+)')


class TwinProfile(NamedTuple):
    settings: Path  # the JMRI settings folder (--settingsdir)
    profile: Path  # the profile folder (--profile)
    tables: Path  # the twin tables copy the profile loads
    port: int  # the JSON server port
    userfiles: Path  # JMRI_UserFiles for the twin: images only, so no jython a LogixNG names can run


def _profile_xml(tables: Path, scripts: tuple[Path, ...]) -> str:
    performs = (
        f'    <perform xmlns="" class="{PERFORM.format("File")}" enabled="yes" name="{tables}" type="XmlFile"/>\n'
        + "".join(
            f'    <perform xmlns="" class="{PERFORM.format("Script")}" enabled="yes" name="{s}" type="ScriptFile"/>\n'
            for s in scripts
        )
        + f'    <perform xmlns="" class="{PERFORM.format("Action")}" enabled="yes" name="{JSON_ACTION}" '
        f'type="Action">\n      <property name="systemPrefix" value=""/>\n    </perform>\n'
    )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<auxiliary-configuration xmlns="{AUX_NS}">\n'
        f'  <connections xmlns="{CONNECTIONS_NS}"/>\n  <startup xmlns="{STARTUP_NS}">\n{performs}  </startup>\n'
        f"</auxiliary-configuration>\n"
    )


def _properties(root: Path, port: int) -> str:
    return "\n".join(
        [
            f"profile.id={PROFILE_ID}",
            "profile.name=HART signal twin",
            f"jmri-server-json.port={port}",
            f"jmri-implementation.user-files={root / 'userfiles'}/",
            "jmri-managers.allInternalDefaults=true",
            "jmri-util-zeroconf.useIPv4=false",
            "jmri-util-zeroconf.useIPv6=false",
            "jmri-util-zeroconf.useLinkLocal=false",
            "jmri-util-zeroconf.useLoopback=true",
            "jmri-jmrit-logixng-implementation.errorHandlingType=LogError",
            STORE_CHECK_OFF,
            "",
        ]
    )


def write_profile(root: Path, tables: Path, port: int, scripts: tuple[Path, ...] = ()) -> TwinProfile:
    """Write a fresh settings folder and twin profile under ``root``, which must be empty or not exist.
    ``scripts`` run after the tables load, in order; each must be one of ``ALLOWED_SCRIPTS``."""
    unknown = [str(s) for s in scripts if s.resolve() not in ALLOWED_SCRIPTS]
    if unknown:
        raise TwinError(
            f"the twin runs only its own scripts ({', '.join(map(str, sorted(ALLOWED_SCRIPTS)))}), "
            f"not {', '.join(unknown)}"
        )
    if root.exists() and any(root.iterdir()):
        raise TwinError(f"twin profile folder {root} is not empty; give a fresh one")
    if not 1024 < port < 65536:
        raise TwinError(f"JSON port {port} is not a user port")
    settings = root / "settings"
    profile = settings / PROFILE_NAME
    (profile / "profile").mkdir(parents=True)
    (root / "userfiles").mkdir()
    xml = _profile_xml(tables.resolve(), tuple(s.resolve() for s in scripts))
    (profile / "profile" / "profile.xml").write_text(xml, encoding="utf-8")
    (profile / "profile" / "profile.properties").write_text(_properties(root.resolve(), port), encoding="utf-8")
    return TwinProfile(settings, profile, tables.resolve(), port, (root / "userfiles").resolve())


def install_images(twin: TwinProfile, source: Path = paths.JMRI_DIR) -> list[str]:
    """Copy each image the twin tables name as ``preference:<path>`` from ``source`` into the twin's user files;
    return the paths. Other ``preference:`` files (Jython) are not copied. A missing image is refused."""
    text = twin.tables.read_text("utf-8")
    images = sorted({ref for ref in PREFERENCE_REF.findall(text) if Path(ref).suffix.lower() in IMAGE_SUFFIXES})
    for ref in images:
        rel = Path(ref)
        if rel.is_absolute() or ".." in rel.parts:
            raise TwinError(f"the twin tables name the image preference:{ref}, outside the user files")
        src = source / rel
        if not src.is_file():
            raise TwinError(f"the twin tables name the image preference:{ref}, which {source} does not hold")
        dst = twin.userfiles / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    return images


def check_profile(twin: TwinProfile) -> None:
    """Raise TwinError unless the profile has no connection and starts only the twin tables and the JSON server."""
    problems: list[str] = []
    for path in sorted(p for p in twin.profile.rglob("*") if p.is_file() and p.suffix in (".xml", ".properties")):
        text = path.read_text(encoding="utf-8").lower()
        # the twin's own paths may hold any word (a scratch folder or worktree name)
        for own in (twin.tables, twin.userfiles.parent, *ALLOWED_SCRIPTS):
            text = text.replace(str(own).lower(), "")
        problems += [f"{path.name} names {w!r}" for w in FORBIDDEN_WORDS if w in text]
        if path.suffix != ".xml":
            continue
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as exc:
            raise TwinError(f"cannot read {path}: {exc}") from exc
        for connections in root.iter(f"{{{CONNECTIONS_NS}}}connections"):
            problems += [f"{path.name} has a connection <{c.tag}>" for c in connections]
        for perform in root.iter("perform"):
            name, kind = perform.get("name", ""), perform.get("type", "")
            if kind == "XmlFile" and Path(name) != twin.tables:
                problems.append(f"{path.name} loads {name}, not the twin copy {twin.tables}")
            elif kind == "ScriptFile" and Path(name) not in ALLOWED_SCRIPTS:
                problems.append(f"{path.name} runs the script {name}, not one of the twin's own")
            elif kind == "Action" and name not in ALLOWED_ACTIONS:
                problems.append(f"{path.name} starts {name}")
            elif kind not in ("XmlFile", "Action", "ScriptFile"):
                problems.append(f"{path.name} has a startup {kind} {name}")
    props = (twin.profile / "profile/profile.properties").read_text("utf-8").splitlines()
    if f"jmri-server-json.port={twin.port}" not in props:
        problems.append(f"profile.properties does not set the JSON port {twin.port}")
    if STORE_CHECK_OFF not in props or any(line.startswith("jmri-configurexml.displayDialog") for line in props):
        problems.append(f"profile.properties must set {STORE_CHECK_OFF} and no displayDialog (a quit could Store)")
    for path in sorted(twin.userfiles.rglob("*")):
        image = path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        holds_image = path.is_dir() and any(f.is_file() and f.suffix.lower() in IMAGE_SUFFIXES for f in path.rglob("*"))
        if not (image or holds_image):
            problems.append(
                f"user files folder {twin.userfiles} holds {path.relative_to(twin.userfiles)}, "
                "not an image (a LogixNG could run a script there)"
            )
    if problems:
        raise TwinError(f"twin profile {twin.profile} is not safe:\n  " + "\n  ".join(problems))
