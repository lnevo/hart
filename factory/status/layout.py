#!/usr/bin/env hart-python
"""The layout's status lights for the status portal, in the owner's order: data/layout.json.

  mqtt    the broker      Mosquitto active on the Pi and listening on port 1883 (owner: green while the broker works)
  bridge  lcos-bridge     the bridge service on the Pi (serial_to_mqtt): systemd says active
  lcos    Bridge HBLOOP   the panel's LCOS lamp sensor, read from JMRI's JSON server: ACTIVE = the LCOS link is up
  cs      the CS-105      answers an LCC Verify Node ID, sent every 5 minutes by jmri/layouts/hart/scripts/cs105_status.py in JMRI

Each value is "on", "off" or "unknown". The CS light is that timer's cached answer in /tmp/hart_cs_status on the Pi (unknown
after 20 minutes); the build only reads it and sends nothing to JMRI. Bridge, MQTT and CS come from one ssh call per build
(HART_PI_SSH from tools/env/load_env.sh, BatchMode; pi_reads.py shares its login): systemctl, ss and the cache file, read locally on the Pi. LCOS comes from
JMRI's JSON server, found in the panel lamp list (hartlib.layout.hand_lists.read_panel_lamps) by user name, at the Pi's address
from the network data.
"""

from __future__ import annotations

import sys
import os
import subprocess
import json
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from collections.abc import Callable, Sequence

# why: hartlib comes from HART_REPO's checkout, else the tree above this file that holds hartlib
THIS_TREE = next(p for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir())
REPO = Path(os.environ.get("HART_REPO") or THIS_TREE)
sys.path.insert(0, str(REPO / "tools/hartlib/src"))
from hartlib.layout import hand_lists  # why: the panel lamp list is read through hartlib, never directly

LAMPS = {"lcos": "Bridge HBLOOP"}
ORDER = ("mqtt", "bridge", "lcos", "cs")
PORT = 12080
TIMEOUT = 4
STATES = {2: "on", 4: "off"}
Fetch = Callable[[str], Any]


def sensor_names() -> dict[str, str]:
    """{lamp key: JMRI system name} for LAMPS, from the panel lamp list (hartlib.layout.hand_lists.read_panel_lamps)."""
    by_user = {lamp.user_name: lamp.system_name for lamp in hand_lists.read_panel_lamps()}
    return {key: by_user[user] for key, user in LAMPS.items() if by_user.get(user)}


def fetch_json(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=TIMEOUT) as r:  # why: a LAN address from the network data
        return json.load(r)


def lamps(host: str | None, names: dict[str, str], fetch: Fetch = fetch_json) -> dict[str, str]:
    """{lamp key: "on" | "off" | "unknown"}; every lamp unknown when there is no host or JMRI does not answer."""
    out = dict.fromkeys(LAMPS, "unknown")
    if not host:
        return out
    for key, name in names.items():
        try:
            doc = fetch(f"http://{host}:{PORT}/json/sensor/{urllib.parse.quote(name, safe=':')}")
            out[key] = STATES.get(int(doc["data"]["state"]), "unknown")
        except (OSError, ValueError, KeyError, TypeError):
            out[key] = "unknown"
    return out


CACHE = "/tmp/hart_cs_status"
MAX_AGE = 1200

REMOTE = r"""
echo "bridge=$(systemctl is-active lcos-bridge 2>/dev/null)"
echo "broker=$(systemctl is-active mosquitto 2>/dev/null)"
echo "listening=$(ss -Hltn '( sport = :1883 )' 2>/dev/null | grep -c .)"
echo "now=$(date +%s)"
echo "cache=$(cat __CACHE__ 2>/dev/null)"
"""


def parse(out: str) -> dict[str, str]:
    """{bridge, mqtt, cs: on | off | unknown} from the remote script's key=value lines."""
    kv = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    bridge = {"active": "on", "": "unknown"}.get(kv.get("bridge", ""), "off")
    broker, listening = kv.get("broker", ""), kv.get("listening", "")
    mqtt = (
        "unknown"
        if not broker
        else "on"
        if broker == "active" and listening.isdigit() and int(listening) > 0
        else "off"
    )
    return {"bridge": bridge, "mqtt": mqtt, "cs": cached_cs(kv.get("cache", ""), kv.get("now", ""))}


def cached_cs(cache: str, now: str) -> str:
    words = cache.split()
    if len(words) != 2 or not words[1].isdigit() or not now.isdigit() or not 0 <= int(now) - int(words[1]) <= MAX_AGE:
        return "unknown"
    return {"up": "on", "down": "off"}.get(words[0], "unknown")


UNKNOWN = {"bridge": "unknown", "mqtt": "unknown", "cs": "unknown"}


def pi_checks(
    run: Callable[..., Any] = subprocess.run, ssh_options: Sequence[str] = (), wait: float = 30
) -> dict[str, str]:
    """One ssh call: the bridge, the broker and the CS-105 light. All unknown when ssh fails."""
    try:
        target = run(
            ["bash", "-c", 'source tools/env/load_env.sh && echo "$HART_PI_SSH"'],
            capture_output=True,
            text=True,
            cwd=str(REPO),
            timeout=10,
        ).stdout.strip()
        if not target:
            return dict(UNKNOWN)
        done = run(
            [
                "ssh",
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=10",
                "-o",
                "LogLevel=ERROR",
                *ssh_options,
                target,
                "bash -s",
            ],
            input=REMOTE.replace("__CACHE__", CACHE),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=wait,
        )
    except (OSError, subprocess.SubprocessError):
        return dict(UNKNOWN)
    if done.returncode == 255:  # ssh itself failed
        return dict(UNKNOWN)
    return parse(done.stdout)


def build(
    netdata: dict[str, Any] | None, built: str, checks: Callable[[], dict[str, str]], fetch: Fetch = fetch_json
) -> dict[str, Any]:
    host = ((netdata or {}).get("hosts") or {}).get("pi")
    # why: checks is asked last: it waits for the ssh reads, which go on beside the lamp request
    got = {**lamps(host, sensor_names(), fetch), **checks()}
    return {"schema": 1, "built": built, "lamps": {k: got.get(k, "unknown") for k in ORDER}}
