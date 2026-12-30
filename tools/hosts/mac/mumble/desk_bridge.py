"""Desk radio bridge between the Mumble channel and the radio cable (wiki/projects/remote-dispatch.md)."""

from __future__ import annotations

import argparse
import collections
import ctypes
import os
import sys
import threading
import time
from pathlib import Path

# why: pymumble ships old generated protobuf code; protobuf 5 loads it only with the pure-Python backend.
os.environ["PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION"] = "python"

import numpy as np
import opuslib.api.decoder as opus_decoder
import opuslib.api.encoder as opus_encoder
import pymumble_py3 as pymumble
import sounddevice as sd
from pymumble_py3.callbacks import PYMUMBLE_CLBK_SOUNDRECEIVED
from pymumble_py3.constants import PYMUMBLE_CONN_STATE_CONNECTED

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root
from hartlib.control import hosts

hartlib.root.use("tools/hosts/mac/mumble")
from desk_logic import (
    FRAME_SAMPLES,
    RATE,
    Transmitter,
    VoiceGate,
    dbfs,
    lead_in,
    should_send,
    static_bed,
    voice_level,
)

ENV_FILE = Path.home() / ".config/hart/mumble.env"
MUTE_FILE = Path.home() / ".config/hart/mumble-mute"
LOG_FILE = Path.home() / "Library/Logs/hart-mumble-desk.log"


def declare_opus_ctl_fixed_args() -> None:
    opus_encoder.libopus_ctl.argtypes = (opus_encoder.EncoderPointer, ctypes.c_int)
    opus_decoder.libopus_ctl.argtypes = (opus_decoder.DecoderPointer, ctypes.c_int)


class BridgeError(Exception):  # why: helpers raise it and main() turns its text into the exit
    pass


def server_password(env_file: Path) -> str:
    for line in env_file.read_text().splitlines():
        if line.startswith("MUMBLE_CONFIG_SERVERPASSWORD="):
            return line.split("=", 1)[1]
    raise BridgeError(f"no server password in {env_file}; it must match the Pi's Mumble server")


def find_device(name: str, kind: str) -> int:
    key = "max_input_channels" if kind == "input" else "max_output_channels"
    for i, dev in enumerate(sd.query_devices()):
        if name.lower() in dev["name"].lower() and dev[key] > 0:
            return i
    raise BridgeError(f"no {kind} device matching {name!r}; see --list-devices")


