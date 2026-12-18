#!/usr/bin/env bash
# Bring the Pi's Operations Pro session state back into the repo (ADR-015).
# It never marks the Pi (.deployed.sha256 stays as it is): the session counts as pulled only once the repo holds
# these files (the deploy compares the Pi's files with the repo's). --no-mark is accepted and changes nothing.
set -euo pipefail
[[ "${1:-}" != -h && "${1:-}" != --help ]] || { sed -n '2,4p' "$0"; exit 0; }

ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
source "$ROOT/tools/env/load_env.sh"  # hosts: environment, hart.env, default
PI_HOST="$HART_PI_SSH"
PI_DIR="$HART_PI_USERFILES/operations"
DEST="$ROOT/jmri/layouts/hart/operations"
FILES=(Operations.xml OperationsCarRoster.xml OperationsEngineRoster.xml
       OperationsLocationRoster.xml OperationsRouteRoster.xml OperationsTrainRoster.xml)

# The brackets stop the pattern matching this command's own shell.
if ssh "$PI_HOST" "pgrep -f '[a]pps.PanelPro|[a]pps.gui3.dp3.DecoderPro3|[a]pps.DecoderPro|[c]ats.apps.Crandic'" >/dev/null; then
  echo "Quit JMRI and CATS on the Pi first." >&2
  exit 1
fi
dirty="$(git -C "$ROOT" status --porcelain -- "$DEST" 2>/dev/null || true)"
if [[ -n "$dirty" ]]; then
  echo "STOP: $DEST has uncommitted changes the pull would overwrite; commit or discard them, then run it again." >&2
  echo "$dirty" >&2
  exit 1
fi
# why: a copy that fails midway must not leave a mixed set, which the dirty check above would then refuse to retry
stage="$(mktemp -d "${TMPDIR:-/tmp}/ops-pull.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
for f in "${FILES[@]}"; do
  scp -q "$PI_HOST:$PI_DIR/$f" "$stage/$f"
done
for f in "${FILES[@]}"; do
  cp -f "$stage/$f" "$DEST/$f"
done
git -C "$ROOT" status --short -- "$DEST"
echo "Operations files -> $DEST. Commit any changes."
