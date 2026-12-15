# ADR-013 — One car repository

- **Status:** Replaced by [ADR-039](ADR-039-data-masters-in-git.md) (2026-12-15): one master per kind of record covers the car list; the fixed car-number detail stays in the car tool's docs. Was: Accepted. Paths updated 2026-11-09: hart-ops is now `ops/hart-ops/` (ADR-019).
- **Date:** 2026-10-31
- **Deciders:** lnevo

## Context

Operations Pro, STS and hart-ops held different cars and fields, because not every car has been photographed. No defined workflow added a car to all of them. Roster-only cars lived in `OperationsCarRoster.xml`, which was both an input to and an output of the roster build.

## Decision

1. `ops/hart-ops/data/image_metadata.csv` is the one car repository, and holds the whole fleet. A car with no photo has a blank `source_image`.
2. A car starts from a photo or from a set of questions, through `bin/cars`.
3. STS, Operations Pro and any future inventory tool are fed from the repository.
4. `data/car_queue.csv` tracks which new cars still need a card, STS or Operations Pro.
5. An added car keeps a fixed STS id, recorded in `seed/inputs/sts_added_cars.csv`. Roster order sets the other ids, so inserting a car would otherwise renumber the cars after it and break their photos.
6. Publishing adds cars to the Operations Pro roster and never replaces it, so session state survives. ADR-015 moved that roster into the hart repo.

## Consequences

- Counts (2026-11-29): 99 cars in the repository and in the Operations roster on every host, 28 of them with no photo yet and unplaced. STS has 80, without those 28 or HART 1776.
- Differences between the tools are reported by `bin/cars compare`. Resolving them is later work.
- Out-of-service flags reach STS and Operations Pro (ADR-015). Other corrections to existing cars do not yet.
