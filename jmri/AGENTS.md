# JMRI in this repo

Rules for `jmri/`, on top of the root [`AGENTS.md`](../AGENTS.md). Detail: [`docs/agent/folder-rules-background.md`](../docs/agent/folder-rules-background.md).

- New JMRI track and panel geometry: [`jmri/build/schematic/AGENTS.md`](build/schematic/AGENTS.md).
- No JMRI tables are stored from a CATS session (R12). A Store made on a host comes back through the [`tables-pull` skill](../.claude/skills/tables-pull/SKILL.md).
- CPython code under `jmri/` (the generators in `jmri/build/`, the checks in `jmri/layouts/hart/scripts/`) follows [`tools/AGENTS.md`](../tools/AGENTS.md).
- Jython scripts never import `hartlib`.
- Parked features: data in `jmri/layouts/hart/parked/`, scripts in `archive/code/parked/`; see [`docs/parked/UNPARK.md`](../docs/parked/UNPARK.md).
- Only the Yardmaster commands the layout, through JMRI, for its named task (R74), for example the AI dispatcher or a speed-matching job. The one act that is not through JMRI is a signal test the owner granted (`tools/mqtt/signal_debug.py`, the [`operating-flag` skill](../.claude/skills/operating-flag/SKILL.md)). Launch, paint and fix scripts, tests, CI, builds and deploys never command field turnouts or publish to `track/cmd` or a signal topic.
- The LCOS bridge (`serial_to_mqtt`) runs on the Pi as the `lcos-bridge` systemd service (`./bridge start|stop|status|log`). One bridge only (R12); a lab test that stops it for the Nano's port starts it again before the turn ends.
- Signal Mast Logic comes from stock JMRI discovery (R10). Build no SML prediction tool; raise a disagreement only when the owner finds one. Staging masts are virtual, so take their discovered pairs and ask nothing.
