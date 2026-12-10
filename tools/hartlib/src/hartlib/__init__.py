"""Shared helpers for the repo's CPython tools: tables.xml, paths, hosts and the device master.

CPython 3.9+ only, standard library only. Jython scripts that run inside JMRI must not
import it. See tools/hartlib/README.md for the API and the rules for moving a script.
"""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import sys
from collections.abc import Sequence
from types import CodeType, ModuleType

__all__ = ["cats", "control", "core", "layout", "names", "ops", "parked", "paths", "railroad", "tables"]

MOVED = {
    "hartlib.errors": "hartlib.core.errors",
    "hartlib.files": "hartlib.core.files",
    "hartlib.operations": "hartlib.ops.operations",
    "hartlib.sts_car_codes": "hartlib.ops.sts_car_codes",
    "hartlib.spot_waybills": "hartlib.ops.spot_waybills",
    "hartlib.waybill_inventory": "hartlib.ops.waybill_inventory",
    "hartlib.map_revision": "hartlib.ops.map_revision",
    "hartlib.sts_rows": "hartlib.ops.sts_rows",
    "hartlib.hosts": "hartlib.control.hosts",
    "hartlib.jmri_profile": "hartlib.control.jmri_profile",
    "hartlib.sml_qa": "hartlib.control.sml_qa",
    "hartlib.wiring": "hartlib.layout.wiring",
    "hartlib.wiring_rows": "hartlib.layout.wiring_rows",
    "hartlib.lcos_nodes": "hartlib.layout.lcos_nodes",
    "hartlib.lcos_routes": "hartlib.layout.lcos_routes",
    "hartlib.head_lamps": "hartlib.layout.head_lamps",
    "hartlib.devices": "hartlib.layout.devices",
    "hartlib.device_changes": "hartlib.layout.device_changes",
    "hartlib.device_describe": "hartlib.layout.device_describe",
    "hartlib.device_ids": "hartlib.layout.device_ids",
    "hartlib.device_map_facts": "hartlib.layout.device_map_facts",
    "hartlib.device_merge": "hartlib.layout.device_merge",
    "hartlib.device_read": "hartlib.layout.device_read",
    "hartlib.device_row_checks": "hartlib.layout.device_row_checks",
    "hartlib.device_rows": "hartlib.layout.device_rows",
    "hartlib.device_schema": "hartlib.layout.device_schema",
    "hartlib.device_writes": "hartlib.layout.device_writes",
    "hartlib.levels": "hartlib.layout.levels",
    "hartlib.level_devices": "hartlib.layout.level_devices",
    "hartlib.level_masts": "hartlib.layout.level_masts",
    "hartlib.tables": "hartlib.layout.tables",
    "hartlib.tables_build": "hartlib.layout.tables_build",
    "hartlib.tables_normal": "hartlib.layout.tables_normal",
    "hartlib.tables_roundtrip": "hartlib.layout.tables_roundtrip",
    "hartlib.tables_sections": "hartlib.layout.tables_sections",
    "hartlib.tables_sml": "hartlib.layout.tables_sml",
    "hartlib.store_items": "hartlib.layout.store_items",
    "hartlib.store_keys": "hartlib.layout.store_keys",
    "hartlib.store_plan": "hartlib.layout.store_plan",
    "hartlib.store_split": "hartlib.layout.store_split",
    "hartlib.block_lengths": "hartlib.layout.block_lengths",
    "hartlib.block_numbering": "hartlib.layout.block_numbering",
    "hartlib.cats": "hartlib.layout.cats",
    "hartlib.coordinator": "hartlib.layout.coordinator",
    "hartlib.drawing_keys": "hartlib.layout.drawing_keys",
    "hartlib.fact_rows": "hartlib.layout.fact_rows",
    "hartlib.hand_lists": "hartlib.layout.hand_lists",
    "hartlib.jmri_bean": "hartlib.layout.jmri_bean",
    "hartlib.layer_files": "hartlib.layout.layer_files",
    "hartlib.names": "hartlib.layout.names",
    "hartlib.occupancy_bindings": "hartlib.layout.occupancy_bindings",
    "hartlib.parked": "hartlib.layout.parked",
    "hartlib.places": "hartlib.layout.places",
    "hartlib.plan_facts": "hartlib.layout.plan_facts",
    "hartlib.railroad": "hartlib.layout.railroad",
    "hartlib.railroad_facts": "hartlib.layout.railroad_facts",
    "hartlib.railroad_invariants": "hartlib.layout.railroad_invariants",
    "hartlib.startup_logixng": "hartlib.layout.startup_logixng",
    "hartlib.station_facts": "hartlib.layout.station_facts",
    "hartlib.switch_rows": "hartlib.layout.switch_rows",
    "hartlib.track_names": "hartlib.layout.track_names",
}

