#!/usr/bin/env python3
"""The throwaway profile the PanelPro smoke test runs on (tools/hosts/panelpro_session.sh, pp_sandbox).

  copy           copy the profile folder and its user files into --out, point the copy at the copied user
                 files and every MQTT connection in it at a closed port on this computer, and print the
                 copy's profile.xml. The profile copied from is only read.
  offline-check  refuse unless every MQTT connection in the profile.xml, shared and node, names that
                 closed port, and nothing answers there

A test never publishes to the layout (R74): PanelPro reaches no broker during the run.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import socket
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import panelpro_profile as pp  # its folder is this script's own; it puts hartlib on the path

BROKER_HOST = "127.0.0.1"
PORT_VAR = "HART_PANELPRO_BROKER_PORT"  # the closed port, for the tests; the host is always this computer
_CONNECTION = re.compile(r"<(?:[\w-]+:)?connection\b[^<>]*>")


def broker_port() -> str:
    return os.environ.get(PORT_VAR) or "1"


def _profile_files(profile: Path, name: str) -> list[Path]:
    # why: JMRI reads a node folder's file in place of the shared one on that computer
    return [p for p in [profile.parent / name, *sorted(profile.parent.glob(f"*/{name}"))] if p.is_file()]


def _set(tag: str, name: str, value: str) -> str:
    new, count = re.subn(rf'(\s{name}=)"[^"]*"', lambda m: f'{m.group(1)}"{value}"', tag)
    return new if count else re.sub(r"\s*(/?)>$", lambda m: f' {name}="{value}"{m.group(1)}>', tag)


def _offline_tag(match: re.Match[str]) -> str:
    tag = match.group(0)
    if ".mqtt." not in tag:
        return tag
    for name, value in (("address", BROKER_HOST), ("port", broker_port()), ("mdnsConfigure", "false")):
        tag = _set(tag, name, value)
    return tag


def _rewrite(path: Path, edit) -> None:
    old = path.read_bytes().decode("utf-8", errors="surrogateescape")
    new = edit(old)
    if new != old:
        path.write_bytes(new.encode("utf-8", errors="surrogateescape"))


def _repoint(folder: Path, moved: list[tuple[Path, Path]]) -> None:
    """Turn each path the copied profile holds into the folder it was copied from into the copy's."""
    forms: list[tuple[str, str]] = []
    for old, new in moved:
        forms.append((str(old), str(new)))
        if old.is_relative_to(Path.home()):
            rel = old.relative_to(Path.home()).as_posix()
            forms += [(f"home:{rel}", str(new)), (f"home\\:{rel}", str(new))]
    for path in [*folder.rglob("*.xml"), *folder.rglob("*.properties")]:
        for old, new in forms:
            _rewrite(path, lambda text: re.sub(re.escape(old) + r"(?![\w.-])", lambda _m: new, text))


def _use_user_files(profile: Path, user_files: Path) -> None:
    line = f"{pp.USER_FILES_KEY}={user_files}/"
    key = re.compile(rf"^[ \t]*{re.escape(pp.USER_FILES_KEY)}[ \t=:].*$", re.MULTILINE)
    shared = profile.parent / "profile.properties"
    for path in _profile_files(profile, "profile.properties"):
        _rewrite(path, lambda text: key.sub(lambda _m: line, text))
    if not shared.is_file() or not key.search(shared.read_text(encoding="utf-8", errors="surrogateescape")):
        with shared.open("a", encoding="utf-8") as f:
            f.write(f"\n{line}\n")


def make_copy(profile: Path, out: Path) -> Path:
    """Copy `profile`'s folder and user files under `out`, offline, and return the copy's profile.xml."""
    if pp.backup_path(profile).exists() or pp.seal_path(profile).exists():
        raise pp.ProfileError(
            f"{pp.backup_path(profile)} is left from a wrapper run that did not finish.\n"
            f"  Quit the PanelPro it left, then\n  {pp.recovery_command(profile)}"
        )
    source = profile.parent.parent
    source_files = pp.profile_user_files(source)
    folder, user_files = out / "Smoke.jmri", out / "userfiles"
    try:
        shutil.copytree(source, folder, ignore_dangling_symlinks=True)
        if source_files.is_dir():
            shutil.copytree(source_files, user_files, ignore_dangling_symlinks=True)
        else:
            user_files.mkdir()
    except (OSError, shutil.Error) as exc:
        raise pp.ProfileError(f"cannot copy {source} and {source_files} to {out}: {exc}") from exc
    copy = folder / "profile" / "profile.xml"
    _repoint(folder, [(source_files, user_files), (source, folder)])
    _use_user_files(copy, user_files)
    for path in _profile_files(copy, "profile.xml"):
        _rewrite(path, lambda text: _CONNECTION.sub(_offline_tag, text))
    return copy


def offline_check(profile: Path) -> None:
    port = broker_port()
    for path in _profile_files(profile, "profile.xml"):
        try:
            root = ET.parse(path).getroot()
        except (OSError, ET.ParseError) as exc:
            raise pp.ProfileError(f"cannot read the MQTT connection in {path}: {exc}") from exc
        for conn in root.iter():
            if conn.tag.rsplit("}", 1)[-1] != "connection" or ".mqtt." not in conn.get("class", ""):
                continue
            named = (conn.get("address"), conn.get("port"))
            if named != (BROKER_HOST, port) or conn.get("mdnsConfigure") == "true":
                raise pp.ProfileError(f"{path} still names the MQTT broker {named[0]}:{named[1]}; PanelPro not started")
    try:
        with socket.create_connection((BROKER_HOST, int(port)), timeout=5):
            pass
    except ConnectionRefusedError:
        return
    except (OSError, ValueError) as exc:
        raise pp.ProfileError(f"cannot tell whether {BROKER_HOST}:{port} is closed ({exc}); PanelPro not started")
    raise pp.ProfileError(f"something answers on {BROKER_HOST}:{port}, which must be closed; PanelPro not started")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=("copy", "offline-check"))
    ap.add_argument("--profile", type=Path, required=True)
    ap.add_argument("--out", type=Path, help="copy: the empty folder to copy into")
    args = ap.parse_args()
    if args.action == "copy" and not args.out:
        ap.error("copy requires --out")
    try:
        if args.action == "copy":
            print(make_copy(args.profile, args.out))
        else:
            offline_check(args.profile)
    except pp.ProfileError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