class Bridge:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.lock = threading.Lock()
        self.play: collections.deque[np.ndarray] = collections.deque()
        self.gate = VoiceGate(open_dbfs=args.open_dbfs, close_dbfs=args.open_dbfs - 8, hang_ms=args.hang_ms)
        self.tx = Transmitter(max_tx_s=args.max_tx_s)
        self.lead = np.array(lead_in(args.lead_in_ms), dtype=np.int16) if args.lead_in_ms else None
        self.bed = np.array(static_bed(2000, args.static_dbfs), dtype=np.int32) if args.static_dbfs > -120 else None
        self.bed_at = 0
        self.log = open(args.log, "a", buffering=1)
        self.mumble = pymumble.Mumble(
            args.server, args.name, port=args.port, password=server_password(args.env_file), reconnect=True
        )
        self.mumble.set_application_string("railroad desk radio")
        self.mumble.callbacks.set_callback(PYMUMBLE_CLBK_SOUNDRECEIVED, self.on_sound)
        self.mumble.set_receive_sound(True)

    def write(self, text: str) -> None:
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}"
        print(line, flush=True)
        self.log.write(line + "\n")

    def on_sound(self, user: dict, chunk) -> None:
        with self.lock:
            was_active = self.tx.active
            if not self.tx.offer(user["name"], time.monotonic()):
                return
            if not was_active and self.lead is not None:
                self.play.append(self.lead)
            pcm = np.frombuffer(chunk.pcm, dtype=np.int16).tolist()
            self.play.append(
                np.array(voice_level(pcm, self.args.voice_gain_db, self.args.voice_ceiling_dbfs), dtype=np.int16)
            )

    def take(self, frames: int) -> np.ndarray:
        out = np.zeros(frames, dtype=np.int16)
        filled = 0
        while filled < frames and self.play:
            head = self.play[0]
            n = min(frames - filled, len(head))
            out[filled : filled + n] = head[:n]
            filled += n
            if n == len(head):
                self.play.popleft()
            else:
                self.play[0] = head[n:]
        return out

    def bed_slice(self, bed: np.ndarray, frames: int) -> np.ndarray:
        idx = (self.bed_at + np.arange(frames)) % len(bed)
        self.bed_at = int(idx[-1] + 1) % len(bed)
        return bed[idx]

    def on_audio(self, indata: np.ndarray, outdata: np.ndarray, frames: int, _t, status) -> None:
        if status:
            self.write(f"audio status {status}")
        with self.lock:
            if self.tx.flush:
                self.play.clear()
                self.tx.flush = False
            if not self.play:
                self.tx.idle(time.monotonic())
            out = self.take(frames)
            if self.bed is not None and self.tx.active:
                out = np.clip(out.astype(np.int32) + self.bed_slice(self.bed, frames), -32768, 32767).astype(np.int16)
            outdata[:, 0] = out
            playing = bool(self.play) or bool(outdata[:, 0].any())
            send = should_send(self.gate, self.tx, dbfs(indata[:, 0].tolist()), playing)
        if send:
            self.mumble.sound_output.add_sound(indata[:, 0].tobytes())

    def run(self) -> None:
        self.mumble.daemon = True
        self.mumble.start()
        deadline = time.monotonic() + self.args.connect_timeout_s
        while self.mumble.connected != PYMUMBLE_CONN_STATE_CONNECTED:
            if time.monotonic() > deadline:
                raise BridgeError(
                    f"no answer from Mumble at {self.args.server}:{self.args.port} in "
                    f"{self.args.connect_timeout_s:.0f} s: is it up (mumble.sh status), is the password right?"
                )
            time.sleep(0.2)
        self.write(f"joined {self.args.server}:{self.args.port} as {self.args.name!r}")
        devices = (find_device(self.args.input, "input"), find_device(self.args.output, "output"))
        with sd.Stream(
            samplerate=RATE, blocksize=FRAME_SAMPLES, dtype="int16", channels=1, device=devices, callback=self.on_audio
        ):
            self.write(
                f"audio in {sd.query_devices(devices[0])['name']!r}, out {sd.query_devices(devices[1])['name']!r}"
            )
            while True:
                muted = self.args.mute_file.exists()
                with self.lock:
                    if muted != self.tx.muted:
                        self.tx.set_muted(muted, time.monotonic())
                        self.write("muted: nothing transmits" if muted else "unmuted")
                    events, self.tx.events = self.tx.events, []
                for e in events:
                    self.write(f"{e.kind} {e.talker} {e.detail}".rstrip())
                time.sleep(0.25)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--server", default=hosts.default("HART_PI_WEB_HOST"), help="the Mumble server, on the Pi")
    p.add_argument("--port", type=int, default=64738)
    p.add_argument("--name", default="Desk radio")
    p.add_argument("--input", default="BlackHole", help="device the radio's speaker feeds (name or part of it)")
    p.add_argument("--output", default="BlackHole", help="device that feeds the radio's mic and keys it")
    p.add_argument("--open-dbfs", type=float, default=-40.0)
    p.add_argument("--hang-ms", type=int, default=500)
    p.add_argument("--max-tx-s", type=float, default=60.0)
    p.add_argument("--lead-in-ms", type=int, default=400, help="keying tone before a transmission")
    p.add_argument(
        "--static-dbfs",
        type=float,
        default=-50.0,
        help="static under a transmission that holds the cable keyed; -120 for none",
    )
    p.add_argument("--voice-gain-db", type=float, default=-10.0, help="gain on a dispatcher's audio before the cable")
    p.add_argument("--voice-ceiling-dbfs", type=float, default=-13.0, help="peak a dispatcher's audio is held under")
    p.add_argument("--connect-timeout-s", type=float, default=20.0)
    p.add_argument("--env-file", type=Path, default=ENV_FILE)
    p.add_argument("--mute-file", type=Path, default=MUTE_FILE)
    p.add_argument("--log", type=Path, default=LOG_FILE)
    p.add_argument("--list-devices", action="store_true")
    args = p.parse_args()
    if args.list_devices:
        print(sd.query_devices())
        return
    declare_opus_ctl_fixed_args()
    try:
        Bridge(args).run()
    except BridgeError as err:
        raise SystemExit(str(err)) from err


if __name__ == "__main__":
    main()
