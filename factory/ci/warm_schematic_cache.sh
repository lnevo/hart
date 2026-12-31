#!/usr/bin/env bash
# check.yml: solve the schematic once into SCHEMATIC_CACHE; the step output ok=false means the cache is not to be saved.
start=$SECONDS
ok=true
log="${RUNNER_TEMP:-/tmp}/warm.log"
bash jmri/build/schematic/build_panels.sh --check > "$log" 2>&1 || { ok=false; echo "panels --check reported stale or failed steps; check.sh reports them; the cache is not saved"; }
grep -E '^== |: (ok|FAILED)' "$log" || true
echo "cache warmed in $((SECONDS - start)) s: $(find .cache/hart/schematic -name '*.pickle' | wc -l) entries"
echo "ok=$ok" >> "$GITHUB_OUTPUT"
