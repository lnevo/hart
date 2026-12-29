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
from contextlib import contextmanager, suppress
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
SETTLE_SECONDS = 15
FLAG_TIMEOUT = 3
UNSURE = "{} may still show the test aspect: tell the owner now"
MODE_TOPIC = "track/bridge/sml_mode"
BRIDGE_TOPIC = "track/bridge/status"
JMRI_TOPIC = "track/state"
FLAG_SCRIPT = hartlib.root.REPO_ROOT / "tools/hosts/operating.sh"
LOG = Path.home() / "Library/Logs/hart-signal-debug.log"
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
closing = False


class Refused(Exception):
    pass


class NotGivenBack(Exception):
    pass


class Ended(Exception):
    pass


def ask_flag(*words: str) -> subprocess.CompletedProcess[str]:
    cmd = [str(FLAG_SCRIPT), *words]
    try:
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", check=False, timeout=FLAG_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refused(f"the operating flag could not be read ({exc})") from exc


def granted_task() -> str:
    shown, held = ask_flag("status"), ask_flag("holder", "a signal test")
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


def due(head: Head) -> str | None:
    # why: both topics were retained when the test began, so an empty read is a broker that did not answer in time
    mode = head.retained(MODE_TOPIC)
    if mode == "disabled":
        return FIELD
    aspect = head.retained(head.topic) if mode == "enabled" else ""
    if not mode or (mode == "enabled" and not aspect):
        raise MosquittoError(f"no answer from the broker for {head.topic if mode else MODE_TOPIC}")
    return aspect or None


def settled(head: Head) -> str:
    # why: the bridge drops head messages while sml_mode is query or disabling, and JMRI does not send them again
    for _ in range(SETTLE_SECONDS):
        if (aspect := due(head)) is not None:
            return aspect
        time.sleep(1)
    raise NotGivenBack(f"{UNSURE.format(head.name)} (sml_mode did not settle in {SETTLE_SECONDS} s)")


def give_back(head: Head) -> str:
    trouble: Exception | None = None
    good = bad = 0
    # why: the bridge can still be releasing for an instant after sml_mode reads enabled, and drops the first send
    while bad < TRIES:
        if good or bad:
            time.sleep(1)
        try:
            aspect = send_due(head)
        except MosquittoError as exc:
            if trouble is None:
                with suppress(OSError):
                    print(f"{UNSURE.format(head.name)}; trying again ({exc})", file=sys.stderr, flush=True)
            trouble, aspect = exc, None
        if aspect is None:
            good, bad = 0, bad + 1
        elif good:
            return aspect
        else:
            good = 1
    raise NotGivenBack(f"{UNSURE.format(head.name)} ({trouble or 'it kept changing'})")


def send_due(head: Head) -> str | None:
    aspect = settled(head)
    try:
        head.note(aspect, "give back")
    except OSError as exc:
        with suppress(OSError):
            print(f"not logged ({exc}): {head.topic} {aspect}", file=sys.stderr, flush=True)
    head.send(aspect)
    if (bridge := head.retained(BRIDGE_TOPIC)) != "online":
        raise MosquittoError(f"the LCOS bridge is {bridge or 'not reporting'}")
    # why: JMRI may have changed the aspect, or sml_mode, between the read and the send
    return aspect if due(head) == aspect else None


def lost_grant(head: Head) -> str:
    try:
        task = granted_task()
    except Refused as exc:
        return " ".join(str(exc).split())
    return "" if task == head.task else f"task {task} holds the layout now"


def hold(head: Head, aspect: str, seconds: int) -> None:
    start = time.monotonic()
    for second in range(1, seconds + 1):
        time.sleep(max(0.0, start + second - time.monotonic()))
        if why := lost_grant(head):
            with suppress(OSError):
                head.note(aspect, f"ended early: {why}")
            with suppress(OSError):
                print(f"{head.name}: test ended early, giving the head back: {why}", file=sys.stderr, flush=True)
            raise Ended(why)


def show(head: Head, aspect: str, seconds: int) -> str:
    global closing
    if why := lost_grant(head):
        raise Refused(why)
    head.note(aspect, f"test {seconds}s")
    # why: two finallys: a stop signal that lands before the inner one sets closing still meets the outer one
    try:
        try:
            head.send(aspect)
            hold(head, aspect, seconds)
            print(f"{head.name}: sent {aspect}; LCOS reports {head.retained(head.report_topic) or 'nothing'}")
        finally:
            closing = True
    finally:
        for stop in STOPS:
            signal.signal(stop, signal.SIG_IGN)
        back = give_back(head)
        if back == FIELD:
            print(f"{head.name} went to LCOS, not JMRI: JMRI stopped driving it. Tell the owner.", file=sys.stderr)
        else:
            print(f"{head.name} was given back to JMRI, sent {back}; no test message is retained")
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
    global closing
    if closing:
        return
    closing = True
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
    global closing
    closing = False
    before = [(stop, signal.signal(stop, stopped)) for stop in STOPS]
    try:
        with only_one(LOG):
            head = Head(args.head, granted_task(), mqtt_broker(), LOG, run)
            check_ready(head)
            back = show(head, args.aspect, args.seconds)
    except Refused as exc:
        print(f"REFUSED, nothing sent: {exc}", file=sys.stderr)
        return 2
    except Ended:
        return 1
    except (MosquittoError, NotGivenBack, OSError) as exc:
        print(f"signal test failed: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("stopped early", file=sys.stderr)
        return 1
    finally:
        for stop, handler in before:
            signal.signal(stop, handler)
    return 1 if back == FIELD else 0


if __name__ == "__main__":
    sys.exit(main())