# why: hartlib.paths was split by owner (D12); its old name serves each name from the module that now holds it,
# why: the old name is read-only: a patch of it reaches no caller, so patch the owner module
SPLIT = {
    "hartlib.paths": {
        "hartlib.core.paths": ("REPO_ROOT", "main_checkout", "cache_dir", "rel"),
        "hartlib.layout.paths": (
            "JMRI_DIR",
            "LAYOUT",
            "LAYOUT_DIR",
            "LAYOUT_DATA",
            "LAYOUT_OUTPUT",
            "LAYOUT_SCRIPTS",
            "REPO_TABLES_XML",
            "WIRING",
            "SIGNAL_HEAD_PLAN",
            "CATS_DIR",
            "JMRI_USER_FILES",
            "TABLES_XML",
            "TABLES_OVERRIDDEN",
            "check_only_message",
            "exit_if_overridden",
            "layout_paths",
        ),
        "hartlib.control.paths": ("lcos_bridge", "pulled_stores_dir"),
        "hartlib.ops.paths": ("car_images_final",),
    }
}


def _split_module(name: str) -> ModuleType:
    owner = {attr: module for module, attrs in SPLIT[name].items() for attr in attrs}
    module = ModuleType(name)

    def lookup(attr: str) -> object:
        if attr not in owner:
            raise AttributeError(f"module {name!r} has no attribute {attr!r}")
        return getattr(importlib.import_module(owner[attr]), attr)

    module.__getattr__ = lookup  # type: ignore[method-assign]
    module.__dir__ = lambda: sorted(owner)  # type: ignore[method-assign]
    setattr(module, "__all__", sorted(owner))
    return module


class _OldNames(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def __init__(self) -> None:
        self.specs: dict[str, importlib.machinery.ModuleSpec | None] = {}

    def find_spec(
        self, fullname: str, path: Sequence[str] | None, target: ModuleType | None = None
    ) -> importlib.machinery.ModuleSpec | None:
        return importlib.util.spec_from_loader(fullname, self) if fullname in MOVED or fullname in SPLIT else None

    def create_module(self, spec: importlib.machinery.ModuleSpec) -> ModuleType:
        if spec.name in SPLIT:
            self.specs[spec.name] = spec
            return _split_module(spec.name)
        module = importlib.import_module(MOVED[spec.name])
        self.specs[module.__name__] = module.__spec__
        return module

    def exec_module(self, module: ModuleType) -> None:
        module.__spec__ = self.specs[module.__name__]

    # why: python3 -m with an old name (a check's command, a generated report's text) runs the moved module
    def get_code(self, fullname: str) -> CodeType:
        return compile(
            f"import runpy; runpy.run_module({MOVED[fullname]!r}, run_name='__main__', alter_sys=True)"
            if fullname in MOVED
            else "",
            fullname,
            "exec",
        )


# why: a MOVED old name loads as the moved module itself, so a mock.patch of it patches what the code uses (ADR-044)
if not any(type(f).__module__ == __name__ and type(f).__name__ == _OldNames.__name__ for f in sys.meta_path):
    sys.meta_path.append(_OldNames())
