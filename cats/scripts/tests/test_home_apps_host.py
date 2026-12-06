"""The JMRI home page's STS, mimic and speed-match links: the Pi and the Mac follow the page host (the speed-match page is Pi-only), Windows names the Pi."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
HOME_PATH = ROOT / "jmri/resources/jmri-web/servlet/home/Home.html"
HOME = HOME_PATH.read_text(encoding="utf-8")
WIN = (ROOT / "tools/hosts/windows/apply_hart_package_local.ps1").read_text(encoding="utf-8")
INSTALL = ROOT / "cats/scripts/install_jmri_web_override.sh"
MARKER = 'var HART_APPS_HOST = "";'
PORT_MARKER = 'var HART_MIMIC_PORT = "";'
PI_MARKER = 'var HART_PI_HOST = "";'
SYNC = (ROOT / "tools/hosts/deploy/ship_mac.sh").read_text(encoding="utf-8")  # the Mac install step
NODE = shutil.which("node")


def _link_script(html):
    start = html.index(MARKER.split("=")[0])
    return html[html.rindex("<script>", 0, start) + len("<script>") : html.index("</script>", start)]


def _links(html, page_host):
    """Run the page's link script under Node with a fake DOM; return the hrefs it sets."""
    # The page gives STS no static address.
    links = {"sts-link": None, "mimic-link": "/web/mimic/", "speedmatch-link": "/web/speedmatch/"}
    js = (
        "const links = %s;\n"
        "const document = { getElementById: (id) => ({ set href(v) { links[id] = v; } }) };\n"
        "const location = { hostname: %s };\n%s\nconsole.log(JSON.stringify(links));"
        % (json.dumps(links), json.dumps(page_host), _link_script(html))
    )
    out = subprocess.run([NODE, "-e", js], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def _filled(host):
    return HOME.replace(MARKER, 'var HART_APPS_HOST = "%s";' % host)


class Source(unittest.TestCase):
    def test_home_has_one_empty_marker(self):
        self.assertEqual(HOME.count(MARKER), 1)
        self.assertEqual(HOME.count(PORT_MARKER), 1)
        self.assertEqual(HOME.count(PI_MARKER), 1)

    def test_mac_deploy_sets_only_the_mimic_port(self):
        mac = re.search(r'^\s*(.*)bash "\$ROOT/cats/scripts/install_jmri_web_override\.sh"', SYNC, re.M).group(1)
        self.assertIn("HART_MIMIC_PORT=", mac)
        self.assertIn("HART_PI_HOST=", mac)  # the speed-match page is on the Pi only
        self.assertNotIn("HART_APPS_HOST", mac)  # follow the page host: localhost on the Mac

    def test_sts_link_has_no_static_address(self):
        # Only the script sets it, from the page's host or the Windows deploy's Pi name.
        tag = re.search(r'<a id="sts-link"[^>]*>', HOME).group(0)
        self.assertNotIn("href", tag)
        self.assertNotIn("localhost:8980", HOME)

    def test_windows_fills_the_same_marker(self):
        self.assertIn("$marker = '" + MARKER + "'", WIN)
        self.assertRegex(WIN, r"\$PiHost = '[^']+'")
        self.assertIn("Write-Warning", WIN)  # a missing marker must not stop the Windows deploy


@unittest.skipUnless(NODE, "node not installed")
class Behaviour(unittest.TestCase):
    def test_on_the_pi_links_follow_the_page_host(self):
        self.assertEqual(
            _links(HOME, "10.0.0.150"),
            {
                "sts-link": "http://10.0.0.150:8980/sts/",
                "mimic-link": "/web/mimic/",
                "speedmatch-link": "/web/speedmatch/",
            },
        )

    def test_off_the_pi_links_name_the_pi(self):
        self.assertEqual(
            _links(_filled("RPi-JMRI.local"), "10.0.0.28"),
            {
                "sts-link": "http://RPi-JMRI.local:8980/sts/",
                "mimic-link": "http://RPi-JMRI.local:12080/web/mimic/",
                "speedmatch-link": "http://RPi-JMRI.local:12080/web/speedmatch/",
            },
        )

    def test_windows_host_is_a_working_value(self):
        host = re.search(r"\$PiHost = '([^']+)'", WIN).group(1)
        links = _links(_filled(host), "10.0.0.28")
        self.assertEqual(links["sts-link"], "http://%s:8980/sts/" % host)
        self.assertEqual(links["speedmatch-link"], "http://%s:12080/web/speedmatch/" % host)


class Install(unittest.TestCase):
    def _run(self, apps_host, mimic_port=None, pi_host=None):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "cats/scripts").mkdir(parents=True)
        shutil.copy(INSTALL, tmp / "cats/scripts" / INSTALL.name)
        web = tmp / "jmri/resources/jmri-web/servlet/home"
        web.mkdir(parents=True)
        shutil.copy(HOME_PATH, web / "Home.html")
        home = tmp / "home"
        (home / "JMRI_UserFiles").mkdir(parents=True)
        env = {"HOME": str(home), "PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        if apps_host:
            env["HART_APPS_HOST"] = apps_host
        if mimic_port:
            env["HART_MIMIC_PORT"] = mimic_port
        if pi_host:
            env["HART_PI_HOST"] = pi_host
        subprocess.run(["bash", str(tmp / "cats/scripts" / INSTALL.name)], env=env, check=True, capture_output=True)
        return (home / "JMRI_UserFiles/web/servlet/home/Home.html").read_text(encoding="utf-8")

    def test_pi_install_keeps_the_marker_empty(self):
        installed = self._run(None)
        self.assertIn(MARKER, installed)
        self.assertIn(PI_MARKER, installed)

    @unittest.skipUnless(NODE, "node not installed")
    def test_pi_install_links_speedmatch_locally(self):
        self.assertEqual(_links(self._run(None), "10.0.0.150")["speedmatch-link"], "/web/speedmatch/")

    def test_rejects_a_pi_host_that_is_not_a_name(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self._run(None, None, "pi/x")

    def test_mac_install_names_the_pi(self):
        installed = self._run("RPi-JMRI.local")
        self.assertIn('var HART_APPS_HOST = "RPi-JMRI.local";', installed)
        self.assertNotIn(MARKER, installed)

    def test_rejects_a_mimic_port_that_is_not_a_number(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self._run(None, "8765/x")

    @unittest.skipUnless(NODE, "node not installed")
    def test_mac_install_links_to_the_mac(self):
        installed = self._run(None, "8765", "RPi-JMRI.local")
        self.assertIn(MARKER, installed)
        for host in ("localhost", "10.0.0.53"):
            self.assertEqual(
                _links(installed, host),
                {
                    "sts-link": "http://%s:8980/sts/" % host,
                    "mimic-link": "http://%s:8765/" % host,
                    "speedmatch-link": "http://RPi-JMRI.local:12080/web/speedmatch/",
                },
            )


if __name__ == "__main__":
    unittest.main()
