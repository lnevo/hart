#!/usr/bin/env hart-python
"""Show one test aspect on one LCOS signal head, then give the head back to JMRI (R74's one exception).

    tools/mqtt/signal_debug.py IH432 Red [--seconds 10]

Runs only for the agent task that holds the layout, from its worktree, when the owner's grant gives the reason
"signal debugging, no trains, owner watching", and only while JMRI drives the head (sml_mode enabled). It sends to
track/signalhead/<head> and nowhere else, never retained, so JMRI's own retained aspect stays on the broker and is
what the head is given back. Each message is in ~/Library/Logs/hart-signal-debug.log before it is sent.

Exit 0: the head was sent JMRI's aspect again. 1: read the message, the head may need the owner. 2: refused, nothing sent.
"""

from __future__ import annotations

import argparse
import fcntl
import re
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.control.hosts import mqtt_broker  # noqa: E402
from hartlib.layout.coordinator import lcos_rule  # noqa: E402

hartlib.root.use("tools/mqtt")
import mosquitto_cli  # noqa: E402
from mosquitto_cli import MosquittoError, Runner  # noqa: E402

GRANT = "signal debugging, no trains, owner watching"
ASPECTS = ("Red", "Yellow", "Green", "Dark")
FIELD = "Unheld"
MAX_SECONDS = 60
TRIES = 4
MODE_TOPIC = "track/bridge/sml_mode"
BRIDGE_TOPIC = "track/bridge/status"
JMRI_TOPIC = "track/state"
FLAG_SCRIPT = hartlib.root.REPO_ROOT / "tools/hosts/operating.sh"
LOG = Path.home() / "Library/Logs/hart-signal-debug.log"
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


class Refused(Exception):
    pass


class NotGivenBack(Exception):
    pass


def granted_task() -> str:
    shown = subprocess.run([str(FLAG_SCRIPT), "status"], capture_output=True, text=True, check=False)
    held = subprocess.run([str(FLAG_SCRIPT), "holder", "a signal test"], capture_output=True, text=True, check=False)
    if held.returncode != 0:
        raise Refused(held.stderr.strip() or "the operating flag could not be read")
    fields, _, reason = shown.stdout.strip().partition(" reason=")
    task = re.search(r" task=(\S+)", fields)
    if shown.returncode != 0 or task is None or not reason.startswith(GRANT):
        raise Refused(f'the owner\'s grant does not say "{GRANT}"; it says "{reason}"')
    return task[1]


@dataclass(frozen=True)
class Head:
    name: str
    task: str
    host: str
    log: Path
    run: Runner

    @property
    def topic(self) -> str:
        return f"track/signalhead/{self.name[2:]}"

    @property
    def report_topic(self) -> str:
        return f"track/signalmast/{self.name[2:]}"

    def retained(self, topic: str) -> str:
        found = mosquitto_cli.subscribe(self.host, topic, count=1, run=self.run)
        return found[0].payload if found else ""

    def note(self, payload: str, why: str) -> None:
        when = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        with self.log.open("a", encoding="utf-8") as out:
            out.write(f"{when} task={self.task} topic={self.topic} payload={payload} {why}\n")

    def send(self, payload: str) -> None:
        mosquitto_cli.send(self.host, self.topic, payload, run=self.run)


def check_ready(head: Head) -> None:
    if (mode := head.retained(MODE_TOPIC)) != "enabled":
        raise Refused(f"sml_mode is {mode or 'not set'}, not enabled: JMRI drives no head, so none can go back to it")
    if head.retained(JMRI_TOPIC).upper() == "OFFLINE":
        raise Refused("JMRI is offline, so the head could not go back to it")
    if (bridge := head.retained(BRIDGE_TOPIC)) != "online":
        raise Refused(f"the LCOS bridge is {bridge or 'not reporting'}, so no message reaches the head")
    if not head.retained(head.report_topic):
        raise Refused(f"LCOS has never reported {head.name}, so the bridge ignores it")
    if (now := head.retained(head.topic)) in ("", FIELD):
        raise Refused(f"JMRI does not drive {head.name} (its last word is {now or 'nothing'}); LCOS does")


def due(head: Head) -> str:
    # why: with SML off or changing hands JMRI's retained aspect is stale, so LCOS gets the head
    return (head.retained(head.topic) or FIELD) if head.retained(MODE_TOPIC) == "enabled" else FIELD


def give_back(head: Head) -> str:
    trouble: Exception | None = None
    for attempt in range(TRIES):
        if attempt:
            time.sleep(1)
        try:
            aspect = due(head)
            try:
                head.note(aspect, "give back")
            except OSError as exc:
                print(f"not logged ({exc}): {head.topic} {aspect}", file=sys.stderr)
            head.send(aspect)
            # why: JMRI may have changed the aspect between the read and the send; its newer word wins
            if due(head) == aspect:
                return aspect
        except MosquittoError as exc:
            trouble = exc
    raise NotGivenBack(
        f"{head.name} may still show the test aspect: tell the owner now ({trouble or 'its owner kept changing'})"
    )


def show(head: Head, aspect: str, seconds: int) -> str:
    head.note(aspect, f"test {seconds}s")
    try:
        head.send(aspect)
        time.sleep(seconds)
        print(f"{head.name}: sent {aspect}; LCOS reports {head.retained(head.report_topic)}")
    finally:
        for stop in STOPS:
            signal.signal(stop, signal.SIG_IGN)
        back = give_back(head)
    return back


@contextmanager
def only_one(log: Path) -> Iterator[None]:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.with_suffix(".lock").open("w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Refused("another signal test is running: one head at a time") from exc
        yield


def stopped(signum: int, _frame: object) -> None:
    raise KeyboardInterrupt(f"signal {signum}")


def head_name(text: str) -> str:
    if not re.fullmatch(r"IH[1-9][0-9]*", text) or not lcos_rule().is_head(text):
        raise argparse.ArgumentTypeError(f"{text} is not an LCOS signal head such as IH432")
    return text


def main(argv: list[str] | None = None, run: Runner = mosquitto_cli.run_command) -> int:
    parser = argparse.ArgumentParser(description="One test aspect on one signal head, then back to JMRI (R74).")
    parser.add_argument("head", type=head_name)
    parser.add_argument("aspect", choices=ASPECTS)
    parser.add_argument("--seconds", type=int, default=10, choices=range(1, MAX_SECONDS + 1), metavar="1-60")
    args = parser.parse_args(argv)
    before = [(stop, signal.signal(stop, stopped)) for stop in STOPS]
    try:
        with only_one(LOG):
            head = Head(args.head, granted_task(), mqtt_broker(), LOG, run)
            check_ready(head)
            back = show(head, args.aspect, args.seconds)
    except Refused as exc:
        print(f"REFUSED, nothing sent: {exc}", file=sys.stderr)
        return 2
    except (MosquittoError, NotGivenBack, OSError) as exc:
        print(f"signal test failed: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(f"stopped early; {args.head} was given back if a test aspect was sent", file=sys.stderr)
        return 1
    finally:
        for stop, handler in before:
            signal.signal(stop, handler)
    if back == FIELD:
        print(f"{args.head} went to LCOS, not JMRI: JMRI stopped driving it. Tell the owner.", file=sys.stderr)
        return 1
    print(f"{args.head} is back under JMRI, sent {back}; no test message is retained")
    return 0


if __name__ == "__main__":
    sys.exit(main())
