# Layout fixtures for the solver and the signal twin (2026-11-29)

Status: proposed (owner asked for the plan 2026-11-29 00:30; not started, no date set)
Goal: Cuts small layouts with known answers from existing plans, to test the schematic solver and the signal twin. The plan is written and no work has started; it waits on the owner's go.

Two tools would gain from small layouts with known answers: the `schematic-maps` solver, which times out on its largest sample, and the signal twin, which today can test only HART's own tables. The owner ruled that no new AnyRail files are made: every fixture is cut from plans we already have. It follows [future directions](../../archive/history/wiki/projects/future-directions.md) C (the AnyRail tool) and B (the signal twin).

## What we have

- AnyRail's JMRI export (Layout Editor XML) of its 38 example plans. The plugin draws 37 of them with no hints. D6 ("Heavy Rail", 1,105 switches, about seven times the next largest) times out at 900 s.
- HART's own panel and `tables.xml`, the only layout with tables: turnouts, blocks, sensors, masts and 168 SML pairs.
- The plugin's reader already takes a section filter and height ranges (C, "Do we need to fix the last example?").

## Phase 1: solver benchmarks from the existing exports (about 1–1.5 days)

1. **A size ladder cut from D6.** Connected slices of Heavy Rail at about 100, 250, 500 and 750 switches, by section filter or height range. Solve time against switch count shows whether D6 fails on size alone or on something particular to it.
2. **The 37 plans that draw become the regression set.** Their drawings today are the known-good answers: a solver change must keep each one drawing with no new crossing faults, and the run records each plan's solve time.
3. **Feature cases by lookup.** Find the plans that already hold a double crossover, a wye, a yard ladder or a reversing loop, and cut that section out as a small, fast case.
4. **D6's clean message.** With the ladder's numbers, a plan past the size the solver handles gets "too big to draw as one sheet; split it by section or level" instead of a timeout (C already names this).

Not checked yet: whether every sample's export has section names to cut by (height ranges or a cut by connected track are the fallbacks), and how cleanly the reader takes the open ends a cut leaves. Slice sizes will be rough, not exact.

## Phase 2: twin fixtures (after C's tables generator)

The twin needs tables, not just a panel, so the samples can feed it only once C's stage 1 (`schematic tables`: internal turnouts and sensors, one block per track section, masts at control point ends, SML left to JMRI's discovery) exists. Then the Phase 1 slices become twin fixtures with no new input:

1. Generate tables for the small feature cases and run `make twin` on each: minutes, not an hour.
2. Record each fixture's results as its expected answers, checked by hand once.
3. Use them as the check the owner asked the twin to be: a validation tool for the plugin and for new layouts ([signal-twin.md](../pipelines/signal-twin.md)).

Until then, a twin question on HART runs against the full tables, narrowed with `scenarios.py --only "<source mast>"`. A HART slice (one control point and its neighbours) is possible but fiddly: its blocks, masts and SML would have to be trimmed to match and JMRI left to rediscover the SML.

## Owner time

About 30 minutes in Phase 1 to agree the feature list for the small cases; none in Phase 2 beyond starting it.
