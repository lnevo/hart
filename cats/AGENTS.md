# CATS in this repo

`cats/` is **HART** panels, bindings, launchers and docs. It is not the CATS application source. Upstream: [Kb0oys/cats](https://bitbucket.org/Kb0oys/cats/src/master/), cloned by `./cats/scripts/fetch_cats_src.sh` into `tools/cats/src-repo/`. More: [`docs/agent/folder-rules-background.md`](../docs/agent/folder-rules-background.md).

- Never `jar xf` or decompile `cats.jar` or `designer.jar` into `cats/` or the repo root; read the upstream Java instead.
- Never store JMRI tables from a CATS session: PanelPro owns `tables.xml`.
- The runtime is the stock 3.2 zip, with no overlay. Compensate outside CATS rather than patching it.
