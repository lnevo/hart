from __future__ import annotations

import re

# Old 100-series plant numbers in prose. Never touch Block n-n or M2S*.
_PLANT_PHRASES = (
    ("110/112", "Switch 31/33"),
    ("117/117b", "Switch 7/7b"),
    ("111a/111b", "Switch 23a/23b"),
    ("113a/113b", "Switch 35a/35b"),
    ("117b", "Switch 7b"),
    ("111a", "Switch 23a"),
    ("111b", "Switch 23b"),
    ("113a", "Switch 35a"),
    ("113b", "Switch 35b"),
)
_PLANT_NUMBERS = {
    "100": "Switch 1",
    "101": "Switch 3",
    "102": "Switch 5",
    "103": "Switch 15",
    "104": "Switch 17",
    "105": "Switch 19",
    "106": "Switch 21",
    "107": "Switch 25",
    "108": "Switch 27",
    "109": "Switch 29",
    "110": "Switch 31",
    "111": "Switch 23",
    "112": "Switch 33",
    "113": "Switch 35",
    "114": "Switch 37",
    "115": "Switch 39",
    "116": "Switch 13",
    "117": "Switch 7",
    "118": "Switch 11",
    "119": "Switch 9",
}
_PROTECT_PROSE_RE = re.compile(r"(Block \d+-\d+|M2S\d+|Node:\s*\d+|DCC:\s*\d+)")
_PLANT_NUM_RE = re.compile(r"\b(1(?:0[0-9]|1[0-9]))\b")


def refresh_block_prose(comment: str) -> str:
    """Keep occupancy/stop text; swap leftover OS names and 100-series plants."""
    text = (comment or "").strip()
    if not text:
        return text
    stashed: list[str] = []

    def stash(match: re.Match[str]) -> str:
        stashed.append(match.group(0))
        return f"__HART_PROSE_{len(stashed) - 1}__"

    work = _PROTECT_PROSE_RE.sub(stash, text)
    for old, new in _PLANT_PHRASES:
        work = work.replace(old, new)
    work = _PLANT_NUM_RE.sub(lambda m: _PLANT_NUMBERS.get(m.group(1), m.group(0)), work)
    for index, original in enumerate(stashed):
        work = work.replace(f"__HART_PROSE_{index}__", original)
    return work


