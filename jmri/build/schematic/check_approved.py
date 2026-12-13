"""check_approved.py [--check] [key ...]  |  --approve (key ... | --all)  |  --restamp key ...

Check the owner-approved built outputs against their fingerprints (jmri/build/schematic/approval.py): the three-level
"HART Railroad" Layout Editor panel in tables.xml and the CATS desks. Exit 1 naming each output that drifted.
--approve records outputs as approved, only the ones named (or all of them with --all); run it only after the owner
has approved them. le-panel also passes when only positions moved (approval.py); --restamp records that, never a
change of structure. Keys: le-panel (tables.xml's "HART Railroad"), cats-ctc, cats-abs; no key: every output.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core import paths  # noqa: E402

hartlib.root.use("jmri/build/schematic")

import approval  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    keys = {o.key: o for o in approval.OUTPUTS}
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--approve", action="store_true", help="record the named outputs as approved")
    ap.add_argument(
        "--restamp", action="store_true", help="record le-panel's fingerprint when its structure is the approved one"
    )
    ap.add_argument("--all", action="store_true", help="with --approve: every output")
    ap.add_argument("--check", action="store_true", help="the default; accepted so build_panels.sh can pass it")
    ap.add_argument("keys", nargs="*", metavar="key", help=", ".join(keys))
    args = ap.parse_args(argv)
    unknown = [k for k in args.keys if k not in keys]
    if unknown:
        ap.error(f"unknown output {unknown[0]!r}; choose from {', '.join(keys)}")
    if args.all and not args.approve:
        ap.error("--all goes with --approve")
    if sum((args.approve, args.check, args.restamp)) > 1:
        ap.error("--approve, --restamp and --check are different jobs")
    if args.approve and args.all == bool(args.keys):
        ap.error("--approve takes the outputs to approve (" + ", ".join(keys) + ") or --all, not both and not neither")
    if args.restamp and not args.keys:
        ap.error(
            "--restamp takes the outputs to restamp (" + ", ".join(k for k, o in keys.items() if o.structure) + ")"
        )
    chosen = [keys[k] for k in args.keys] or list(approval.OUTPUTS)
    bad = 0
    for out in chosen:
        try:
            if args.approve:
                print(f"approving {out.key}: {out.what} from {paths.rel(out.source)}")
                approval.approve(out)
                print(f"  wrote {paths.rel(out.approved)}" + (f", {paths.rel(out.structure)}" if out.structure else ""))
            elif args.restamp:
                approval.restamp(out)
                print(f"{out.key}: structure as approved; wrote {paths.rel(out.approved)}")
            else:
                note = approval.check(out)
                print(note or f"{out.key}: matches the approved fingerprint")
        except approval.ApprovalError as exc:
            print(f"ERROR {exc}", file=sys.stderr)
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
