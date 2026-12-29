"""What python code on a command line does with a host tool or a field topic it names, for the two guards."""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Sequence

import acts
import land_python
import shell_parse
import subagent_land
from shell_parse import SimpleCommand

FIELD_TOPIC = "track/cmd"
FIELD_PUBLISHERS = {"mosquitto_pub"}
SENDS = re.compile(r"(?:.*\.)?(publish|publish_\w+|send|send_\w+|sendall|sendto|single|multiple)")
BROKER = re.compile(r"(?:.*\.)?(paho|mosquitto|serial_to_mqtt)(\..*)?")


def is_python(cmd: SimpleCommand) -> bool:
    return acts.program(cmd).startswith(("python", "hart-python"))


def unseen_start(text: str) -> bool:
    # why: run([c, x]) and run(["bash"], input=...) start what the code does not show
    found, rough = acts.parse(text)
    bare = any(len(c.words) == 1 and c.words[0] in shell_parse.SHELLS and not c.stdin for c in found)
    return rough or bare or any(c.words and not acts.program(c) for c in found)


def code_acts(
    found: Sequence[SimpleCommand],
    cmd: SimpleCommand,
    named: Callable[[str], bool],
    does: Callable[[str], bool],
    own: re.Pattern[str],
) -> bool:
    """True when the python on `cmd` names the act and does it or may do it. A script file is not read."""
    ops = shell_parse.operands(list(cmd.words[1:]))[0]
    letter = subagent_land.python_option(ops)[0]
    fed = "\n".join(" ".join(c.words) + "\n" + c.stdin for c in acts.feeders(found, cmd)) if cmd.input_unseen else ""
    if letter == "m" or cmd.from_input:
        return named("\n".join([*cmd.words, fed]))
    if not letter and acts.script_index("python", ops) is not None:
        return False
    code, argv = subagent_land.python_code(cmd, ops)
    if not code:
        return named(fed)
    done = land_python.acts(
        land_python.Program(code, argv, fed),
        land_python.Act(named, lambda text, _: does(text) or unseen_start(text), own, lambda text, _: does(text)),
    )
    return named(code + fed) if done is None else done


def starts(cmd: SimpleCommand, does: Callable[[str], bool]) -> bool:
    code = subagent_land.python_code(cmd, shell_parse.operands(list(cmd.words[1:]))[0])[0]
    return land_python.starts(code, does)


def imports_broker(cmd: SimpleCommand) -> bool:
    code = subagent_land.python_code(cmd, shell_parse.operands(list(cmd.words[1:]))[0])[0]
    return any(BROKER.fullmatch(full) for _, full in land_python.imported(land_python.parsed(code) or []))


def topic_given(cmd: SimpleCommand) -> bool:
    # why: a helper from another module may publish the topic it is given: x.set_turnout("track/cmd/turnout/1")
    code = subagent_land.python_code(cmd, shell_parse.operands(list(cmd.words[1:]))[0])[0]
    nodes = land_python.parsed(code) or []
    names = {
        k: v for k, v in land_python.imported(nodes) if v.split(".")[0] not in land_python.STDLIB | land_python.HOOKS
    }
    calls = [n for n in nodes if isinstance(n, ast.Call) and land_python.dotted(n.func, names).split(".")[0] in names]
    given = [land_python.word(v) for n in calls for v in (*n.args, *(k.value for k in n.keywords))]
    return any(re.fullmatch(rf"{FIELD_TOPIC}\S*", v) for v in given)


def names_topic(text: str) -> bool:
    return FIELD_TOPIC in text


def field_act(found: Sequence[SimpleCommand], cmd: SimpleCommand, line: str) -> bool:
    if acts.program(cmd) in FIELD_PUBLISHERS:
        return names_topic(acts.with_input(found, cmd, " ".join(cmd.words)))
    if is_python(cmd) and subagent_land.python_code(cmd, shell_parse.operands(list(cmd.words[1:]))[0])[0]:
        return code_acts(found, cmd, names_topic, field_publish, SENDS) or topic_given(cmd)
    if names_topic(acts.with_input(found, cmd, acts.inline_code(cmd))):
        return True
    return publishes(acts.hidden_text(found, cmd, line))


def publishes(text: str) -> bool:
    return names_topic(text) and ("publish" in text or any(p in text for p in FIELD_PUBLISHERS))


def field_publish(command: str) -> bool:
    found, rough = acts.parse(command)
    return any(field_act(found, cmd, command) for cmd in found) or (rough and publishes(command))