BLOCK_COMMENTS = {
    "Track Brick-Plane": "Track Main West between Brick and Plane; occupancy Block 4-6 / M2S405",
    "Track Main West": "Main west of Brick toward East End; occupancy Block 2-1 / M2S200",
    "Track Main East": "Main east of East End; occupancy Block 2-3 / M2S202",
    "Track West Ext": "Track Main West stub west of 111; occupancy Block 1-8 / M2S107",
    "Track East Ext": "Main east of Plane toward Track Barn; occupancy Block 4-7 / M2S406",
    "Track East Lead": "South Yard lead east of 110/112 toward Princess; occupancy Block 1-7 / M2S106; stop",
    "Track K-1": "Princess balloon, Track K-1; occupancy Block 1-1 / M2S100; stop",
    "Track K-2": "Princess balloon, Track K-2; occupancy Block 1-2 / M2S101; stop",
    "OS Switch 1": "Brick CP, Switch 1; occupancy Block 4-2 / M2S401",
    "OS Switch 3": "Brick CP, Switch 3; occupancy Block 4-1 / M2S400",
    "OS Switch 5": "Plane, Switch 5; occupancy Block 4-5 / M2S404",
    "OS Switch 15": "South Yard, Switch 15; occupancy Block 3-2 / M2S301",
    "OS Switch 17": "South Yard, Switch 17; occupancy Block 3-3 / M2S302",
    "OS Switch 19": "South Yard, Switch 19; occupancy Block 3-5 / M2S304",
    "OS Switch 21": "South Yard, Switch 21; occupancy Block 3-7 / M2S306",
    "OS Switch 25": "East End, Switch 25; occupancy Block 12-1 / M2S1200",
    "OS Switch 27": "East End, Switch 27; occupancy Block 12-3 / M2S1202",
    "OS Switch 29": "East End, Switch 29; occupancy Block 12-5 / M2S1204",
    "OS Switch 31": "East End, Switch 31; occupancy Block 12-7 / M2S1206",
    "OS Switch 23a": "East End crossover 111 north/west leg; occupancy Block 12-4 / M2S1203",
    "OS Switch 23b": "East End crossover 111 south/east leg; occupancy Block 12-6 / M2S1205",
    "OS Switch 33": "East End, Switch 33; occupancy Block 12-8 / M2S1207",
    "OS Switch 35a": "Princess crossover 113 south/yard leg; occupancy Block 1-6 / M2S105",
    "OS Switch 35b": "Princess crossover 113 north/main leg; occupancy Block 1-5 / M2S104",
    "OS Switch 37": "Princess, Switch 37; occupancy Block 1-3 / M2S102",
    "OS Switch 39": "Princess, Switch 39; occupancy Block 1-4 / M2S103",
    "OS Switch 13": "Hand-throw west of South Yard 103; occupancy Block 3-1 / M2S300",
    "OS Switch 7": "Track Barn CP crossover north/west leg; occupancy Block 13-3 / M2S1302",
    "OS Switch 7b": "Track Barn CP crossover south/east leg; occupancy Block 13-4 / M2S1303",
    "OS Switch 11": "Hand-throw Engine House lead; occupancy Block 13-2 / M2S1301",
    "OS Switch 9": "Hand-throw Engine House; occupancy Block 13-8 / M2S1307",
    "Track Scale": "Plane diverging lead to Track Barn; occupancy Block 4-8 / M2S407; stop",
    "Track Scale East": "Hidden Track Scale throat (same detector as Track Scale); occupancy Block 4-8 / M2S407; not a station",
    "Track Barn": "Lead 117 to 116; occupancy Block 13-1 / M2S1300; stop",
    "Track S-R": "Run-through east of 103; occupancy Block 2-8 / M2S207",
    "Track S-R West": "Hidden Track S-R throat (same detector as Track S-R); occupancy Block 2-8 / M2S207; not a station",
    "Track East Lead East": "Hidden Track East Lead throat (same detector as Track East Lead); occupancy Block 1-7 / M2S106; not a station",
    "Track K-1 West": "Hidden Track K-1 throat (same detector as Track K-1); occupancy Block 1-1 / M2S100; not a station",
    "Track S-R East": "Hidden Track S-R throat (same detector as Track S-R); occupancy Block 2-8 / M2S207; not a station",
    "Track S-1": "South Yard body; occupancy Block 2-7 / M2S206",
    "Track S-1 West": "Hidden Track S-1 throat (same detector as Track S-1); occupancy Block 2-7 / M2S206; not a station",
    "Track S-1 East": "Hidden Track S-1 throat (same detector as Track S-1); occupancy Block 2-7 / M2S206; not a station",
    "Track S-2": "South Yard body; occupancy Block 2-6 / M2S205",
    "Track S-2 West": "Hidden Track S-2 throat (same detector as Track S-2); occupancy Block 2-6 / M2S205; not a station",
    "Track S-2 East": "Hidden Track S-2 throat (same detector as Track S-2); occupancy Block 2-6 / M2S205; not a station",
    "Track S-3": "South Yard body; occupancy Block 2-5 / M2S204",
    "Track S-3 West": "Hidden Track S-3 throat (same detector as Track S-3); occupancy Block 2-5 / M2S204; not a station",
    "Track S-3 East": "Hidden Track S-3 throat (same detector as Track S-3); occupancy Block 2-5 / M2S204; not a station",
    "Track S-4": "South Yard body; occupancy Block 2-4 / M2S203",
    "Track S-4 West": "Hidden Track S-4 throat (same detector as Track S-4); occupancy Block 2-4 / M2S203; not a station",
    "Track S-4 East": "Hidden Track S-4 throat (same detector as Track S-4); occupancy Block 2-4 / M2S203; not a station",
    "Track W-1": "Brick yard Track W-1; access Switch 3 only; occupancy Block 4-4 / M2S403; stop",
    "Track W-2": "Brick yard Track W-2; access Switch 3 only; occupancy Block 4-3 / M2S402; stop",
    "Track EH-1": "Top house track; occupancy Block 13-7 / M2S1306; stop",
    "Track EH-2": "Middle house track; occupancy Block 13-6 / M2S1305; stop",
    "Track EH-3": "Bottom house track; occupancy Block 13-5 / M2S1304; stop",
    "Track Helix Outer": "Helix track, outer: Switch 39 up to Switch 131A, one block; occupancy Block 31-2 / M2S3101 (main and upper device map); stop",
    "Track Helix Inner": "Helix track, inner: Switch 37 up to Switch 131B, one block; occupancy Block 31-1 / M2S3100 (main and upper device map); stop",
}

BLOCK_COMMENTS = {key: refresh_block_prose(value) for key, value in BLOCK_COMMENTS.items()}

TURNOUT_COMMENTS = {
    "Switch 1": "Brick CP; MQTT M2T408; FB Switch 4-1; rests Thrown",
    "Switch 3": "Brick CP, West Yard access; MQTT M2T409; FB Switch 4-2",
    "Switch 5": "Plane; MQTT M2T410; FB Switch 4-3",
    "Switch 15": "South Yard ladder; MQTT M2T308; FB Switch 3-1; CTC local",
    "Switch 17": "South Yard; MQTT M2T309; FB Switch 3-2; hand-throw",
    "Switch 19": "South Yard; MQTT M2T310; FB Switch 3-3; hand-throw",
    "Switch 21": "South Yard; MQTT M2T311; FB Switch 3-4; hand-throw",
    "Switch 25": "East End; MQTT M2T1208; FB Switch 12-1",
    "Switch 27": "East End; MQTT M2T1209; FB Switch 12-2",
    "Switch 29": "East End; MQTT M2T1210; FB Switch 12-3",
    "Switch 31": "East End ladder; MQTT M2T1211; FB Switch 12-4; CTC local",
    "Switch 23": "East End crossover 111a/111b; MQTT M2T1212; FB Switch 12-5",
    "Switch 33": "East End; MQTT M2T1213; FB Switch 12-6; rests Thrown",
    "Switch 35": "Princess crossover 113a/113b; MQTT M2T108; FB Switch 1-1",
    "Switch 37": "Princess; MQTT M2T109; FB Switch 1-2",
    "Switch 39": "Princess; MQTT M2T110; FB Switch 1-3",
    "Switch 13": "Hand-throw west of South Yard; MQTT M2T411; CTC local",
    "Switch 7": "Track Barn CP crossover 117/117b; MQTT M2T1308; field hand-throw",
    "Switch 11": "Hand-throw Engine House lead; MQTT M2T1309",
    "Switch 9": "Hand-throw Engine House; MQTT M2T1310",
}

