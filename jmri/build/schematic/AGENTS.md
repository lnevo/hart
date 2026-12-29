# Schematic and panel builders

Rules for `jmri/build/schematic/`, on top of the root [`AGENTS.md`](../../../AGENTS.md). Background and the owner's words: [`docs/agent/folder-rules-background.md`](../../../docs/agent/folder-rules-background.md).

- Geometry **1:1**; new track is **Mainline → Yes**. `make panels CHECK=1` before a commit. Byte-identical output is the acceptance of a refactor lane that intends the same look, not a rule on the plugin; a look change goes through fingerprint approval, and a wrong result is fixed in the plugin's inputs. Approval fingerprints: the `panel-approval` skill. Code here gets `/code-review high`.
- Approved track geometry is frozen during label work: change no coordinate, and never stretch the layout to fit a label.
- Main and upper are yours to decide. Only the lower level must match exactly. Placements are your call within the overlaps already approved with the schematic (R21); a change to the track plan or the general layout goes to the owner.
- For LCOS main and upper choices (signalling rules, detectors, mast moves, node counts, caps) the advisor agent picks and the agents adopt the pick, recorded on the project page as "advisor's pick". The owner judges by looking at the built sheets afterwards. Only changes to reviewed lower level heads, field work and live deploys go to the owner.
- A switch is named by its switch number, never by its DCC address. A DCC twin's name follows the switch number and its address is the `dcc` column: "DCC Switch 101" has address 120 (`MTT120`); address 101 is lower level Switch 3. Give both.
