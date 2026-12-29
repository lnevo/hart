# MQTT sensors are status-only

HART never commands field sensors over MQTT. Field command topics (`track/cmd/...`) are never published directly; turnouts and signals are commanded only by the Yardmaster, through JMRI (R74 in `wiki/rulings.toml`). A signal test the owner granted sends to one `track/signalhead/<packed>` topic (`tools/mqtt/signal_debug.py`, the [operating-flag skill](../../.claude/skills/operating-flag/SKILL.md)).

The one exception for sensors is the sensor mimic (`tools/mqtt-mimic`), which publishes `track/sensor` and `track/turnout` status as LCOS would: only for an agent Yardmaster after the owner confirms the layout is off (normally the LCOS nodes and the command station powered down), and it clears its retained sensor messages before the flag is released (R74, point 5).

| Topic | Role |
|-------|------|
| `track/sensor/{addr}` | **Status** (ACTIVE / INACTIVE), often retained — field → JMRI |
| `track/cmd/sensor/{addr}` | **Forbidden** on the field |
| `_discard/cmd/sensor/{addr}` | **Retired sink** — no longer set anywhere; clear retain if it reappears |
| bare `{addr}` at broker root | **Bug artifact** — empty JMRI send template published here |

## JMRI

- Option **11.5** (receive): `track/sensor/{0}`
- Option **11.3** (send): JMRI stock, `track/sensor/{0}` (owner, 2026-11-24). The Mac was the only host with the old `_discard/cmd/sensor/{0}` sink; it went back to stock because no current reason for it was found. If a case turns up that needs a non-stock send topic, record the reason here.
- Publishes to this sink never reach the field.
- Never `setKnownState` for MQTT sensors from scripts.

Turnouts still use `track/cmd/turnout/{0}` and `track/turnout/{0}`.

## Cleanup (manual / rare)

Do **not** put cleanup on `launch_cats.sh`. Launch must not publish, clear, or probe MQTT.

```bash
make mqtt-clean    # lists the junk; make mqtt-clean ARGS="--clear" clears it (tools/mqtt/clear_mqtt_cmd_sensor_retain.py)
make mqtt-watch    # python3 tools/mqtt/watch_discard.py: read-only, Ctrl-C stops
```

`mqtt-clean ARGS="--clear"` clears (without ARGS it only lists) `track/cmd/sensor/#`, bare numeric ACTIVE/INACTIVE roots, leftover `_discard/cmd/sensor/#`, legacy `track/signalhead/IH*` leaves and `track/sensor/<non-digit>` topics. It leaves numeric `track/sensor/{addr}` and `track/turnout/{addr}` status retain alone. The hooks block it for subagents and while the Yardmaster flag is set.

`mqtt-watch` prints each `_discard` message with its time, marked `stored` (already on the broker when the watch started) or `NEW` (written while watching). Run it while testing CATS, PanelPro or the mimic to see which action writes them (owner, 2026-11-21). No startup or deploy wrote any on 2026-11-21; the writer is still unknown. Since 2026-11-24 nothing should write new `_discard` topics; a new one means a profile still has the old 11.3 value.
