from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import wiring  # noqa: E402

hartlib.root.use("docs/wiring/scripts")
from build_lcos_signal_manager_plan import port_index  # noqa: E402

if TYPE_CHECKING:
    from lcos_head_rules import Inputs


def head_ports(key: tuple[str, str], name: str, inp: Inputs) -> tuple[str | None, dict[str, Any] | None]:
    wired, plan, dev = inp.wired.get(key), inp.plan.get(key), inp.device_heads.get(name)
    if wired:
        lamps = wired["lamps"]
        return wired["parent_node_id"], {
            "from": "wired",
            "signal": int(wired["signal_index"]),
            "uid": int(wired["uid"]),
            "packed": int(wired["packed"]),
            **{port: {"pin": lamps[c], "port": port_index(lamps[c])} for port, c in zip("ABC", "RYG")},
        }
    if plan:
        node = f"C{plan.node}"
        return node, {
            "from": "plan",
            "signal": plan.signal_index,
            "uid": plan.signal_index + wiring.LCOS["head"].uid,
            "packed": plan.packed,
            **{
                port: {"pin": f"{node}-{ou}", "port": port_index(f"{node}-{ou}")} for port, ou in zip("ABC", plan.ports)
            },
        }
    if dev:  # one to three pins, R then Y then G: only the lamps the head lights (hartlib.layout.head_lamps)
        node = f"C{dev.node}"
        uid = dev.signal + wiring.LCOS["head"].uid
        return node, {
            "from": "device map",
            "signal": dev.signal,
            "uid": uid,
            "packed": dev.node * 100 + uid,
            **{port: {"pin": f"{node}-{ou}", "port": port_index(f"{node}-{ou}")} for port, ou in zip("ABC", dev.pins)},
        }
    if key in inp.unplaced:
        return f"C{inp.unplaced[key]}", None
    return None, None
