from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github/workflows/check.yml").is_file())
WORKFLOW = ROOT / ".github/workflows/check.yml"
BODY = "HART_PR_BODY: ${{ github.event.pull_request.body }}"
# why: docs_checks.sh (light_checks.sh runs it), guards.sh and check.sh each run the agent-docs step
RUNNERS = (
    "factory/ci/docs_checks.sh",
    "factory/ci/light_checks.sh",
    "factory/ci/guards.sh",
    "factory/check.sh",
    "check_agent_docs.py",
)
JOB = re.compile(r"^  ([\w-]+):\s*$")
STEP = "      - "


def code(line: str) -> str:
    return "" if line.lstrip().startswith("#") else line.split(" #", 1)[0].rstrip()


def jobs(text: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    inside, name = False, ""
    for line in text.splitlines():
        if not line.startswith(" ") and line.strip():
            inside = line.strip() == "jobs:"
            continue
        match = JOB.match(line) if inside else None
        if match:
            name = match.group(1)
            found[name] = []
        elif inside and name:
            found[name].append(code(line))
    return found


def split(lines: list[str]) -> tuple[list[str], list[list[str]]]:
    head: list[str] = []
    steps: list[list[str]] = []
    for line in lines:
        if line.startswith(STEP):
            steps.append([line])
        elif steps:
            steps[-1].append(line)
        else:
            head.append(line)
    return head, steps


def env_value(step: list[str], key: str) -> str | None:
    for line in step:
        match = re.match(rf"^\s+{key}:\s*(.*?)\s*(#.*)?$", line)
        if match:
            return match.group(1).strip("'\"")
    return None


def runs_agent_docs(step: list[str]) -> bool:
    text = "\n".join(step)
    if not any(runner in text for runner in RUNNERS):
        return False
    if "factory/ci/guards.sh --names" in text and text.count("factory/ci/guards.sh") == 1:
        return False
    only = env_value(step, "CHECK_ONLY")
    if only is not None and "factory/ci/guards.sh" in text and not re.search(only, "agent-docs"):
        return False
    elsewhere = env_value(step, "CHECK_GUARDS") == "elsewhere"
    return not (
        elsewhere
        and "factory/check.sh" in text
        and not any(runner in text for runner in RUNNERS if runner != "factory/check.sh")
    )


def missing_body(text: str) -> list[str]:
    gaps: list[str] = []
    for name, lines in jobs(text).items():
        head, steps = split(lines)
        if any(line.strip() == BODY for line in head):
            continue
        gaps.extend(f"{name}: {s[0].strip()}" for s in steps if runs_agent_docs(s) and not any(BODY in x for x in s))
    return gaps


class PrBody(unittest.TestCase):
    def test_every_job_that_runs_agent_docs_has_the_pr_body(self) -> None:
        self.assertEqual([], missing_body(WORKFLOW.read_text(encoding="utf-8")))

    def test_the_docs_light_job_has_it_for_its_docs_and_light_paths(self) -> None:
        head, steps = split(jobs(WORKFLOW.read_text(encoding="utf-8"))["docs-light"])
        self.assertIn(BODY, [line.strip() for line in head])
        # why: the docs path leaves the guards, agent-docs among them, to the guards job (lane L19 of ci-trim)
        self.assertFalse([s for s in steps if runs_agent_docs(s) and "docs_checks.sh" in "\n".join(s)])
        self.assertTrue([s for s in steps if "docs_checks.sh" in "\n".join(s)])
        self.assertTrue([s for s in steps if runs_agent_docs(s) and "light_checks.sh" in "\n".join(s)])

    def test_a_job_without_it_is_named(self) -> None:
        text = (
            "jobs:\n"
            "  check:\n"
            "    env:\n"
            "      KIND: docs\n"
            "    steps:\n"
            "      - name: Quick docs checks\n"
            "        run: bash factory/ci/docs_checks.sh\n"
        )
        self.assertEqual(["check: - name: Quick docs checks"], missing_body(text))
        self.assertEqual([], missing_body(text.replace("      KIND: docs\n", f"      KIND: docs\n      {BODY}\n")))

    def test_a_step_with_it_in_its_own_env_passes(self) -> None:
        text = (
            "jobs:\n"
            "  check:\n"
            "    steps:\n"
            "      - name: Light checks\n"
            "        env:\n"
            f"          {BODY}\n"
            "        run: bash factory/ci/light_checks.sh\n"
        )
        self.assertEqual([], missing_body(text))

    def test_steps_that_leave_agent_docs_out_need_no_body(self) -> None:
        text = (
            "jobs:\n"
            "  shard:\n"
            "    steps:\n"
            "      - id: checks\n"
            "        run: ./factory/check.sh\n"
            "        env:\n"
            "          CHECK_GUARDS: elsewhere     # the guards job ran them\n"
            "  habits:\n"
            "    steps:\n"
            "      - id: habits\n"
            "        env:\n"
            '          CHECK_ONLY: "^habits$"\n'
            "        run: bash factory/ci/guards.sh\n"
        )
        self.assertEqual([], missing_body(text))
        self.assertEqual(["habits: - id: habits"], missing_body(text.replace('"^habits$"', '"^(habits|agent-docs)$"')))


if __name__ == "__main__":
    unittest.main()
