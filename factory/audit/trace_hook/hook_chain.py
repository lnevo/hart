import importlib.util
import os
import sys


def run_next(hook_dir: str, name: str) -> None:
    seen = False
    for entry in list(sys.path):
        folder = os.path.abspath(entry or os.getcwd())
        if folder == hook_dir:
            seen = True
            continue
        candidate = os.path.join(folder, "sitecustomize.py")
        if seen and os.path.isfile(candidate):
            spec = importlib.util.spec_from_file_location(name, candidate)
            if spec is None or spec.loader is None:
                raise ImportError(f"cannot load {candidate}")
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            return
