#!/usr/bin/env python3
"""Restore and save the STS jmri_ops settings copy (docs/ops/STS_TO_JMRI.md, ruling R26); the map desc says how."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import hosts, root  # noqa: E402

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


def dump(settings: dict) -> str:
    return json.dumps(settings, indent=4, ensure_ascii=False) + "\n"


def with_url(settings: dict, url: str) -> dict:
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("restore", help="print the settings with the Pi's JMRI address from hart.env")
    keep = sub.add_parser("save", help="write the repo copy from the settings copied off the page")
    keep.add_argument("file", nargs="?", help="the copied settings (default: stdin)")
    args = parser.parse_args(argv)
    try:
        if args.command == "restore":
            sys.stdout.write(restore(SETTINGS.read_text(encoding="utf-8"), live_url()))
            return 0
        pasted = Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read()
        SETTINGS.write_text(save(pasted, tracked_url()), encoding="utf-8")
    except SettingsError as exc:
        print(f"sts_jmri_ops_settings.py: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {SETTINGS.relative_to(root.REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
