from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"docs/wiring/scripts/{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # its dataclasses look their module up while the module loads
    spec.loader.exec_module(module)
    return module


SNAP = _load("sml_snapshot")
RULES = _load("lcos_head_rules")
BUMPER = sys.modules["lcos_bumper_side"]  # the module lcos_head_rules imported, not a second copy


def block(name: str, sensor: str) -> dict:
    return {"auto": True, "name": name, "sensor": f"IS:TWIN:{sensor}", "state": 4, "system": "IB:AUTO:1"}


def turnout(name: str, state: int) -> dict:
    return {"auto": True, "name": name, "state": state, "system": "IT:TWIN:M2T1"}


def pair(source: str, dest: str, blocks: list, turnouts: list) -> dict:
    return {
        "source": source,
        "dest": dest,
        "enabled": True,
        "blocks": blocks,
        "turnouts": turnouts,
        "masts": [],
        "sensors": [],
    }


OS1, T13_1, T13_3, OS3 = (
    block("OS Switch 1", "S1"),
    block("Track 1-3 at 1", "S1"),
    block("Track 1-3 at 3", "S3"),
    block("OS Switch 3", "S3"),
)
BRICK, OS5 = block("Track Brick-Plane", "S5P"), block("OS Switch 5", "S5")
OS7, OS7B, BARN = block("OS Switch 7", "S7"), block("OS Switch 7b", "S7B"), block("Track Barn", "SBARN")
DUMP = [
    pair(
        "Mast 2L",
        "Bumper W-1",
        [OS1, T13_1, T13_3, OS3, block("Track W-1", "SW1")],
        [turnout("Switch 3", 2), turnout("Switch 1", 2)],
    ),
    pair(
        "Mast 2L",
        "Bumper W-2",
        [OS1, T13_1, T13_3, OS3, block("Track W-2", "SW2")],
        [turnout("Switch 3", 4), turnout("Switch 1", 2)],
    ),
    pair(
        "Mast 2L",
        "Mast 8RA",
        [OS1, BRICK, OS5, block("Track Scale", "SSCALE")],
        [turnout("Switch 5", 4), turnout("Switch 1", 4)],
    ),
    pair(
        "Mast 2L",
        "Mast 8RB",
        [OS1, BRICK, OS5, block("Track East Ext", "SEAST")],
        [turnout("Switch 5", 2), turnout("Switch 1", 4)],
    ),
    pair("Mast 2L", "Mast 6R", [OS1, BRICK], [turnout("Switch 1", 4)]),  # a mast masts.csv no longer has
    pair("Mast 8RA", "Mast 32R", [OS7, BARN, block("Track S-1", "SS1")], [turnout("Switch 7", 2)]),
    pair("Mast 8RA", "Mast 24RB", [OS7, BARN, block("Track S-R", "SSR")], [turnout("Switch 7", 2)]),
    pair("Mast 8RB", "Mast 32R", [OS7B, OS7, BARN, block("Track S-1", "SS1")], [turnout("Switch 7", 4)]),
    pair("Mast 8RB", "Mast 34R", [OS7B, block("Track Main East", "SME")], [turnout("Switch 7", 2)]),
]
CLEAR = {
    ("Mast 2L", "Bumper W-1"): "Approach",
    ("Mast 2L", "Bumper W-2"): "Diverging Approach",
    ("Mast 2L", "Mast 8RA"): "Diverging Clear",
    ("Mast 2L", "Mast 8RB"): "Diverging Approach",
    ("Mast 8RA", "Mast 32R"): "Clear",
}
SCENARIOS = {
    "results": [{"pair": f"{s} -> {d}", "kind": "clear", "status": "pass", "aspect": a} for (s, d), a in CLEAR.items()]
    + [{"pair": "Mast 8RA -> Mast 24RB", "kind": "occupied", "status": "pass", "aspect": "Stop"}]
}
NAMES = {
    "S1": "BS Switch 1",
    "S3": "BS Switch 3",
    "S5": "BS Switch 5",
    "S5P": "BS Brick-Plane",
    "SW1": "BS W-1",
    "SW2": "BS W-2",
    "SSCALE": "BS Scale",
    "SEAST": "BS East Ext",
    "S7": "BS Switch 7",
    "S7B": "BS Switch 7b",
    "SBARN": "BS Barn",
    "SS1": "BS S-1",
    "SSR": "BS S-R",
    "SME": "BS Main East",
}


def mast(name: str, mtype: str = "", heads: str = "", switch: str = "") -> dict:
    system = f"IF$shsm:basic:{mtype}(IH1)" if heads else "IF$vsm:basic:one-low($1001)"
    return {
        "mast": name,
        "level": 1,
        "switch": switch,
        "facing": "",
        "protects": "",
        "system_name": system,
        "head_system_names": heads,
    }


TWO = "IH:A=Head {0} Top;IH:B=Head {0} Bottom"
MASTS = [
    mast("Mast 2L", "two-searchlight", TWO.format("2L"), "1"),
    mast("Mast 8RA", "one-searchlight", "IH:C=Head 8RA", "7"),
    mast("Mast 8RB", "two-searchlight", TWO.format("8RB"), "7"),
    mast("Mast 32R", "one-searchlight", "IH:D=Head 32R"),
    mast("Mast 34R", "one-searchlight", "IH:E=Head 34R"),
    mast("Mast 24RB", "one-searchlight", "IH:F=Head 24RB"),
    mast("Bumper W-1"),
    mast("Bumper W-2"),
]


def snapshot() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp) / "2026-11-29-142937"
        (run / SNAP.DUMP.parent).mkdir(parents=True)
        (run / SNAP.DUMP).write_text(json.dumps(DUMP), encoding="utf-8")
        (run / SNAP.SCENARIOS).write_text(json.dumps(SCENARIOS), encoding="utf-8")
        return json.loads(SNAP.text(SNAP.snapshot(run, [m["mast"] for m in MASTS], NAMES)))


def build() -> dict:
    plan = {
        ("Mast 2L", "T"): RULES.PlanHead(4, 434, ("OU3-1", "OU3-2", "OU3-3")),
        ("Mast 2L", "B"): RULES.PlanHead(4, 435, ("OU3-4", "OU3-5", "OU3-6")),
    }
    return RULES.build(RULES.Inputs(snapshot(), MASTS, plan, {}, {}, {"BS Switch 1": (4, 2)}))


def head(doc: dict, ident: str) -> dict:
    return next(h for h in doc["heads"] if h["id"] == ident)
