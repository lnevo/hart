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
  console.info = console.debug = console.log
  console.error = console.warn = (...a) => { stderr += util.format(...a) + '\n' }
  const fail = (e) => { stderr += String((e && e.stack) || e); status = 1 }
  process.on('unhandledRejection', fail)
  const proc = { argv: ['node', ...argv] }
  try { await vm.runInNewContext(code, { require, console, process: proc }) }
  catch (e) { fail(e) }
  // node reports a rejection nobody handled only after the microtasks drain
  await new Promise(setImmediate)
  process.off('unhandledRejection', fail)
  // the job's own code sets exitCode on proc, a module it requires sets it on the host's process
  status = status || Number(proc.exitCode || process.exitCode || 0)
  process.exitCode = 0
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
    """What `node -e code argv...` answers: its console output, and returncode 1 when it throws, else its exitCode.

    Not node -e: no process.exit, and work pending after the reply (timers, I/O callbacks) is not seen; a test that
    needs those runs `node -e` itself."""
    if _HOSTS and _HOSTS[0].poll() is not None:
        stop()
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
    try:
        done = json.loads(line)
        return subprocess.CompletedProcess(["node"], done["status"], done["stdout"], done["stderr"])
    except (ValueError, KeyError, TypeError) as err:
        # why: something else wrote to node's stdout, so every later reply would be one line late
        stop()
        raise AssertionError(f"node gave a reply that does not parse: {line!r}") from err
