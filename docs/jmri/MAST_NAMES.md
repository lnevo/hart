# Mast names and the lever plan

Every signal mast name held to the US&S lever plan: even levers, the switch number plus one, L west and R east, route letters A, B, ... only when a lever lists two or more masts (Lever 120R lists three: 120RA, 120RB and the hidden 120RC). Intermediates are named by milepost and stand outside the lever plan. A retired mast has no direction, switch or lever left, so only its name shape and even number are checked.

Written by `python3 -m hartlib.level_masts` from the device master and `retired_virtual_masts.csv`; `python3 -m hartlib.devices check` fails on a break. The rules are in `hartlib/level_masts.py` (ADR-005, ADR-024). Masts keep their names: a rename is the owner's call.

No mast breaks a rule. `python3 -m hartlib.devices check` fails on a break, so this holds while that check passes; it prints how many masts it checked.
