# Mast names and the lever plan

Every signal mast name held to the US&S lever plan: even levers, the switch number plus one, L west and R east, route letters A, B, ... only when a lever lists two or more masts. Intermediates are named by milepost and stand outside the lever plan. A hidden mast is a virtual bumper mast at a buffer stop, with no real signal or lever; the owner ruled on 2026-11-29 that hidden bumper masts are renamed outside the lever plan once a scheme is picked (`docs/jmri/bumper-mast-names-proposal.md`). A retired mast has no direction, switch or lever left, so only its name shape and even number are checked, and that no live mast uses its name.

Levers that list three or more masts: 120R (real: Mast 120RA, Mast 120RB; hidden bumper: Mast 120RC).

Written by `python3 -m hartlib.level_masts` from the device master and `retired_virtual_masts.csv`; `python3 -m hartlib.devices check` fails on a break. The rules are in `hartlib/level_masts.py` (ADR-005, ADR-024). Masts keep their names: a rename is the owner's call.

No mast breaks a rule: 98 masts and 19 retired masts checked. `python3 -m hartlib.devices check` fails on a break, so this holds while that check passes.
