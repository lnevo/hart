# why: a node per test case pays its start each time; one node answers them all. Not a test file: it holds no tests.

from __future__ import annotations

import atexit
import json
import select
import subprocess

# each job gets a fresh context and an empty require cache; env and cwd stay those of the first call
HOST = r"""
const vm = require('vm'), util = require('util'), readline = require('readline')
readline.createInterface({ input: process.stdin }).on('line', async (line) => {
  const { code, argv } = JSON.parse(line)
  let stdout = '', stderr = '', status = 0
  console.log = (...a) => { stdout += util.format(...a) + '\n' }
  console.error = console.warn = (...a) => { stderr += util.format(...a) + '\n' }
  try { await vm.runInNewContext(code, { require, console, process: { argv: ['node', ...argv] } }) }
  catch (e) { stderr += String((e && e.stack) || e); status = 1 }
  for (const key of Object.keys(require.cache)) delete require.cache[key]
  process.stdout.write(JSON.stringify({ status, stdout, stderr }) + '\n')
})
"""
_HOSTS: list[subprocess.Popen[str]] = []


def stop() -> None:
    while _HOSTS:
        host = _HOSTS.pop()
        host.kill()
        host.communicate()


atexit.register(stop)


def run(code: str, *argv: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
    """What `node -e code argv...` answers: its console output, and returncode 1 when it throws."""
    if not _HOSTS:
        pipe = subprocess.PIPE
        _HOSTS.append(subprocess.Popen(["node", "-e", HOST], stdin=pipe, stdout=pipe, text=True, encoding="utf-8"))
    host = _HOSTS[0]
    assert host.stdin and host.stdout
    host.stdin.write(json.dumps({"code": code, "argv": argv}) + "\n")
    host.stdin.flush()
    line = host.stdout.readline() if select.select([host.stdout], [], [], timeout)[0] else ""
    if not line:
        stop()
        raise AssertionError(f"node gave no answer in {timeout:g} s or ended")
    done = json.loads(line)
    return subprocess.CompletedProcess(["node"], done["status"], done["stdout"], done["stderr"])
