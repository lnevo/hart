"""Broker and JMRI addresses for the Mac tools: one setting each, one default.

The Pi runs Mosquitto and JMRI. On the Pi itself the broker is 127.0.0.1;
set HART_MQTT_BROKER there. The Windows box is never the broker.

Lookup order, first set wins:
  broker     HART_MQTT_BROKER, MQTT_HOST or HART_MQTT_HOST (older names), tools/env/hart.env
  port       HART_MQTT_PORT, tools/env/hart.env
  JMRI JSON  HART_JMRI_JSON, JMRI_JSON (older name), tools/env/hart.env
then the default in tools/env/defaults.env, which load_env.sh reads as well.

Any name set in the environment beats hart.env, old names included, so a one-off
`MQTT_HOST=... python3 ...` still works; a stale exported MQTT_HOST also wins, so unset it.
hart.env is found as load_env.sh finds it: HART_ENV_FILE, else HART_REPO_ROOT/tools/env/hart.env.
"""

from __future__ import annotations

import functools
import os
import json
import re
from pathlib import Path
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

try:
    from hartlib import root

    REPO_ROOT: Path | None = root.REPO_ROOT
except ImportError:  # why: hosts imports where only this file was copied, with no checkout around it
    REPO_ROOT = None

DEFAULTS_FILE = (REPO_ROOT or Path(__file__).resolve().parent) / "tools" / "env" / "defaults.env"

BROKER_VARS = ("HART_MQTT_BROKER", "MQTT_HOST", "HART_MQTT_HOST")
PORT_VARS = ("HART_MQTT_PORT",)
JMRI_JSON_VARS = ("HART_JMRI_JSON", "JMRI_JSON")

_VAR = re.compile(r"\$(?:\{(\w+)\}|(\w+))")


# why: the tools that read these settings exit with the message, and tests catch SystemExit; a subclass keeps both.
class HostSettingError(SystemExit):
    pass


def env_file_path() -> Path:
    """HART_ENV_FILE, else <HART_REPO_ROOT or this repo>/tools/env/hart.env, as load_env.sh finds it."""
    override = os.environ.get("HART_ENV_FILE", "").strip()
    if override:
        return Path(override).expanduser()
    repo_root = os.environ.get("HART_REPO_ROOT", "").strip()
    base = Path(repo_root).expanduser() if repo_root else (REPO_ROOT or Path(__file__).resolve().parent)
    path = base / "tools" / "env" / "hart.env"
    if path.exists():
        return path
    main = main_checkout(base)
    return main / "tools" / "env" / "hart.env" if main else path


def main_checkout(base: Path) -> Path | None:
    try:
        line = (base / ".git").read_text(encoding="utf-8").strip()
        gitdir = Path(line.removeprefix("gitdir: ").strip())
        gitdir = gitdir if gitdir.is_absolute() else base / gitdir
        common = Path((gitdir / "commondir").read_text(encoding="utf-8").strip())
    except OSError:
        return None
    common = common if common.is_absolute() else gitdir / common
    return common.resolve().parent


def _value(raw: str, known: Mapping[str, str]) -> str:
    """One shell-style value: quotes kept whole, ' #' comments dropped, $VAR expanded."""
    raw = raw.strip()
    if raw[:1] in ("'", '"') and raw[0] in raw[1:]:
        quote = raw[0]
        value = raw[1 : raw.index(quote, 1)]
        if quote == "'":
            return value
    else:
        value = re.split(r"\s#", raw, maxsplit=1)[0].strip()
    return _VAR.sub(lambda m: known.get(m.group(1) or m.group(2), ""), value)


def read_env_file(path: Path | None = None) -> dict[str, str]:
    """KEY=VALUE lines from hart.env, read like `source` would. Missing file: {}."""
    try:
        text = (path or env_file_path()).read_text(encoding="utf-8")
    except OSError:
        return {}
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, raw = line.partition("=")
        key = key.strip()
        if not key.isidentifier():
            continue
        value = _value(raw, {**os.environ, **values})
        if value:
            values[key] = value
    return values


@functools.lru_cache(maxsize=1)
def _defaults() -> dict[str, str]:
    """tools/env/defaults.env, the one copy of the defaults load_env.sh also reads."""
    values = read_env_file(DEFAULTS_FILE)
    if not values:
        raise HostSettingError(f"hartlib.control.hosts: cannot read the host defaults in {DEFAULTS_FILE}")
    return dict(values)


