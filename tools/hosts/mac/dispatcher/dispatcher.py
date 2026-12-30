from __future__ import annotations

import argparse
import atexit
import json
import pickle
import signal
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import mlx_whisper
import numpy as np
import sounddevice as sd

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root
from hartlib.layout import levels, railroad_facts

hartlib.root.use("tools/hosts/mac/dispatcher")
hartlib.root.use("tools/hosts/mac/mumble")
from decide import Desk, Track, decide
from desk_logic import RATE, dbfs, lead_in, static_bed, voice_level
from route_table import BETWEEN, moves_from, occupancy_topics, read_panel
from understand import understand

ROOT = hartlib.root.REPO_ROOT
LOG_FILE = Path.home() / "Library/Logs/hart-dispatcher.log"
STATE_FILE = Path.home() / ".local/state/hart/dispatcher-desk.pickle"
MODEL = "mlx-community/whisper-large-v3-turbo"


class NoDevice(Exception):
    pass


def find_device(name: str, kind: str) -> int:
    key = "max_input_channels" if kind == "input" else "max_output_channels"
    for i, dev in enumerate(sd.query_devices()):
        if name.lower() in dev["name"].lower() and dev[key] > 0:
            return i
    raise NoDevice(f"no {kind} device matching {name!r}")


def to_16k(audio: np.ndarray) -> np.ndarray:
    taps = np.arange(-24, 25)
    lowpass = np.sinc(taps / 3) * np.hamming(len(taps)) / 3
    return (np.convolve(audio.astype(np.float32) / 32768, lowpass, mode="same")[::3]).astype(np.float32)


