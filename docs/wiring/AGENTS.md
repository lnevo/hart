# Wiring and benchwork (docs/wiring/, docs/benchwork/)

Rules for the LCOS wiring documents and the benchwork records, on top of the root [`AGENTS.md`](../../AGENTS.md). Files and roles: [`README.md`](README.md) here and [`docs/benchwork/README.md`](../benchwork/README.md).

- The inventory workbook is an output. `scripts/write_inventory.py` writes it from the wiring model; nobody edits it by hand ([ADR-039](../../wiki/decisions/ADR-039-data-masters-in-git.md)). Check it with `python3 docs/wiring/scripts/write_inventory.py --check`.
- Digicon ports come from the head rows of `jmri/layouts/hart/data/wiring.csv`. `wiring.csv` changes only through `make wiring-freeze`; `scripts/check_wiring_frozen.py` checks it.
- LCOS follows its own standard (R35): the picking switch picks the head, Normal lights the top head and Reverse the bottom. A node has 8 remote block slots (R36); what is dropped past 8 is R37; signals stay in their switch's zone (R38). `scripts/lcos_standard.py` holds the code, and `factory/audit/tests/test_lcos_standard.py` the tests.
- A node address is an octal radio route, and a zone is an area on any level (R46).
- A switch is named by its switch number, never by its DCC address (R40). A mast keeps its name; a rename is the owner's call (R32).
- Public names follow [ADR-005](../../wiki/decisions/ADR-005-public-equipment-names.md). Never spell out what HART stands for (R4).
- The submitted MRE Electrical SOQ in `docs/ap/electrical/` is the record: it is no longer updated or checked (R49 withdrawn 2026-12-15).
- Benchwork: one STL per colour, authored in mm, checked with `check_stl.py` after each build. A regenerated file keeps its name. A fixture counts as verified in software only until the owner reports a physical test. The helix status file wins over the plan PDF and the handoff; update it in place.