def default(name: str) -> str:
    """The defaults.env value for NAME; stops with a clear message when it has none."""
    value = _defaults().get(name, "")
    if not value:
        raise HostSettingError(
            f"hartlib.control.hosts: {name} is not set and has no default in {DEFAULTS_FILE}; "
            "put it in tools/env/hart.env (hart.env.example lists it) or the environment"
        )
    return value


def _lookup(
    names: tuple[str, ...], default_name: str, env: Mapping[str, str] | None, file_values: Mapping[str, str] | None
) -> str:
    env = os.environ if env is None else env
    for name in names:
        value = (env.get(name) or "").strip()
        if value:
            return value
    file_values = read_env_file() if file_values is None else file_values
    for name in names:
        value = (file_values.get(name) or "").strip()
        if value:
            return value
    return default(default_name)


def mqtt_broker(env: Mapping[str, str] | None = None, file_values: Mapping[str, str] | None = None) -> str:
    return _lookup(BROKER_VARS, "HART_MQTT_BROKER", env, file_values)


def mqtt_port(env: Mapping[str, str] | None = None, file_values: Mapping[str, str] | None = None) -> int:
    raw = _lookup(PORT_VARS, "HART_MQTT_PORT", env, file_values)
    try:
        return int(raw)
    except ValueError as exc:
        raise HostSettingError(f"HART_MQTT_PORT must be a number, not {raw!r}") from exc


def jmri_json_url(env: Mapping[str, str] | None = None, file_values: Mapping[str, str] | None = None) -> str:
    """JMRI JSON base URL without a trailing slash, e.g. http://<pi>:12080/json."""
    return _lookup(JMRI_JSON_VARS, "HART_JMRI_JSON", env, file_values).rstrip("/")


# why: the STS jmri_ops settings copy (docs/ops/STS_TO_JMRI.md) keeps RPi-JMRI.local, the paste gets HART_JMRI_JSON.
class StsSettingsError(ValueError):
    pass


def jmri_base_url(json_url: str) -> str:
    url = json_url.strip().rstrip("/")
    return url[: -len("/json")] if url.endswith("/json") else url


def sts_tracked_url() -> str:
    return jmri_base_url(default("HART_JMRI_JSON"))


def sts_live_url(env: Mapping[str, str] | None = None, file_values: Mapping[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    file_values = read_env_file() if file_values is None else file_values
    for source in (env, file_values):
        for name in JMRI_JSON_VARS:
            value = (source.get(name) or "").strip()
            if value:
                return jmri_base_url(value)
    raise StsSettingsError(
        "HART_JMRI_JSON is not set on this machine: set it in tools/env/hart.env (hart.env.example lists it). "
        "The STS container on the Pi reaches JMRI at the Pi's address, not RPi-JMRI.local."
    )


def sts_dump(settings: dict[str, Any]) -> str:
    return json.dumps(settings, indent=4, ensure_ascii=False) + "\n"


def _with_url(settings: dict[str, Any], url: str) -> dict[str, Any]:
    if not isinstance(settings, dict):
        raise StsSettingsError("the settings are not a JSON object")
    connection = settings.get("connection")
    if not isinstance(connection, dict) or "url" not in connection:
        raise StsSettingsError("the settings have no connection.url")
    return {**settings, "connection": {**connection, "url": url}}


def sts_restore(text: str, url: str) -> str:
    return sts_dump(_with_url(json.loads(text), url))


def _port(url: str, which: str) -> int | None:
    try:
        return urlsplit(url).port
    except ValueError as exc:
        raise StsSettingsError(f"the {which} JMRI address {url} has a bad port: {exc}") from exc


def sts_save(pasted: str, url: str) -> str:
    try:
        settings = json.loads(pasted)
    except json.JSONDecodeError as exc:
        raise StsSettingsError(f"the pasted settings are not JSON: {exc}") from exc
    got = _with_url(settings, url)
    pasted_url = str(settings["connection"]["url"])
    old_port, new_port = _port(pasted_url, "pasted"), _port(url, "live")
    if old_port != new_port:
        raise StsSettingsError(f"the pasted JMRI port {old_port} is not the port in {url}; check the page's address")
    return sts_dump(got)


def sts_settings_path() -> Path:
    return (REPO_ROOT or Path(__file__).resolve().parent) / "jmri/layouts/hart/data/sts_jmri_ops_settings.json"


def read_sts_settings() -> str:
    return sts_settings_path().read_text(encoding="utf-8")


def write_sts_settings(text: str) -> None:
    sts_settings_path().write_text(text, encoding="utf-8")
