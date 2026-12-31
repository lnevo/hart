#!/usr/bin/env bash
# check.yml: add the schematic cache entries of the merged pull request's run (RUN) to .cache/hart/schematic. Each entry is
# keyed on its inputs, so one solved from other inputs is never read; a missing artifact is no failure.
set -euo pipefail
got="$(mktemp -d)"
if ! gh run download "$RUN" -R "$GITHUB_REPOSITORY" -n schematic-cache -D "$got"; then
  echo "run $RUN: no schematic-cache artifact to download: only the cache restored above"
  exit 0
fi
dir="$GITHUB_WORKSPACE/.cache/hart/schematic"
mkdir -p "$dir"
chmod 700 "$dir"
find "$got" -maxdepth 1 -type f -name '*.pickle' -exec cp -f {} "$dir"/ \;
echo "added $(find "$dir" -maxdepth 1 -type f -name '*.pickle' | wc -l) entries in all after run $RUN"
