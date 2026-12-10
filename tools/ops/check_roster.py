#!/usr/bin/env python3
"""Moved to ops/hart-ops/bin/check_roster.py (W4, ADR-044); this wrapper keeps the old path working for one release."""

import ast
import runpy
import sys
from pathlib import Path

sys.argv[0] = str(Path(__file__).resolve().parents[2] / "ops/hart-ops/bin/check_roster.py")
if sys.argv[1:2] in (["-h"], ["--help"]):
    print(ast.get_docstring(ast.parse(Path(sys.argv[0]).read_text(encoding="utf-8"))))
    sys.exit(0)
runpy.run_path(sys.argv[0], run_name="__main__")
