#!/usr/bin/env hart-python
"""The layout's status lights for the status portal, in the owner's order: data/layout.json.

  mqtt    the broker      Mosquitto active on the Pi and listening on port 1883 (owner: green while the broker works)
  bridge  lcos-bridge     the bridge service on the Pi (serial_to_mqtt): systemd says active
  lcos    Bridge HBLOOP   the panel's LCOS lamp sensor, read from JMRI's JSON server: ACTIVE = the LCOS link is up
  cs      the CS-105      answers an LCC Verify Node ID, sent by jmri/layouts/hart/scripts/cs105_ping.py inside JMRI

Each value is "on", "off" or "unknown". The CS light is the last ping's cached answer in /tmp/hart_cs_status on the Pi (unknown after 20 minutes);
a build pings only when that answer is older than 10 minutes. Bridge, MQTT and CS come from one ssh call per build (HART_PI_SSH from
tools/env/load_env.sh, BatchMode): systemctl and ss read locally on the Pi, and a ping goes through JMRI's command
channel (/tmp/jmri_cmd.py, the one ops/hart-ops/bin/cs105.sh uses), skipped when another command is waiting there. Its
answer carries a token, so another command's result is never taken for it. LCOS comes from JMRI's JSON server, found in the panel lamp list
(hartlib.layout.hand_lists.read_panel_lamps) by user name, at the Pi's address from the network data.
"""

from __future__ import annotations

import importlib.util
import sys
import os
import subprocess
import time
import json
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from collections.abc import Callable

# why: hartlib and the ping script come from HART_REPO's checkout, else the tree above this file that holds hartlib
THIS_TREE = next(p for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir())
REPO = Path(os.environ.get("HART_REPO") or THIS_TREE)
sys.path.insert(0, str(REPO / "tools/hartlib/src"))
from hartlib.layout import hand_lists  # why: the panel lamp list is read through hartlib, never directly

LAMPS = {"lcos": "Bridge HBLOOP"}
PING = REPO / "jmri/layouts/hart/scripts/cs105_ping.py"
STAMP = REPO / "tools/hosts/jmri_cmd_stamp.py"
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
PING_AFTER = 600

REMOTE = r"""
echo "bridge=$(systemctl is-active lcos-bridge 2>/dev/null)"
echo "broker=$(systemctl is-active mosquitto 2>/dev/null)"
echo "listening=$(ss -Hltn '( sport = :1883 )' 2>/dev/null | grep -c .)"
echo "now=$(date +%s)"
cache="$(cat __CACHE__ 2>/dev/null)"
echo "cache=$cache"
set -- $cache
if [ -n "$2" ] && [ "$2" -ge 0 ] 2>/dev/null && [ $(( $(date +%s) - $2 )) -ge 0 ] && [ $(( $(date +%s) - $2 )) -lt __PING_AFTER__ ]; then exit 0; fi
if [ ! -f /tmp/jmri_watcher.ready ]; then echo "ping=nowatcher"; exit 0; fi
if [ -e /tmp/jmri_cmd.py ]; then echo "ping=busy"; exit 0; fi
cat > /tmp/jmri_cmd.py.tmp <<'PY'
__SCRIPT__
PY
mv /tmp/jmri_cmd.py.tmp /tmp/jmri_cmd.py
for i in $(seq 1 20); do
  if grep -q "__TOKEN__" /tmp/jmri_cmd.out 2>/dev/null; then
    line="$(grep "__TOKEN__" /tmp/jmri_cmd.out)"; set -- $line; case "$2" in up|down) echo "$2 $(date +%s)" > __CACHE__;; esac
    echo "ping=$line"; exit 0
  fi
  sleep 0.5
done
echo "ping=timeout"
"""


def parse(out: str, token: str) -> dict[str, str]:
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
    words = kv.get("ping", "").split()
    cs = "unknown"
    if len(words) >= 2 and words[0] == token:
        cs = {"up": "on", "down": "off"}.get(words[1], "unknown")
    else:  # why: no answer to this build's ping (none sent, busy, timeout); a fresh cache still counts
        cs = cached_cs(kv.get("cache", ""), kv.get("now", ""))
    return {"bridge": bridge, "mqtt": mqtt, "cs": cs}


def cached_cs(cache: str, now: str) -> str:
    words = cache.split()
    if len(words) != 2 or not words[1].isdigit() or not now.isdigit() or not 0 <= int(now) - int(words[1]) <= MAX_AGE:
        return "unknown"
    return {"up": "on", "down": "off"}.get(words[0], "unknown")


def stamp_job(script: str, writer: str) -> str:
    # why: the Pi watcher refuses a job without the stamp line that jmri_cmd_stamp.py writes
    spec = importlib.util.spec_from_file_location("jmri_cmd_stamp", STAMP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.stamp(script.encode("utf-8"), writer).decode("utf-8")


def pi_checks(run: Callable[..., Any] = subprocess.run, token: str | None = None) -> dict[str, str]:
    """One ssh call: the bridge, the broker and the CS-105 light. All unknown when ssh fails."""
    unknown = {"bridge": "unknown", "mqtt": "unknown", "cs": "unknown"}
    token = token or f"hartstatus{int(time.time())}{os.getpid()}"
    try:
        target = run(
            ["bash", "-c", 'source tools/env/load_env.sh && echo "$HART_PI_SSH"'],
            capture_output=True,
            text=True,
            cwd=str(REPO),
            timeout=10,
        ).stdout.strip()
        if not target:
            return unknown
        script = PING.read_text(encoding="utf-8").replace("__TOKEN__", token)
        script = stamp_job(script, "status")
        remote = (
            REMOTE.replace("__SCRIPT__", script).replace("__TOKEN__", token).replace("__PING_AFTER__", str(PING_AFTER))
        )
        done = run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=4", "-o", "LogLevel=ERROR", target, "bash -s"],
            input=remote.replace("__CACHE__", CACHE),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return unknown
    if done.returncode == 255:  # ssh itself failed
        return unknown
    return parse(done.stdout, token)


def build(
    netdata: dict[str, Any] | None, built: str, fetch: Fetch = fetch_json, run: Callable[..., Any] = subprocess.run
) -> dict[str, Any]:
    host = ((netdata or {}).get("hosts") or {}).get("pi")
    got = {**lamps(host, sensor_names(), fetch), **pi_checks(run)}
    return {"schema": 1, "built": built, "lamps": {k: got.get(k, "unknown") for k in ORDER}}