TURNOUT_COMMENTS = {key: refresh_block_prose(value.replace("OS ", "Track ")) for key, value in TURNOUT_COMMENTS.items()}

OCC_SENSOR = {
    "Block 1-1": "Occupancy Track K-1 (and hidden Track K-1 West throat); MQTT M2S100",
    "Block 1-2": "Occupancy Track K-2; MQTT M2S101",
    "Block 1-3": "Occupancy OS Switch 37; MQTT M2S102",
    "Block 1-4": "Occupancy OS Switch 39; MQTT M2S103",
    "Block 1-5": "Occupancy OS Switch 35b; MQTT M2S104",
    "Block 1-6": "Occupancy OS Switch 35a; MQTT M2S105",
    "Block 1-7": "Occupancy Track East Lead (and hidden Track East Lead East throat); MQTT M2S106",
    "Block 1-8": "Occupancy Track West Ext; MQTT M2S107",
    "Block 2-1": "Occupancy Track Main West; MQTT M2S200",
    "Block 2-3": "Occupancy Track Main East; MQTT M2S202",
    "Block 2-4": "Occupancy Track S-4 (and hidden Track S-4 West/East throats); MQTT M2S203",
    "Block 2-5": "Occupancy Track S-3 (and hidden Track S-3 West/East throats); MQTT M2S204",
    "Block 2-6": "Occupancy Track S-2 (and hidden Track S-2 West/East throats); MQTT M2S205",
    "Block 2-7": "Occupancy Track S-1 (and hidden Track S-1 West/East throats); MQTT M2S206",
    "Block 2-8": "Occupancy Track S-R (and hidden Track S-R West/East throats); MQTT M2S207",
    "Block 3-1": "Occupancy OS Switch 13; MQTT M2S300",
    "Block 3-2": "Occupancy OS Switch 15; MQTT M2S301",
    "Block 3-3": "Occupancy OS Switch 17; MQTT M2S302",
    "Block 3-5": "Occupancy OS Switch 19; MQTT M2S304",
    "Block 3-7": "Occupancy OS Switch 21; MQTT M2S306",
    "Block 4-1": "Occupancy OS Switch 3; MQTT M2S400",
    "Block 4-2": "Occupancy OS Switch 1; MQTT M2S401",
    "Block 4-3": "Occupancy Track W-2; MQTT M2S402",
    "Block 4-4": "Occupancy Track W-1; MQTT M2S403",
    "Block 4-5": "Occupancy OS Switch 5; MQTT M2S404",
    "Block 4-6": "Occupancy Track Brick-Plane; MQTT M2S405",
    "Block 4-7": "Occupancy Track East Ext; MQTT M2S406",
    "Block 4-8": "Occupancy Track Scale (and hidden Track Scale East throat); MQTT M2S407",
    "Block 12-1": "Occupancy OS Switch 25; MQTT M2S1200",
    "Block 12-3": "Occupancy OS Switch 27; MQTT M2S1202",
    "Block 12-4": "Occupancy OS Switch 23a; MQTT M2S1203",
    "Block 12-5": "Occupancy OS Switch 29; MQTT M2S1204",
    "Block 12-6": "Occupancy OS Switch 23b; MQTT M2S1205",
    "Block 12-7": "Occupancy OS Switch 31; MQTT M2S1206",
    "Block 12-8": "Occupancy OS Switch 33; MQTT M2S1207",
    "Block 13-1": "Occupancy Track Barn; MQTT M2S1300",
    "Block 13-2": "Occupancy OS Switch 11; MQTT M2S1301",
    "Block 13-3": "Occupancy OS Switch 7; MQTT M2S1302",
    "Block 13-4": "Occupancy OS Switch 7b; MQTT M2S1303",
    "Block 13-5": "Occupancy Track EH-3; MQTT M2S1304",
    "Block 13-6": "Occupancy Track EH-2; MQTT M2S1305",
    "Block 13-7": "Occupancy Track EH-1; MQTT M2S1306",
    "Block 13-8": "Occupancy OS Switch 9; MQTT M2S1307",
}
