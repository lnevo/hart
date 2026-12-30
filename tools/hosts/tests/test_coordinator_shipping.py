"""Every install of signal_coordinator.py and its sibling modules deletes the compiled class Jython left beside each
one, on the Mac (ship_mac.sh), the Pi and Windows. That each package holds every module is in test_deploy_stage.py,
and that the hosts install the one list is in test_jython_list.py.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import coordinator  # noqa: E402
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/tests")
    from pi_drop import applied

DEPLOY = ROOT / "tools/hosts/deploy"
WIN_APPLY = ROOT / "tools/hosts/windows/apply_hart_package_local.ps1"
SIBLINGS = coordinator.sibling_modules()
# The loader both scripts import their siblings with: shipped with signal_coordinator.py's modules, first.
LOADER = "jython_siblings"
SHIPPED = (LOADER, *SIBLINGS)
# The Mac's copy loop: the Start Up scripts, the coordinator's modules and panel_status.py's parts.
MAC_LOOP = (
    'for f in "${JYTHON_STARTUP_SCRIPTS[@]}" "${JYTHON_SIBLING_MODULES[@]}" "${JYTHON_PANEL_STATUS_PARTS[@]}"; do'
)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class CoordinatorShipping(unittest.TestCase):
    # Jython writes <module>$py.class beside a module it imports and reuses it while it is not older than the .py:
    # a deploy that keeps the source's time (Copy-Item) or rolls back could leave a newer stale class that wins.
    MAC_RM = 'rm -f "$dest/$(basename "$f" .py)\\$py.class"'
    PI_RM = 'rm -f "$UF/jython/$(basename "$f" .py)\\$py.class"'
    WIN_RM = "[System.IO.Path]::GetFileNameWithoutExtension($src) + '$py.class'"

    def copy_loop(self, text: str, opener: str, where: str) -> str:
        """The body of the loop that copies the jython files, from `opener` to its `done`."""
        found = re.findall(re.escape(opener) + r"(.*?)^\s*done\s*$", text, re.M | re.S)
        self.assertEqual(len(found), 1, f"{where}: one copy loop opened by {opener!r}")
        return found[0]

    def test_each_site_deletes_the_compiled_class_of_what_it_copies(self) -> None:
        mac = self.copy_loop(read(DEPLOY / "ship_mac.sh"), MAC_LOOP, "ship_mac.sh")
        self.assertIn(self.MAC_RM, mac)
        win = read(WIN_APPLY)
        loop = win[win.index("foreach ($src in $jythonSrc) {") : win.index('Write-Host ("preference:jython scripts')]
        self.assertIn(self.WIN_RM, loop)
        self.assertIn("Remove-Item -LiteralPath $compiled -Force", loop)

    def test_the_pi_deletes_the_compiled_class_of_each_module_it_installs(self) -> None:
        stale = {f"JMRI_UserFiles/jython/{n}$py.class": "stale" for n in ("signal_coordinator", *SHIPPED)}
        with applied({}, installed={**stale, "JMRI_UserFiles/jython/other$py.class": "keep"}) as pi:
            self.assertEqual(pi.code, 0, pi.out)
            self.assertEqual(sorted(p.name for p in (pi.user_files / "jython").glob("*$py.class")), ["other$py.class"])

    def test_the_bash_deletes_remove_each_modules_class_only(self) -> None:
        names = ["signal_coordinator", *SHIPPED]
        for line, var in ((self.MAC_RM, "dest"), (self.PI_RM, "UF")):
            with tempfile.TemporaryDirectory() as tmp:
                jython = Path(tmp) / "jython" if var == "UF" else Path(tmp)
                jython.mkdir(exist_ok=True)
                for n in names:
                    (jython / f"{n}$py.class").write_text("stale", encoding="utf-8")
                (jython / "other$py.class").write_text("keep", encoding="utf-8")
                script = "\n".join(f'f="/pkg/jmri/scripts/{n}.py"; {line}' for n in names)
                subprocess.run(
                    ["bash", "-c", script],
                    check=True,
                    env={var: tmp if var == "UF" else str(jython), "PATH": "/usr/bin:/bin"},
                )
                self.assertEqual(sorted(p.name for p in jython.iterdir()), ["other$py.class"], var)


if __name__ == "__main__":
    unittest.main()
