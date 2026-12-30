# HART meta-repo — sibling repos and submodules

**Status:** P3b **done** — submodules under `external/`  
**Init:** `make submodules` (`git submodule update --init --recursive`)

## Hub

| Repo | Role |
|------|------|
| **`lnevo/hart`** | Layout, CATS panels, JMRI tables, wiring docs, repo |
| **`LCOS_ESP32_MQTT_Client`** | Nano firmware + MQTT bridge → `external/lcos-bridge` |
| **`sts-docker`** | STS PHP runtime → `external/sts-docker` |
| **`sts-docker-helpers`** | Seed, warm-start, switch lists → `external/sts-helpers` |
| **`hart-ops`** | Archived 2026-11-09: now the `ops/hart-ops/` folder of this repo ([ADR-019](decisions/ADR-019-hart-ops-in-hart.md)) |
| **`model-railroad-skills`** | Public, generic agent skills and tools, packaged for Claude Code and the open Agent Plugins format → `external/model-railroad-skills` |
| **`sts-plugins`** | STS addons (track_scale, coke_orders, hart_layout), bind-mounted into the sts-docker web container → `external/sts-plugins` |
| **`jmri-cs105-roster-sync`** | Public script that syncs the JMRI roster to the TCS CS-105 → `external/jmri-cs105-roster-sync` |
| **`crew-call`** | Crew Call server and app → `external/crew-call` |

## Submodule layout

```
hart/external/
  lcos-bridge/             → LCOS_ESP32_MQTT_Client
  sts-docker/              → sts-docker
  sts-helpers/             → sts-docker-helpers
  sts-plugins/             → sts-plugins
  model-railroad-skills/   → model-railroad-skills
  jmri-cs105-roster-sync/  → jmri-cs105-roster-sync
  crew-call/               → crew-call
```

Owner rulings on the STS repos: `sts-docker`'s working line is `active`, and `master` is the default branch on purpose, so do not flag it. `sts-helpers` stays its own repo; nothing from it is moved into `sts-docker` (owner, 2026-11-18). Do not delete the STS remote branches `track-scale`, `workflow-editor`, `workflow-editor-legacy`, `ui-improvements`, `refresh-cars-page` or `active` as merged cleanup; they are tracked lines.

## Init (operator)

```bash
make submodules    # git submodule update --init --recursive
```

Git records each submodule's URL in `.gitmodules` and its commit in the hart tree, so this one command checks out every submodule at the right commit. Run it after a pull that moves a submodule.

## Pins

Git records the pins. Run `git submodule status` to see them.

## Car inventory SoR

Lives in `ops/hart-ops/data/` — not in JMRI Operations Pro GUI. See [ADR-013](decisions/ADR-013-car-repository.md).

## Clone recipe

```bash
git clone --recurse-submodules git@github.com:lnevo/hart.git
export JMRI_LAYOUT=hart
./factory/check.sh
```

## Do not

- Monorepo-merge LCOS vendor `lcos/` into hart
- Edit car inventory in Operations Pro as SoR (export target only)
- Clone submodules under `$HOME` — use `external/` only

## Private research

`lnevo/hart-research` is a private repo checked out at `media/hart-research/`. It holds research scans and the sorted loose files from `~/Desktop/HART`, by category. Some have no other copy. `media/archive/` is only for material on its way out. It is not a submodule, so a fresh clone needs `git clone git@github.com:lnevo/hart-research.git media/hart-research`.
