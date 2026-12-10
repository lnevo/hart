# JMRI in this repo

Rules for `jmri/`, on top of the root [`AGENTS.md`](../AGENTS.md). Detail: [`docs/agent/folder-rules-background.md`](../docs/agent/folder-rules-background.md).

- New JMRI track: **Mainline → Yes**. Geometry **1:1**.
- PanelPro owns `tables.xml`. Never store JMRI tables from a CATS session. A Store made on a host comes back through the [`tables-pull` skill](../.claude/skills/tables-pull/SKILL.md).
- Jython scripts never import `hartlib`.
- CPython code under `jmri/` (the generators in `jmri/build/`, the checks in `jmri/layouts/hart/scripts/`) follows [`tools/AGENTS.md`](../tools/AGENTS.md) and may import `hartlib`.
- Parked features live in `jmri/layouts/hart/parked/`. Do not list or fix them; see [`docs/parked/UNPARK.md`](../docs/parked/UNPARK.md).
- Launch or "fix paint" scripts never command field turnouts or publish `track/cmd`.
- The LCOS bridge (`serial_to_mqtt`) runs on the Pi as the `lcos-bridge` systemd service (`./bridge start|stop|status|log`). Never leave it stopped or start a second one; a lab test that stops it for the Nano's port starts it again before the turn ends.
- Signal Mast Logic comes from stock JMRI discovery (R30). Build no SML prediction tool; raise a disagreement only when the owner finds one. Staging masts are virtual, so take their discovered pairs and ask nothing.
- `jmri/layouts/hart/operations/Operations.xml` is the master. Keep `mainMenu` and `closeOnSave` on `<settings>` true: a false reverts the owner's choice on each deploy.
