# ADR-002 — Public naming contract (CP / OS / tracks)

- **Status:** Replaced by [ADR-005](ADR-005-public-equipment-names.md) (2026-12-15): it amended this record's naming patterns and replaced them. Was: Accepted (amended 2026-08-20 by [ADR-005](ADR-005-public-equipment-names.md))
- **Date:** 2026-08-07
- **Deciders:** lnevo

## Context

The panel mixes `Switch 10x`, MQTT system names, geography, and station labels. Dispatcher feedback: one public language; equipment IDs stay secondary.

## Decision

### Label hierarchy (visible)

1. **Area** — Neville Island, West Yard, South Yard, Industries, directions  
2. **Control point** — Brick, Plane, Barn, East End, Princess
3. **Track** — Main West, Main East, S-1…S-5, Scale / Barn / East Lead
4. **Equipment** — DCC / switch numbers (100–119) as small labels only  

### Block user names (public)

| Role | Pattern | Example |
|------|---------|---------|
| Switch / plant OS | `OS Switch <n>` | `OS Switch 1` (occupancy `BS Switch 1`) |
| Crossover leg | `OS Switch <n><a\|b>` | `OS Switch 23a` |
| Main track limit | `<Track> <CP west>–<CP east>` where helpful | `Main East Brick–East End` |
| Yard body | plate | `W-1`, `S-3`, `EH-1` |
| Interchange | Geographic name | `McKees Rocks`, `McKeesport`, `PIR` deferred |

Switch / MQTT / DCC IDs remain in turnout table comments and mapping CSVs — not as the only block name.

### Control point → switches (phase 2)

| CP | Switches |
|----|----------|
| Brick | 100, 101 |
| Plane | 102 |
| **Barn** | 117, 117b |
| South Yard | 103, 104, 105, 106 |
| East End | 107, 108, 109, 110, 111a, 111b, 112 |
| Princess | 113a, 113b, 114, 115 |

Source of truth for this pass: `jmri/layouts/hart/data/public_name_map.csv` (retired 2026-11-20, ADR-029; now the device master, `hartlib.devices`) (ADR-005). `block_display_names.csv` is a live-name index (not the apply script).

## Consequences

- Phase 2 renames layoutblock / block userNames via CSV + bootstrap/apply script.
- Signal work (later) names masts from CP + direction + track.
- NextTrain (later) must use the same public names.

## Alternatives considered

- Keep `Switch 100` as public block names — rejected for dispatcher readability.
- Aggregate one block per CP OS — deferred; keep per-switch OS for detection purity.
