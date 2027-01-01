# Turnout state SoR (HART Digicon)

Fixes where the Digicon desk gets each turnout's state (feedback versus command) and the close and throw polarity for Switches 33, 37 and 39.

## Rules

1. **Live Digicon state follows FB** for every turnout.
2. Digicon `SELECTEDREPORT` and `ROUTECOMMAND` always share the **same**
   close/throw polarity. Remapping report-only to chase MQTT makes frogs look
   right and **reverses commands**.
3. **33 / 37 / 39 tip SoR (dispatcher):**
   - **33** THROWN = OS Barn (BOTTOM); CLOSED = through OS Switch 31 (LEFT)
   - **37** THROWN = Track K-2 (BOTTOM, default); CLOSED = Track Helix Inner (RIGHT)
   - **39** THROWN = Track K-1 (TOP); CLOSED = Track Helix Outer (RIGHT) — confirmed good
4. If Digicon shows the **wrong direction**, fix **that one switch only** in
   `jmri/layouts/hart/data/switches.csv` (its `closed_id` and `thrown_id`, or
   `cats_inverted`), rewire, reload. See
   [`wiki/pipelines/switch-facts.md`](../../wiki/pipelines/switch-facts.md). Do **not** publish MQTT or command JMRI turnouts to “fix” paint.
5. Agents / `launch_cats.sh` must **not** throw field points.
6. **Appearance → Refresh Screen** = JMRI → Digicon (safe). **Refresh Layout** =
   Digicon → JMRI — never use it during operations, nor to fix boot paint.
7. **Load safety:** CATS is stock, so a turnout report during panel load can kill
   `RREventManager` and freeze occupancy until CATS restarts. Launch does **not** write MQTT.
8. **Initial Refresh is on** in both desks (`<REFRESHTAG />`, from
   `cats/data/generated_desk_header.xml`). About a second after the panel loads, CATS reads every
   device's state from JMRI, so blocks occupied and switches thrown before the load show. Wait 30
   seconds after the load before setting a route.
9. **No boot fill from MQTT retain.** The refresh reads what JMRI knows, and JMRI gets that from live
   LCOS reports. If frogs look wrong later, use **Appearance → Refresh Screen** in Digicon.

## Stock CATS load race

On stock CATS, the session log can show `Uncaught Exception … [RREventManager]`
at `PtsVitalLogic.setSelectedTrack` and occupancy freezes until relaunch.

## Diagnose (read-only)

```bash
python3 jmri/layouts/hart/scripts/diagnose_turnout_states.py --diagnose
```

## Digicon NORMAL (current panel)

| Switch | Digicon close (NORMAL) | Digicon throw | Notes |
|--------|------------------------|---------------|-------|
| 1 | LEFT | BOTTOM (1–5) | continuing = THROWN |
| 5 | BOTTOM (Track East Ext) | RIGHT (OS Scale) | |
| 33 | LEFT (OS Switch 31 ↔ OS East Lead) | BOTTOM (OS Barn) | THROWN = OS Barn |
| 37 | RIGHT (Track Helix Inner) | BOTTOM (Track K-2) | THROWN default = Track K-2 |
| 39 | RIGHT (Track Helix Outer) | TOP (Track K-1) | confirmed good |

At rest 33/37/39 are typically JMRI/MQTT `THROWN` — Digicon throw frog
matches the field. Commands use the same map.

Layout Editor `continuing` is JMRI `Turnout` state, not 1/2 Closed/Thrown:

| XML | Sense | Frog |
|-----|--------|------|
| `2` | CLOSED | Closed = B / through (37/39 → K stubs) |
| `4` | THROWN | Thrown = B / through |
| `1` | UNKNOWN | both legs drawn; LE ignores table state |

39/37/23/35/7 (idents TOL29, TOR36, TO111, TO113, TO117) stay at **2** in the generated panel (`build_layout_le.py`). Do not write `1`. `audit_panel_contracts.py` (`audit_generated_settings`, run by `check.sh` and the deploy audit) fails on any other value; it also pins `blockrouting="yes"` and the disabled aspects of AAR 2-head masts.
