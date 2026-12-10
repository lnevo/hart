# The platform: seven domains

The repo holds seven domains ([ADR-044](decisions/ADR-044-platform-domains.md)). The manifest is [`tools/pipeline/map/domains.toml`](../tools/pipeline/map/domains.toml): it maps every tracked path to one domain and lists the files each domain publishes. Where this page and the manifest differ, the manifest is right. `python3 tools/pipeline/domains.py` prints the paths per domain and every problem; `tools/audit/tests/test_domains.py` fails when a tracked path is in no domain or in two.

| Domain (manifest id) | Home today | Publishes | May use |
|---|---|---|---|
| Core (`core`) | `tools/hartlib`, `tools/env` | the `hartlib` library, the environment settings | nothing of HART |
| Layout (`layout`) | `jmri/`, `cats/`, `tools/schematic`, `tools/signal_twin`, and `tools/cats` (the CATS download, gitignored) | `tables.xml`, the CATS panels, the device and switch masters, the signal head plan, the schematic data other domains read | Core |
| Control (`hosts`) | `tools/hosts`, `tools/mqtt`, `tools/mqtt-mimic`, `external/lcos-bridge`, `docs/hosts` | the deploy package and stamp; `tools/hosts/live_paths.txt`, `tools/hosts/deploy/common.sh` | Core; Layout's published files |
| Operations (`ops`) | `ops/`, `docs/ops`, `external/sts-*`, `external/crew-call`, `external/jmri-cs105-roster-sync`, the one-release wrappers at its scripts' old `tools/ops` paths | the car, loco, crew and industry masters, STS data, publications, station maps | Core; Layout's published files |
| Wiring and docs (`wiring`) | the `docs/` folders the manifest lists (`ap`, `benchwork`, `ctc`, `data`, `jmri`, `parked`, `wiring`), `docs/wiring/scripts` | `docs/wiring`, `docs/benchwork`, the speed matching profiles | Core; Layout's published files |
| Site (`website`) | `www/`, `docs/website`, `tools/promo`, `tools/ctc_history` | the public website; `www/data/briefing.json` | any domain's published files; nothing imports from it |
| Factory (`agents`) | `tools/agent`, `tools/ci`, `tools/audit`, `tools/pipeline`, `tools/status`, the map and session scripts in `tools/ops`, `.claude/`, `.cursor/`, `.github/`, `wiki/`, `docs/agent`, `docs/report-cards`, `docs/pipeline-map`, the root files | checks, the PR flow, dashboards | Core; its checks and tests may read anything (`free_reads`); no product code imports it |

`archive/` belongs to no domain (`no_domain` in the manifest): nothing in it runs.

The manifest is also the pipeline map's lane list. The `extras` lane keeps its boxes on the map and owns no paths. Core has `lane = false`, so the map draws no lane for it.

A domain reads another's file only when the owner lists it under `publishes`. That is the target: reads that cross domains today without a `publishes` entry (for example `www/scripts/portal_search_index.py` importing `ops/hart-ops/card_pipeline`) go in the boundary check's starting list (lane W2), which may only shrink. A new dependency between domains is a new `publishes` entry, which shows up in review. A domain's optional `free_reads` globs name its own files that may name any repo path without a crossing: only Factory has them, for its checks and tests (`tools/audit`, `tools/ci`, test files); Factory's acting tools (`tools/agent`, `tools/ops`, `tools/pipeline`, `tools/status`, the hooks) are judged like any other domain's files. A row added to the starting list passes only when it is a renamed file's row or a reach the base commit's copy of the file already made that only this PR's change to `domains.toml` turned into a crossing. Every tracked path is in exactly one domain, so a new top-level folder, or a new folder under `docs/`, needs a line in a domain's `paths`. The plan for moving the scattered pieces into their homes is [platform-modularity](projects/platform-modularity.md).
