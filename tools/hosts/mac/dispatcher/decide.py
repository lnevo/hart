from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from plan import Moves, best_path, cost, route_words
from route_table import Direction, Move
from understand import Call


@dataclass(frozen=True)
class Reply:
    text: str
    commands: tuple[str, ...] = ()
    lined: tuple[str, ...] = ()


@dataclass
class Desk:
    crew: str | None = None
    granted: dict[str, Move] = field(default_factory=dict)
    last: str = ""
    position: dict[str, str] = field(default_factory=dict)
    goal: dict[str, str] = field(default_factory=dict)
    read_back: dict[str, bool] = field(default_factory=dict)


def spoken(crew: str) -> str:
    return " ".join(crew)


def short(block: str) -> str:
    return block.removeprefix("Track ")


def cp_phrase(move: Move, cp_of: Mapping[str, str]) -> str:
    parts = []
    for s in move.switches:
        number = s.switch.removeprefix("Switch ")
        where = cp_of.get(number)
        how = "normal" if s.state == "CLOSED" else "reversed"
        parts.append(f"switch {number}{f' at {where}' if where else ''} {how}")
    text = ", ".join(parts)
    return text[:1].upper() + text[1:]


def track_of(move: Move) -> set[str]:
    return {*move.blocks, move.end, *(s.switch for s in move.switches)}


def holder(desk: Desk, crew: str | None, move: Move) -> str | None:
    mine = track_of(move)
    return next((c for c, m in desk.granted.items() if c != crew and track_of(m) & mine), None)


def plan_for(call: Call, place: str, goal: str | None, moves: Moves, cp_of: Mapping[str, str]) -> list[Move]:
    directions: list[Direction] = [call.direction] if call.direction else ["east", "west"]
    options = [m for d in directions for m in moves(place, d)]
    if goal:
        direct = [m for m in options if m.end == goal]
        if direct:
            return [min(direct, key=lambda m: cost(m, cp_of))]
        return best_path(moves, place, directions, goal, cp_of)
    return options if len(options) == 1 else []


def read_back(call: Call, desk: Desk, crew: str | None, who: str) -> Reply:
    m = desk.granted.get(crew or "")
    if not m:
        return Reply(f"{who}, dispatcher. No authority on file. Say your location and direction, over.")
    said = call.text.lower().replace("-", " ")
    if short(m.end).lower().replace("-", " ") not in said:
        return Reply(
            f"{who}, dispatcher. Negative. Your authority is {m.direction}bound, {short(m.start)} to {short(m.end)}. "
            "Read it back, over."
        )
    desk.read_back[crew or ""] = True
    return Reply(f"{who}, dispatcher. Read back correct, {short(m.start)} to {short(m.end)}. Dispatcher out.")


def decide(
    call: Call,
    desk: Desk,
    moves: Moves,
    turnout_state: Mapping[str, str],
    occupied: Callable[[str], bool],
    cp_of: Mapping[str, str],
) -> Reply:
    crew = call.crew or desk.crew
    if crew:
        desk.crew = crew
    who = spoken(crew) if crew else "Train calling"
    if call.kind == "repeat":
        return Reply(desk.last or f"{who}, dispatcher. Nothing to repeat, go ahead, over.")
    if call.kind == "unclear":
        if call.crew:
            return Reply(f"{who}, dispatcher. Say again, over.")
        return Reply("Station calling dispatcher, say again, over." if "dispatch" in call.text.lower() else "")
    if call.kind == "call-in":
        return Reply(f"{who}, dispatcher. Go ahead, over.")
    pending = desk.granted.get(crew or "")
    echoes = pending and not desk.read_back.get(crew or "") and not call.place and call.destination == pending.end
    if call.kind == "read-back" or echoes:
        return read_back(call, desk, crew, who)
    place = call.place or desk.position.get(crew or "")
    if not place:
        return Reply(f"{who}, dispatcher. Say your location, over.")
    if crew:
        desk.position[crew] = place
        desk.granted.pop(crew, None)
        if call.destination:
            desk.goal[crew] = call.destination
    goal = call.destination or desk.goal.get(crew or "")
    if goal == place:
        desk.goal.pop(crew or "", None)
        return Reply(f"{who}, dispatcher. Copy, you are at {short(place)}. No further authority. Dispatcher out.")
    path = plan_for(call, place, goal, moves, cp_of)
    if not path:
        if goal:
            return Reply(f"{who}, dispatcher. Unable, no route from {short(place)} to {short(goal)}. Say again, over.")
        ways: list[Direction] = [call.direction] if call.direction else ["east", "west"]
        ends = " or ".join(short(m.end) for d in ways for m in moves(place, d))
        return Reply(f"{who}, dispatcher. Say your destination{', ' + ends if ends else ''}, over.")
    move = path[0]
    busy = [b for b in (*move.blocks, move.end) if occupied(b)]
    if busy:
        return Reply(f"{who}, dispatcher. Hold at {short(place)}, {short(busy[0])} is occupied. Over.")
    other = holder(desk, crew, move)
    if other:
        return Reply(f"{who}, dispatcher. Hold at {short(place)}, track is under authority of {spoken(other)}. Over.")
    commands = tuple(
        f"track/cmd/turnout/{s.system.removeprefix('M2T')} {s.state}"
        for s in move.switches
        if turnout_state.get(s.system) != s.state
    )
    lined = tuple(s.switch for s in move.switches if turnout_state.get(s.system) == s.state)
    if crew:
        desk.granted[crew] = move
        desk.read_back[crew] = False
    route = f"Your route to {short(goal)}: {route_words(path, short)}. " if goal and len(path) > 1 else ""
    text = (
        f"{who}, dispatcher. {route}{cp_phrase(move, cp_of)}. {who}, you are authorized "
        f"{move.direction}bound, {short(move.start)} to {short(move.end)}, on the signal. "
        f"Report clear at {short(move.end)}. Read back, over."
    )
    return Reply(text, commands, lined)
