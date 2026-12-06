# CATS in this repo

`cats/` is **HART** panels, bindings, launchers, and docs. It is not the CATS application source. The deploy is in `tools/hosts/`; the host scripts under `cats/scripts/` that `tools/hosts/live_paths.txt` lists ship from there.

**Upstream (open source):** [Kb0oys/cats](https://bitbucket.org/Kb0oys/cats/src/master/)

```bash
./tools/cats/fetch_cats_src.sh    # → tools/cats/src-repo/ (gitignored)
```

Read Java there (`tools/cats/src-repo/cats/src/cats/layout/items/TrackGroup.java`, …).

**Do not** `jar xf` / decompile `cats.jar` or `designer.jar` into `cats/` or the repo root. That dumps `.class` next to our panels and is not source. If you need a method, clone Bitbucket; `javap` on `/Applications/JMRI/cats.jar` is a last resort and its output stays in the scratchpad.

Never store JMRI tables from a CATS session: PanelPro owns `tables.xml`.

Runtime install is the stock 3.2 zip, with no overlay. Compensate outside CATS rather than patching it.
