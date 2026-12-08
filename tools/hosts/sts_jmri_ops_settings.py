#!/usr/bin/env python3
"""Restore and save the STS jmri_ops settings copy (docs/ops/STS_TO_JMRI.md, ruling R26); the map desc says how."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root, sts_settings  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("restore", help="print the settings with the Pi's JMRI address from hart.env")
    keep = sub.add_parser("save", help="write the repo copy from the settings copied off the page")
    keep.add_argument("file", nargs="?", help="the copied settings (default: stdin)")
    args = parser.parse_args(argv)
    try:
        if args.command == "restore":
            sys.stdout.write(sts_settings.restore(sts_settings.read_settings(), sts_settings.live_url()))
            return 0
        pasted = Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read()
        sts_settings.write_settings(sts_settings.save(pasted, sts_settings.tracked_url()))
    except sts_settings.SettingsError as exc:
        print(f"sts_jmri_ops_settings.py: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {sts_settings.SETTINGS.relative_to(root.REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
