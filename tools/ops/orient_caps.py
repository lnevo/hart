"""make orient's caps line (an owner ruling, docs/pipeline-map/checks-and-remote.md): the capped totals within 5% of
their cap, from the near_caps() of tools/audit/check_agent_docs.py and tools/audit/check_process_budget.py, so a lane
trims before it adds."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

CHECKS = ("tools/audit/check_agent_docs.py", "tools/audit/check_process_budget.py")


def caps_line(root: Path) -> list[str]:
    """One line naming the caps within 5%, and one naming a check that could not be read; [] when none is near."""
    near, unread = [], []
    for rel in CHECKS:
        name = f"hart_orient_{Path(rel).stem}"
        try:
            spec = importlib.util.spec_from_file_location(name, root / rel)
            if spec is None or spec.loader is None:
                raise ImportError(f"no module at {root / rel}")
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module      # a NamedTuple or dataclass looks its module up by name
            spec.loader.exec_module(module)
            near += module.near_caps()
        except Exception as err:  # noqa: BLE001 - a part orient cannot read is one line, never a stop
            unread.append(f"{rel} ({type(err).__name__}: {err})")
    out = [f"Caps within 5% (trim before adding): {', '.join(near)}"] if near else []
    return out + ([f"Caps not read: {'; '.join(unread)}"] if unread else [])
