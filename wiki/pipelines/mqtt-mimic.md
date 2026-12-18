# MQTT mimic QA (CATS + JMRI)

Cross-cutting Digicon signal beans, CATS Digicon panels and LCOS firmware: LCOS Digicon aspect QA without the physical layout.

## Live paths

| Path | Role |
|------|------|
| `jmri/resources/jmri-web/mimic/index.html` | Mimic page on the Pi, served by JMRI at `http://RPi-JMRI.local:12080/web/mimic/`; reads state over the JMRI JSON WebSocket |
| `jmri/resources/jmri-web/mimic/mimic.css`, `mimic_view.js` | Markup, style and `render()` shared by both mimic pages; each page keeps only its transport. The Mac server serves them at `/mimic.css` and `/mimic_view.js` |
| `jmri/layouts/hart/scripts/mimic_relay.py` | Pi Start Up script: publishes the page's clicks (memory `IMHART_MIMIC`) as retained `track/sensor` / `track/turnout`, never `track/cmd` |
| `tools/mqtt-mimic/build_mimic_web.py` | Deploy step: writes the page's `mimic_layout.json` from the same sources as the Mac mimic |
| `tools/mqtt-mimic/lcos_mqtt_mimic.py` | Mac mimic (own web server on 127.0.0.1:8765); reads the device master (`devices_field.csv` + `devices_generated.csv`, through `hartlib.layout.devices`). Its launch agent `com.hart.mqtt-mimic` is disabled since 2026-11-11 |
| `jmri/scripts/signal_coordinator.py` | JMRI jython publisher |
| `LCOS_ESP32_MQTT_Client/serial_to_mqtt.py` | Host serial ↔ MQTT bridge (Pi, `lcos-bridge` service) |

## Levels

The JMRI page has Staging, Main and Upper tabs. Staging is the LCOS plant: clicks go through `mimic_relay.py` as MQTT feedback. Main and upper run on virtual JMRI devices (`hartlib.layout.level_devices`), listed from the main and upper rows of the device master and grouped by control point or region; their clicks post the turnout or sensor state to JMRI over the JSON WebSocket, only for names with the `IT:HART:C3:` or `IS:HART:C3:B:` prefix, and nothing reaches MQTT. The Mac mimic talks only MQTT, so it shows staging alone.

## Behavior

- **Live roster:** non-empty `track/signalmast/<packed>` from LCOS — not static allow-lists.
- **Topics:** `track/signalhead/<packed>` (SET), `track/signalmast/<packed>` (field status).
- **Packed ID:** deploy `IH*` digits, the same as the IH number of the head in `wiring.csv` (`hartlib.layout.wiring.digicon_rows`, `check_wiring_crosswalk.py`).
- **Bridge:** runs on the Pi as the `lcos-bridge` systemd service (`~/lcos-bridge/bridge status|log|restart`). Never start a second bridge beside it.

## Broker setting

The Mac tools (`tools/mqtt/`, `tools/mqtt-mimic/`, `diagnose_turnout_states.py`) read the broker and JMRI address through `tools/hartlib/src/hartlib/control/hosts.py`. Set `HART_MQTT_BROKER`, `HART_MQTT_PORT` and `HART_JMRI_JSON` in the environment or in `tools/env/hart.env`; the default is the Pi, from `tools/env/defaults.env`. The older `MQTT_HOST` and `JMRI_JSON` still work, and the environment beats `hart.env`.

## Run

```bash
# JMRI PanelPro with signal_coordinator active
python3 tools/mqtt-mimic/lcos_mqtt_mimic.py --help
ssh pi@rpi-jmri.local '~/lcos-bridge/bridge status'   # the bridge runs on the Pi
```

## Bridge smoke test

Run this by hand after a bridge or firmware change.

1. Subscribe to `track/signalmast/#` on broker `HART_MQTT_BROKER` (the Pi).
2. After the bridge connects, confirm non-empty retained mast topics for live heads.
3. A SET on `track/signalhead/<packed>` must be gated when the mast topic is absent.

### Native SML QA

`python3 tools/mqtt-mimic/qa/run_native_sml_qa.py` drives retained MQTT states and checks mast aspects through JMRI JSON. It covers the masts in its `LIVE_MASTS` list. It never publishes `track/cmd/*`, and it captures the retained baseline and restores it. Run it by hand with no operating session in progress. Each run writes `native_sml_qa_notes.md` and the baseline next to the script; both are gitignored run output.

### Mimic relay memory

The memory `IMHART_MIMIC` ("Mimic relay") is stored in `jmri/layouts/hart/output/tables.xml` (since 2026-11-12), so it loads with the tables. `jmri/layouts/hart/scripts/mimic_relay.py` creates it at Start Up only if it is missing, and logs when it does. After a PanelPro Store on the Pi, the next `make tables-pull` diff may show it holding a short "ack <n>" value. That is expected and fine to commit.

### Retained fakes after a Pi page session (cleared by hand)

The Pi page publishes retained `track/sensor/<n>` and `track/turnout/<n>` for a session's clicks, and nothing clears them (owner pick Q3, 2026-12-18: no auto-clear). Before the holder releases the Yardmaster flag, and only while the layout is not operating, the holder clears each topic it clicked with an empty retained message to the broker (`HART_MQTT_BROKER`) on that same `track/sensor/<n>` or `track/turnout/<n>` topic. Never a command topic, and never `track/sensor/1567`, the real link lamp. The owner, or the agent holder with the owner's word that the layout is off, runs it; an idle agent does not. The Mac mimic clears its own topics when it releases.

### Broker cleanup

The one-shot retain clear for stale `track/signalhead/*` and `track/signalmast/*` (keeping 432 and 433) has been done by hand. Do not encode it in a permanent script.

## Related pipelines

- [Digicon signal beans](digicon-signal-beans.md)
- [CATS Masters](cats-panels.md)
- [LCOS firmware](lcos-firmware.md)