class LiveState:
    def __init__(self, broker: str) -> None:
        self.values: dict[str, str] = {}
        cmd = ["mosquitto_sub", "-h", broker, "-v", "-t", "track/turnout/#", "-t", "track/sensor/#"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
        atexit.register(self.proc.terminate)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            topic, _, value = line.strip().partition(" ")
            self.values[topic] = value


class Dispatcher:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        tables = ROOT / "jmri/layouts/hart/output/tables.xml"
        self.panel = read_panel(tables)
        self.occ = occupancy_topics(tables)
        self.places = sorted(
            {
                s.block
                for s in self.panel.segments.values()
                if s.block.startswith("Track ") and not BETWEEN.match(s.block)
            }
        )
        crew = json.loads((ROOT / "ops/hart-ops/data/crew.json").read_text())["jobs"]
        self.crews = [j["code"] for j in crew if not j["code"].startswith(("YM", "DS"))]
        sources = railroad_facts.Sources.under()
        self.cp_of = {
            sw: i.name
            for i in railroad_facts.read_interlockings(sources.interlockings)
            if i.level == levels.LOWER
            for sw in i.switches
        }
        self.desk = Desk()
        if args.state.exists():
            self.desk = pickle.loads(args.state.read_bytes())  # noqa: S301  # why: the desk's own state file, written below
        named = ", ".join(p.removeprefix("Track ") for p in self.places)
        self.prompt = f"Dispatcher. {', '.join('Train ' + c for c in self.crews)}. {named}."
        self.kept = 0
        self.state = LiveState(args.broker)
        self.log = open(args.log, "a", buffering=1)
        self.bed = np.array(static_bed(2000, args.static_dbfs), dtype=np.int32)
        self.lead = np.array(lead_in(400), dtype=np.int32)
        self.out_dev = find_device(args.output, "output")
        self.in_dev = find_device(args.input, "input")
        self.write(f"loading {MODEL}")
        mlx_whisper.transcribe(np.zeros(16000, dtype=np.float32), path_or_hf_repo=MODEL, language="en")
        self.write(f"ready: {len(self.places)} tracks, {len(self.panel.switches)} switches, crews {self.crews}")

    def write(self, text: str) -> None:
        line = f"{time.strftime('%H:%M:%S')} {text}"
        print(line, flush=True)
        self.log.write(line + "\n")

    def turnout_states(self) -> dict[str, str]:
        v = self.state.values
        return {
            s.system: v.get(f"track/turnout/{s.system.removeprefix('M2T')}", "") for s in self.panel.switches.values()
        }

    def occupied(self, block: str) -> bool:
        return self.state.values.get(self.occ.get(block, ""), "") == "ACTIVE"

    def listen(self) -> np.ndarray:
        frames: list[np.ndarray] = []
        pre: list[np.ndarray] = []
        quiet = 0.0
        with sd.InputStream(device=self.in_dev, samplerate=RATE, channels=1, dtype="int16", blocksize=960) as s:
            while True:
                b = s.read(960)[0][:, 0].copy()
                level = dbfs(b.tolist())
                if not frames:
                    pre = (pre + [b])[-15:]
                    if level >= self.args.open_dbfs:
                        frames = pre[:]
                    continue
                frames.append(b)
                quiet = quiet + 0.02 if level < self.args.open_dbfs - 10 else 0.0
                if quiet >= self.args.hang_s:
                    return np.concatenate(frames)

    def say(self, text: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "say.wav"
            subprocess.run(
                ["say", "--file-format=WAVE", f"--data-format=LEI16@{RATE}", "-o", str(path), text], check=True
            )
            with wave.open(str(path)) as w:
                v = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        peak = max(int(np.abs(v).max()), 1)
        gain_db = 20 * np.log10(32767 * 10 ** (self.args.voice_peak_dbfs / 20) / peak)
        voice = np.array(voice_level(v.tolist(), gain_db, self.args.voice_peak_dbfs), dtype=np.int32)
        gap = np.zeros(int(RATE * 0.3), dtype=np.int32)
        body = np.concatenate([gap, voice, np.zeros(int(RATE * 0.5), dtype=np.int32)])
        bed = np.resize(self.bed, len(body))
        x = np.concatenate([self.lead, body + bed]).clip(-32768, 32767).astype(np.int16)
        self.keep("dispatcher", x)
        sd.play(np.stack([x, x], 1), RATE, device=self.out_dev, blocking=True)

    def keep(self, kind: str, audio: np.ndarray) -> None:
        if not self.args.record_dir:
            return
        self.args.record_dir.mkdir(parents=True, exist_ok=True)
        self.kept += 1
        path = self.args.record_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{self.kept:03d}-{kind}.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(audio.astype(np.int16).tobytes())

    def run(self) -> None:
        while True:
            audio = self.listen()
            self.keep("crew", audio)
            t0 = time.monotonic()
            heard = mlx_whisper.transcribe(
                to_16k(audio), path_or_hf_repo=MODEL, language="en", initial_prompt=self.prompt
            )
            text = str(heard["text"]).strip()
            t1 = time.monotonic()
            call = understand(text, self.crews, self.places)
            reply = decide(
                call,
                self.desk,
                Track(
                    lambda p, d: moves_from(self.panel, p, d),
                    self.turnout_states(),
                    self.occupied,
                    self.cp_of,
                ),
            )
            self.write(
                f"heard {len(audio) / RATE:.1f} s: {text!r} -> {call.kind} {call.crew} {call.place} {call.direction}"
            )
            for c in reply.commands:
                self.write(f"would send (not sent): {c}")
            if reply.lined:
                self.write(f"already lined: {', '.join(reply.lined)}")
            self.write(f"reply after {t1 - t0:.1f} s transcribe, {time.monotonic() - t1:.2f} s decide: {reply.text}")
            if call.kind != "repeat" and reply.text:
                self.desk.last = reply.text
            self.args.state.parent.mkdir(parents=True, exist_ok=True)
            self.args.state.write_bytes(pickle.dumps(self.desk))
            if self.args.dry_run or not reply.text:
                continue
            self.say(reply.text)
            time.sleep(0.3)


def main() -> None:
    p = argparse.ArgumentParser(
        description="the AI dispatcher on the desk radio; it reads the layout and sends nothing"
    )
    p.add_argument("--input", default="AB13X")
    p.add_argument("--output", default="AB13X")
    p.add_argument("--broker", default="RPi-JMRI.local")
    p.add_argument("--open-dbfs", type=float, default=-45.0)
    p.add_argument("--hang-s", type=float, default=1.2)
    p.add_argument("--static-dbfs", type=float, default=-50.0)
    p.add_argument("--voice-peak-dbfs", type=float, default=-13.0)
    p.add_argument("--log", type=Path, default=LOG_FILE)
    p.add_argument("--record-dir", type=Path, help="keep each call heard and each reply sent as a wav file here")
    p.add_argument(
        "--state", type=Path, default=STATE_FILE, help="the desk's crews and authorities, kept across restarts"
    )
    p.add_argument("--dry-run", action="store_true", help="print the replies, transmit nothing")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        Dispatcher(p.parse_args()).run()
    except NoDevice as err:
        sys.exit(str(err))


if __name__ == "__main__":
    main()
