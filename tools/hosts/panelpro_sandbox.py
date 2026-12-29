#!/usr/bin/env python3
"""The throwaway profile the PanelPro smoke test runs on (tools/hosts/panelpro_session.sh, pp_sandbox).

  free-port      print a random port on this computer that nothing answers on
  broker-config  write the private mosquitto's own configuration: one listener on this computer, nothing else
  broker-ready   exit 0 once the broker on --port answers and records a publish in its --log
  copy           copy the profile folder and its user files into --out, point the copy at the copied user
                 files and every MQTT connection in it at --port on this computer, and print the copy's
                 profile.xml. The profile copied from is only read.
  offline-check  refuse unless every MQTT connection in the profile.xml, shared and node, names exactly that
  published      list what the broker's --log records as published; fail on any topic a load and quit may not publish

A test never publishes to the layout (R74): PanelPro talks only to a mosquitto the run starts, empty, on this
computer, with no bridge (tools/hosts/panelpro_session.sh, pp_start_broker).
"""

from __future__ import annotations

import argparse
import re
import shutil
import socket
import struct
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import panelpro_profile as pp  # its folder is this script's own; it puts hartlib on the path

BROKER_HOST = "127.0.0.1"
PROBE_TOPIC = "hart/smoke/probe"  # the run's own publish: it shows the broker is ours and its log records publishes
# All a load and quit may publish, under a connection's channel prefix: the last will's topic (JMRI clears it on
# connect) and, by the connection's send setting for sensors (11.3), sensor state. Anything else fails the test.
STATE_TOPIC = "track/state"
SENSOR_SEND, SENSOR_TOPIC = "11.3", "track/sensor/{0}"
_PUBLISH = re.compile(r"Received PUBLISH from \S+ \(d\d, q\d, r\d, m\d+, '(.*)', \.\.\. ")
_CONNECTION = re.compile(r"<(?:[\w-]+:)?connection\b[^<>]*>")


def _profile_files(profile: Path, name: str) -> list[Path]:
    # why: JMRI reads a node folder's file in place of the shared one on that computer
    return [p for p in [profile.parent / name, *sorted(profile.parent.glob(f"*/{name}"))] if p.is_file()]


def _set(tag: str, name: str, value: str) -> str:
    new, count = re.subn(rf'(\s{name}=)"[^"]*"', lambda m: f'{m.group(1)}"{value}"', tag)
    return new if count else re.sub(r"\s*(/?)>$", lambda m: f' {name}="{value}"{m.group(1)}>', tag)


def _offline_tag(tag: str, port: int) -> str:
    if ".mqtt." not in tag:
        return tag
    for name, value in (("address", BROKER_HOST), ("port", str(port)), ("mdnsConfigure", "false")):
        tag = _set(tag, name, value)
    return tag


def _answers(port: int) -> bool:
    try:
        with socket.create_connection((BROKER_HOST, port), timeout=5):
            return True
    except ConnectionRefusedError:
        return False
    except OSError as exc:
        raise pp.ProfileError(f"cannot tell whether {BROKER_HOST}:{port} is free ({exc}); PanelPro not started")


def free_port(wanted: int | None = None) -> int:
    """A port nothing answers on: `wanted` (the tests), else one the system picks."""
    if wanted is None:
        with socket.socket() as s:
            s.bind((BROKER_HOST, 0))
            wanted = s.getsockname()[1]
    if _answers(wanted):
        raise pp.ProfileError(f"something already answers on {BROKER_HOST}:{wanted}; PanelPro not started")
    return wanted


def broker_config(port: int, out: Path) -> None:
    out.write_text(
        f"listener {port} {BROKER_HOST}\nallow_anonymous true\npersistence false\nlog_dest stderr\nlog_type all\n",
        encoding="utf-8",
    )


def _packet(kind: int, body: bytes) -> bytes:
    return bytes([kind, len(body)]) + body  # both probe packets are under 128 bytes


def _text(value: str) -> bytes:
    return struct.pack("!H", len(value)) + value.encode()


def _probe(port: int) -> bool:
    """Connect as an MQTT 3.1.1 client and publish PROBE_TOPIC; True when the broker accepted the connection."""
    with socket.create_connection((BROKER_HOST, port), timeout=5) as s:
        s.sendall(_packet(0x10, _text("MQTT") + bytes([4, 2, 0, 30]) + _text("hart-smoke-probe")))
        if s.recv(4)[:1] != b"\x20":
            return False
        s.sendall(_packet(0x30, _text(PROBE_TOPIC) + b"probe") + _packet(0xE0, b""))
    return True


