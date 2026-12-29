"""node_host.py, the one node the per-case node tests share."""

from __future__ import annotations

import shutil
import unittest

import node_host


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NodeHost(unittest.TestCase):
    def test_a_rejection_nobody_handles_fails_its_own_job_only(self) -> None:
        done = node_host.run("Promise.reject(new Error('lost')); 0")
        self.assertEqual(done.returncode, 1)
        self.assertIn("lost", done.stderr)
        self.assertEqual(node_host.run("console.log('next')").returncode, 0)

    def test_an_exit_code_the_job_sets_is_its_status(self) -> None:
        self.assertEqual(node_host.run("process.exitCode = 3").returncode, 3)
        self.assertEqual(node_host.run("0").returncode, 0)

    def test_a_host_that_ended_is_replaced(self) -> None:
        node_host.run("0")
        dead = node_host._HOSTS[0]
        dead.kill()
        dead.wait()
        self.assertEqual(node_host.run("console.log('again')").stdout, "again\n")

    def test_info_and_debug_are_captured_and_a_stray_line_stops_the_host(self) -> None:
        self.assertEqual(node_host.run("console.info('i'); console.debug('d')").stdout, "i\nd\n")
        with self.assertRaisesRegex(AssertionError, "does not parse"):
            node_host.run("require('fs').writeSync(1, 'stray\\n')")
        self.assertEqual(node_host._HOSTS, [])
        self.assertEqual(node_host.run("console.log('next')").stdout, "next\n")


if __name__ == "__main__":
    unittest.main()
