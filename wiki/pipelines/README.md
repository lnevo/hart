# HART pipelines

One page per **source → generated artifact** flow. Runtime desks (PanelPro, CATS, USS, MQTT broker) and host deploy (`sync_hart_package.sh`) are not pipelines.

NextTrain / Google Sheets is **not** on this list (abandoned for hart).

A generated file that only tools, CI or the website build read is a view: it is built where it is used and not committed ([ADR-036](../decisions/ADR-036-generated-views-not-committed.md)). The pipeline map pages are the first (`make map` to look at them). Outputs that hosts load (`tables.xml`, panels) and files people or agents read by path stay committed.

| # | Pipeline | Status | Guide |
|---|----------|--------|-------|
| 1 | JMRI AnyRail panel | Retired (scripts in `archive/code/jmri-scripts/`) | [jmri-anyrail.md](jmri-anyrail.md) |
| 2 | Public names + comments | Live | [public-names.md](public-names.md) |
| 3 | Digicon signal beans | Live | [digicon-signal-beans.md](digicon-signal-beans.md) |
| 4 | Native SML + NX | SML live; NX parked | [native-sml.md](native-sml.md) |
| 5 | CATS Digicon panels | Live | [cats-panels.md](cats-panels.md) |
| 6 | USS CTC machine | Parked | [uss-ctc.md](uss-ctc.md) |
| — | Switch facts (feeds 5 and 6) | Live | [switch-facts.md](switch-facts.md) |
| 7 | Dispatcher System graph | Parked | [dispatcher-system.md](dispatcher-system.md) |
| — | Car workflow | Live | [car-workflow.md](car-workflow.md) |
| — | Intake stages (cars and locos) | Built, untested on a real batch | [intake-stages.md](intake-stages.md) |
| 8 | Wiring documentation | Live | [wiring-docs.md](wiring-docs.md) |
| 9 | LCOS Nano firmware | Live (other repo) | [lcos-firmware.md](lcos-firmware.md) |
| 11 | Speed matching | Parked | [speed-matching.md](speed-matching.md) |
| 12 | Car cards | Live (hart-ops, ADR-010) | [car-cards.md](car-cards.md) |
| 13 | Waybills | Live (hart-ops, ADR-010) | [waybills.md](waybills.md) |
| 14 | STS | Live (`external/sts-docker-data`) | [sts.md](sts.md) |
| 15 | Ops publications | Live (`docs/ops`, ADR-010) | [ops-publications.md](ops-publications.md) |
| 16 | Industry routing | Retired 2026-11-25 (legacy; owner) | [archive](../../archive/history/wiki/pipelines/industry-routing.md) |
| 17 | Website | Live | [`www/README.md`](../../www/README.md) |
| 18 | MQTT mimic | Tool | [mqtt-mimic.md](mqtt-mimic.md) |
| 19 | Panels from the schematic | Live | [schematic-panels.md](schematic-panels.md) |
| 20 | Signal twin (SML checked in a twin JMRI) | Tool, manual (`make twin`) | [signal-twin.md](signal-twin.md) |

**Do not** encode one-off table deletes into immortal leftover lists (`cleanup_uss_ctc_leftovers.py` and friends). That is a review of pipeline 2, not a pipeline of its own.
