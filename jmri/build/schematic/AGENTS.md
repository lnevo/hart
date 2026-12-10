# Schematic and panel builders

Rules for `jmri/build/schematic/`, on top of the root [`AGENTS.md`](../../../AGENTS.md). Background and the owner's words: [`docs/agent/folder-rules-background.md`](../../../docs/agent/folder-rules-background.md).

- Geometry **1:1**; new track is **Mainline → Yes**. `make panels CHECK=1` before a commit; outputs stay byte-identical unless the task changes them. Approval fingerprints: the `panel-approval` skill. Code here gets `/code-review high`.
- Approved track geometry is frozen during label work (R39): change no coordinate, and never stretch the layout to fit a label.
- Label placement is free: take the first clean candidate spot with a hard no-overlap check; do not ask for a side.
- Main and upper are yours to decide. Only staging must match exactly. Record the strategy in the PR. A main or upper fingerprint change needs the owner's approval.
- Physical distances feed speed profiling and plans. The approved schematic stays the end product. Change `cm_from_first` only with a regenerate-and-compare, and commit no redrawn schematic the owner has not seen.
- A switch is named by its switch number, never by its DCC address (R40). A DCC twin's name follows the switch number and its address is the `dcc` column: "DCC Switch 101" has address 120 (`MTT120`); address 101 is staging Switch 3. Give both.