def _topics(log: Path) -> list[str]:
    return _PUBLISH.findall(log.read_text(encoding="utf-8", errors="replace"))


def broker_ready(port: int, log: Path, seconds: float = 10) -> None:
    end = time.monotonic() + seconds
    sent = False
    while time.monotonic() < end:
        try:
            sent = sent or _probe(port)
        except OSError:
            pass
        if sent and PROBE_TOPIC in _topics(log):
            return
        time.sleep(0.1)
    raise pp.ProfileError(f"the private broker on {BROKER_HOST}:{port} did not answer and record; PanelPro not started")


def _mqtt_connections(profile: Path):
    for path in _profile_files(profile, "profile.xml"):
        try:
            root = ET.parse(path).getroot()
        except (OSError, ET.ParseError) as exc:
            raise pp.ProfileError(f"cannot read the MQTT connection in {path}: {exc}") from exc
        for conn in root.iter():
            if conn.tag.rsplit("}", 1)[-1] == "connection" and ".mqtt." in conn.get("class", ""):
                yield path, conn


def allowed_patterns(profile: Path) -> list[re.Pattern[str]]:
    """The topics a load and quit may publish, under each connection's channel prefix and settings."""
    found = set()
    for _path, conn in _mqtt_connections(profile):
        options = {
            o.findtext("{*}name", ""): o.findtext("{*}value", "") or ""
            for o in conn.iter()
            if o.tag.rsplit("}", 1)[-1] == "option"
        }
        channel = options.get("0 MQTTchannel", "")
        channel = re.escape(channel if channel.strip() else "")
        send = options.get(SENSOR_SEND, SENSOR_TOPIC)
        send = send if "{0}" in send else send + "{0}"
        found.add(channel + re.sub(r"\\\{\d+\\\}", "[^/]+", re.escape(send)))
        will = options.get("LastWillTopic", STATE_TOPIC)
        if will:
            found.add(channel + re.escape(will))
    return [re.compile(p) for p in sorted(found)]


def published(profile: Path, log: Path) -> list[str]:
    """The topics PanelPro published, from the broker's log; raises on one not allowed or a log that records none."""
    topics = _topics(log)
    if PROBE_TOPIC not in topics:
        raise pp.ProfileError(f"{log} does not record the run's own publish: what PanelPro published is unknown")
    seen = sorted(set(topics) - {PROBE_TOPIC})
    patterns = allowed_patterns(profile)
    refused = [t for t in seen if not any(p.fullmatch(t) for p in patterns)]
    if refused:
        raise pp.ProfileError("PanelPro published topics a test may not: " + ", ".join(refused))
    return seen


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


def make_copy(profile: Path, out: Path, port: int) -> Path:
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
        _rewrite(path, lambda text: _CONNECTION.sub(lambda m: _offline_tag(m.group(0), port), text))
    return copy


def offline_check(profile: Path, port: int) -> None:
    for path, conn in _mqtt_connections(profile):
        named = (conn.get("address"), conn.get("port"))
        if named != (BROKER_HOST, str(port)) or conn.get("mdnsConfigure") == "true":
            raise pp.ProfileError(f"{path} still names the MQTT broker {named[0]}:{named[1]}; PanelPro not started")


def _run(args: argparse.Namespace) -> None:
    if args.action == "free-port":
        print(free_port(args.port))
    elif args.action == "broker-config":
        broker_config(args.port, args.out)
    elif args.action == "broker-ready":
        broker_ready(args.port, args.log)
    elif args.action == "copy":
        print(make_copy(args.profile, args.out, args.port))
    elif args.action == "offline-check":
        offline_check(args.profile, args.port)
    else:
        seen = published(args.profile, args.log)
        print(f"PanelPro published {len(seen)} topics to the private broker, all allowed: {', '.join(seen) or 'none'}")


# what each action needs besides its name
NEEDS = {
    "free-port": (),
    "broker-config": ("port", "out"),
    "broker-ready": ("port", "log"),
    "copy": ("profile", "out", "port"),
    "offline-check": ("profile", "port"),
    "published": ("profile", "log"),
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=NEEDS)
    ap.add_argument("--profile", type=Path)
    ap.add_argument("--out", type=Path, help="copy: the folder to copy into; broker-config: the file to write")
    ap.add_argument("--port", type=int)
    ap.add_argument("--log", type=Path, help="the private broker's log")
    args = ap.parse_args()
    missing = [n for n in NEEDS[args.action] if getattr(args, n) is None]
    if missing:
        ap.error(f"{args.action} requires --{' --'.join(missing)}")
    try:
        _run(args)
    except pp.ProfileError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
