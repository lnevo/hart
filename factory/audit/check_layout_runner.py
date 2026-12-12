#!/usr/bin/env hart-python
"""The Layout fact checks as one runner with one parse of tables.xml (the checks and their order: CHECKS)."""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import sys
import traceback
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import tables  # noqa: E402

REPO = next(p for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir())
LAYOUT_SCRIPTS = REPO / "jmri/layouts/hart/scripts"


def load_script(path: Path) -> ModuleType:
    """The script at `path` as a module, loaded once."""
    name = path.stem
    if name in sys.modules and getattr(sys.modules[name], "__file__", None) == str(path):
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _panel_contracts() -> int:
    code: int = load_script(LAYOUT_SCRIPTS / "audit_panel_contracts.py").main(["--strict"])
    return code


def _sml_invariants() -> int:
    code: int = load_script(REPO / "factory/audit/check_sml_invariants.py").main()
    return code


def _wiring_crosswalk() -> int:
    code: int = load_script(REPO / "factory/audit/check_wiring_crosswalk.py").main()
    return code


def _layout_facts() -> int:
    code: int = load_script(REPO / "factory/audit/check_layout_facts.py").main([])
    return code


def _railroad_facts() -> int:
    from hartlib.layout import railroad

    return railroad.main(["check"])


def _devices() -> int:
    from hartlib.layout import devices

    return devices.main(["check"])


def _parked() -> int:
    from hartlib.layout import parked

    return parked.main(["check"])


CHECKS: tuple[tuple[str, Callable[[], int]], ...] = (
    ("panel-contracts", _panel_contracts),
    ("sml-invariants", _sml_invariants),
    ("wiring-crosswalk", _wiring_crosswalk),
    ("layout-facts", _layout_facts),
    ("railroad-facts", _railroad_facts),
    ("devices", _devices),
    ("parked", _parked),
)


@contextlib.contextmanager
def shared_tables_read() -> Iterator[dict[Path, ET.Element]]:
    """While open, tables.read gives one shared root per file."""
    original = tables.read
    cache: dict[Path, ET.Element] = {}

    def read(path: Path | str | None = None) -> ET.Element:
        key = Path(path if path is not None else paths.TABLES_XML).resolve()
        if key not in cache:
            cache[key] = original(key)
        return cache[key]

    tables.read = read  # type: ignore[assignment]
    try:
        yield cache
    finally:
        tables.read = original  # type: ignore[assignment]


def run_one(name: str, check: Callable[[], int]) -> int:
    """One check's exit code; 1 with a traceback when it raises."""
    print(f"== {name} ==", flush=True)
    try:
        return check()
    except SystemExit as stop:
        if isinstance(stop.code, int):
            return stop.code
        if stop.code:
            print(stop.code, file=sys.stderr)
        return 1 if stop.code else 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError, ET.ParseError):
        # why: one check's crash must not hide the others' results
        traceback.print_exc()
        return 1


def run(only: list[str] | None = None) -> int:
    """Run the checks (all, or `only`); the highest exit code."""
    chosen = [(n, c) for n, c in CHECKS if not only or n in only]
    worst = 0
    failed: list[str] = []
    with shared_tables_read():
        for name, check in chosen:
            code = run_one(name, check)
            sys.stdout.flush()
            if code:
                failed.append(f"{name} (exit {code})")
            worst = max(worst, code)
    print(f"layout runner: {len(chosen)} checks, {len(failed)} failed" + (": " + ", ".join(failed) if failed else ""))
    return worst


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", nargs="+", choices=[n for n, _ in CHECKS], help="run these checks only")
    args = ap.parse_args(argv)
    return run(args.only)


if __name__ == "__main__":
    sys.exit(main())
