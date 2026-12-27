# why: the old make variables that make ready and make wt-rm no longer take

from __future__ import annotations

import sys

GONE = {
    "ready": {
        "REMOTE": "run make remote on its own before make ready",
        "BG": "make ready runs in the foreground",
        "NEW_PR": "make wt TOPIC=<topic> for the next change, one PR per worktree",
        "ETA": "the job record holds the due time (make jobs)",
        "BRANCH": "the branch is agent/claude/<worktree folder>",
        "TOPIC": "the topic is the worktree folder",
        "ONEOFF": "write the Lane line in BODY_FILE",
        "BODY": "write the text to a file and pass BODY_FILE=",
    },
    "wt-rm": {
        "FORCE_LOCK": "make wt-rm refuses a live lock; end that session first",
        "SAVE_PATCH": "unpushed commits are saved under refs/rescue/ first",
    },
}


def parsers(sub) -> None:
    gone = sub.add_parser("refuse", usage="make ready|wt-rm")
    gone.add_argument("target", choices=sorted(GONE))
    gone.add_argument("given", nargs="*")


def command(args) -> int:
    lines = [f"make {args.target}: {n}= is gone; {GONE[args.target][n]}" for n in args.given if n in GONE[args.target]]
    if lines:
        print("\n".join(lines), file=sys.stderr)
    return 2 if lines else 0
