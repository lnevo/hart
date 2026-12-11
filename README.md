# HART

The Neville Island model railroad. This repo builds and runs it as seven domains ([ADR-044](wiki/decisions/ADR-044-platform-domains.md), [`wiki/platform.md`](wiki/platform.md)):

| Domain | What it is |
|--------|------------|
| Layout | JMRI tables and panels, the CATS CTC overlay, the schematic and the device and switch masters |
| Control | Deploy to the layout hosts, the MQTT tools and the LCOS bridge |
| Operations | Cars, car cards, STS, Operations Pro, the roster and the publications |
| Wiring and docs | Wiring, benchwork, CTC and JMRI documents |
| Site | The public website |
| Core | `hartlib`, the shared library, and the environment settings |
| Factory | The checks, agent tooling, CI and the wiki |

[`factory/pipeline/map/domains.toml`](factory/pipeline/map/domains.toml) names the folders and files each domain owns and the files it publishes to the others.

**Start here:** [`wiki/home.md`](wiki/home.md) · [`AGENTS.md`](AGENTS.md)

## Layout of this repo

| Folder | Purpose |
|--------|---------|
| `jmri/` | JMRI layout, tables, resources, and the AnyRail tools |
| `cats/` | The CTC overlay only |
| `docs/` | Wiring, CTC, benchwork and ops documents |
| `www/` | The public website |
| `ops/` | Station maps, car cards, operating packages |
| `external/` | Submodules and STS data |
| `media/` | Photos, video and archive material (gitignored) |
| `tools/` | Checks, MQTT and host helpers |
| `wiki/` | Decisions, status and pipelines |
| `archive/` | Retired material; nothing here runs |

See [ADR-007](wiki/decisions/ADR-007-repository-layout.md).

## Quick commands

```bash
make                 # list the shortcuts
./factory/check.sh     # checks, before a commit that changes tables or signals
make panels          # rebuild the panels drawn from the schematic
```

The full command list is in [`AGENTS.md`](AGENTS.md).


## License

The code and the documents written for this repository are under the [MIT License](LICENSE).

Some material here belongs to others and keeps its own terms:

- **Railroad and industry logos** (`ops/hart-ops/operator_logos/`, and their copies on the website) are trademarks of their owners, used for reference. Sources: the `logo` rows of the archive catalogue [`www/scripts/archive_catalogue.csv`](www/scripts/archive_catalogue.csv) ([`SOURCES.md`](ops/hart-ops/operator_logos/SOURCES.md) says more).
- **Historical photos and archive items** belong to the sources credited beside them.
- **Submodules** under `external/` carry their own licenses.
- **Files from JMRI and CATS** keep their projects' licenses.
