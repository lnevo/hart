"""HART's copy of the STS jmri_ops plugin settings, with the Pi's JMRI address kept out of it (docs/ops/STS_TO_JMRI.md)."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from hartlib import hosts, root

SETTINGS = root.REPO_ROOT / "jmri/layouts/hart/data/sts_jmri_ops_settings.json"


class SettingsError(ValueError):
    pass


def base_url(json_url: str) -> str:
    url = json_url.strip().rstrip("/")
    return url[: -len("/json")] if url.endswith("/json") else url


def tracked_url() -> str:
    return base_url(hosts.default("HART_JMRI_JSON"))


def live_url(env: Mapping[str, str] | None = None, file_values: Mapping[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    file_values = hosts.read_env_file() if file_values is None else file_values
    for source in (env, file_values):
        for name in hosts.JMRI_JSON_VARS:
            value = (source.get(name) or "").strip()
            if value:
                return base_url(value)
    raise SettingsError(
        "HART_JMRI_JSON is not set on this machine: set it in tools/env/hart.env (hart.env.example lists it). "
        "The STS container on the Pi reaches JMRI at the Pi's address, not RPi-JMRI.local."
    )


def dump(settings: dict[str, Any]) -> str:
    return json.dumps(settings, indent=4, ensure_ascii=False) + "\n"


def with_url(settings: dict[str, Any], url: str) -> dict[str, Any]:
    connection = settings.get("connection")
    if not isinstance(connection, dict) or "url" not in connection:
        raise SettingsError("the settings have no connection.url")
    return {**settings, "connection": {**connection, "url": url}}


def restore(text: str, url: str) -> str:
    return dump(with_url(json.loads(text), url))


def save(pasted: str, url: str) -> str:
    try:
        settings = json.loads(pasted)
    except json.JSONDecodeError as exc:
        raise SettingsError(f"the pasted settings are not JSON: {exc}") from exc
    got = with_url(settings, url)
    old = urlsplit(str(settings["connection"]["url"]))
    if old.port != urlsplit(url).port:
        raise SettingsError(f"the pasted JMRI port {old.port} is not the port in {url}; check the page's address")
    return dump(got)


def read_settings() -> str:
    return SETTINGS.read_text(encoding="utf-8")


def write_settings(text: str) -> None:
    SETTINGS.write_text(text, encoding="utf-8")
