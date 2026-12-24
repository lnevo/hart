#!/usr/bin/env hart-python
"""Forwarder: the file moved to factory/repo/repo_python.py; a host with an older checkout runs this path."""

import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parents[1] / "repo/repo_python.py"), run_name="__main__")
