# Pipelines

One page per **source → generated artifact** flow, plus the tools and references beside them. The index follows the presets in [`factory/pipeline/map/presets.toml`](../../factory/pipeline/map/presets.toml), the single record of a pipeline: each preset has a page and each page a preset (`build_pipeline_map.py --check`). Pipelines are cited by name. Runtime desks (PanelPro, CATS, USS, MQTT broker) and host deploy (`sync_hart_package.sh`) are not pipelines.

NextTrain / Google Sheets is **not** on this list (abandoned for hart).

A generated file that only tools, CI or the website build read is a view: it is built where it is used and not committed ([ADR-036](../decisions/ADR-036-generated-views-not-committed.md)). The pipeline map pages are the first (`make site-data` to look at them). Outputs that hosts load (`tables.xml`, panels) and files people or agents read by path stay committed.

## Showcases

| Name | Kind | Status | Page |
|------|------|--------|------|
| Track plan to dispatcher's desk | pipeline | Live | [cats-panels.md](cats-panels.md) |
| An operating session, saved | pipeline | Live (`external/sts-docker-data`) | [sts.md](sts.md) |
| Car photo to car card | pipeline | Live (hart-ops, ADR-010) | [car-workflow.md](car-workflow.md) |
| Speed matching | pipeline | Live; two leftovers | [speed-matching.md](speed-matching.md) |
| Signals proven in a twin | pipeline | Manual (`make twin`) | [signal-twin.md](signal-twin.md) |
| Live signal bus | pipeline | Live (other repo) | [lcos-firmware.md](lcos-firmware.md) |
| Crew sheets to the website | pipeline | Live | [crew-to-website.md](crew-to-website.md) |
| The factory watching itself | pipeline | Live | [factory-status.md](factory-status.md) |

## Layout

| Name | Kind | Status | Page |
|------|------|--------|------|
| Track plan to JMRI tables | pipeline | Live | [schematic-panels.md](schematic-panels.md) |
| Schematic | pipeline | Live | [schematic-panels.md](schematic-panels.md) |
| Wiring | pipeline | Live | [wiring-docs.md](wiring-docs.md) |

## Other pipelines

| Name | Kind | Status | Page |
|------|------|--------|------|
| Public names and comments | pipeline | Live | [public-names.md](public-names.md) |
| Digicon signal beans | pipeline | Live | [digicon-signal-beans.md](digicon-signal-beans.md) |
| Native SML | pipeline | SML live; NX parked | [native-sml.md](native-sml.md) |
| Car workflow | pipeline | Live | [car-workflow.md](car-workflow.md) |
| Intake stages (cars and locos) | pipeline | Built, untested on a real batch | [intake-stages.md](intake-stages.md) |
| Waybills | pipeline | Live (hart-ops, ADR-010) | [waybills.md](waybills.md) |
| Ops publications | pipeline | Live (`docs/ops`, ADR-010) | [ops-publications.md](ops-publications.md) |
| USS CTC machine | pipeline | Parked | [uss-ctc.md](../../archive/code/parked/uss-ctc.md) |
| Dispatcher System graph | pipeline | Parked | [dispatcher-system.md](../../archive/code/parked/dispatcher-system.md) |

## Tools and references

| Name | Kind | Status | Page |
|------|------|--------|------|
| MQTT mimic | tool | Live | [mqtt-mimic.md](mqtt-mimic.md) |
| Switch facts (feeds the CATS panels and the USS CTC machine) | reference | Live | [switch-facts.md](switch-facts.md) |
| Agent docs | reference | Live | [AGENTS.md](../../AGENTS.md) |

## Retired

The AnyRail panel ([page](../../archive/history/wiki/pipelines/jmri-anyrail.md), replaced by Track plan to JMRI tables, 2026-11-17) and industry routing ([page](../../archive/history/wiki/pipelines/industry-routing.md), 2026-11-25, owner). The website is built from `www/` ([`www/README.md`](../../www/README.md)).

**Do not** encode one-off table deletes into immortal leftover lists. That is a review of Public names and comments, not a pipeline of its own.
