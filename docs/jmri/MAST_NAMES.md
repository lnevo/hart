# Mast names and the lever plan

Every signal mast name held to the US&S lever plan: even levers, the switch number plus one, L west and R east, route letters A, B, ... only when a lever lists two or more masts. Intermediates are named by milepost and stand outside the lever plan. A hidden mast is a virtual bumper mast at a buffer stop, with no real signal or lever, named Bumper and the track it ends (Bumper W-1), outside the lever plan (owner ruling 47, 2026-11-29; ADR-024). A retired mast has no direction, switch or lever left, so only its name shape and even number are checked, and that no live mast uses its name.

No lever lists more than two masts.

Written by `python3 -m hartlib.layout.level_masts` from the device master and `retired_virtual_masts.csv`; `python3 -m hartlib.layout.devices check` fails on a break. The rules are in `hartlib/layout/level_masts.py` (ADR-005, ADR-024). Masts keep their names: a rename is the owner's call.

No mast breaks a rule: 98 masts and 19 retired masts checked. `python3 -m hartlib.layout.devices check` fails on a break, so this holds while that check passes.
