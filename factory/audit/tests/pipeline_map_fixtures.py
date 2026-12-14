from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SPEC = importlib.util.spec_from_file_location("build_pipeline_map", ROOT / "factory/repo/build_pipeline_map.py")
MAP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MAP)

_load_graph = MAP.load
_loaded: dict = {}


def _load_once(path: Path = MAP.GRAPH):
    # why: the repo's graph takes about 2.5 s to derive; derive it once per process and hand out a copy
    if path != MAP.GRAPH:
        return _load_graph(path)
    if "graph" not in _loaded:
        _loaded["graph"] = _load_graph(path)
    return copy.deepcopy(_loaded["graph"])


setattr(MAP, "load", _load_once)

DOMAINS = [{"id": "a", "label": "A", "color": "#000"}, {"id": "b", "label": "B", "color": "#111"}]


def node(nid: str, kind: str = "generator", domain: str = "a", **extra) -> dict:
    return {"id": nid, "label": nid, "kind": kind, "status": "live", "domain": domain, "desc": "", "path": "", **extra}


def load(nodes: list[dict], edges: list[dict]) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "g.json"
        p.write_text(json.dumps({"domains": DOMAINS, "nodes": nodes, "edges": edges}))
        return MAP.load(p)


NODE = shutil.which("node")


def js_layout(graph: dict, aspect: float = 0) -> dict:
    """Run factory/repo/pipeline_map_layout.js's layout under node on this graph (aspect: the screen's height over width)."""
    script = (
        "const m = require(process.argv[1]); let s = '';"
        "process.stdin.on('data', d => s += d).on('end', () => { const g = JSON.parse(s);"
        f"process.stdout.write(JSON.stringify(m.layout(g.nodes, g.edges, g.domains, {aspect}))); }});"
    )
    out = subprocess.run(
        [NODE, "-e", script, str(MAP.LAYOUT_JS)], input=json.dumps(graph), capture_output=True, text=True, check=True
    )
    return json.loads(out.stdout)


def run_main(args: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = MAP.main(args)
    return rc, out.getvalue(), err.getvalue()


class LayoutCase(unittest.TestCase):
    def graph(self) -> dict:
        nodes = [node("src", "structured"), node("gen"), node("out", "output", "b"), node("far", "output", "b")]
        edges = [
            {"from": "src", "to": "gen"},
            {"from": "gen", "to": "out"},
            {"from": "src", "to": "far"},
            {"from": "out", "to": "gen", "label": "loops back"},
        ]
        return {"domains": DOMAINS, "nodes": nodes, "edges": edges}

    def run_js(self, call: str, arg) -> dict:
        script = f"const m = require(process.argv[1]); const a = JSON.parse(process.argv[2]); process.stdout.write(JSON.stringify({call}));"
        return json.loads(
            subprocess.run(
                [NODE, "-e", script, str(MAP.LAYOUT_JS), json.dumps(arg)], capture_output=True, text=True, check=True
            ).stdout
        )
