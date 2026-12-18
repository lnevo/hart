#!/usr/bin/env bash
# Install the six Operations Pro files on this host (ADR-015).
#   install_ops_files.sh <source dir> <operations dir> [--guard]
# sync_hart_package.sh sets HART_OVERWRITE_OPS=1, so the repo always wins: a backup
# is kept, and a running JMRI does not stop the install. With HART_OVERWRITE_OPS=0,
# skip the files if JMRI is running, and with --guard stop if they changed since
# the last deploy or pull.
set -euo pipefail
SRC="$1"
DEST="$2"
GUARD="${3:-}"
FILES=(Operations.xml OperationsCarRoster.xml OperationsEngineRoster.xml
       OperationsLocationRoster.xml OperationsRouteRoster.xml OperationsTrainRoster.xml)
STAMP="$DEST/.deployed.sha256"

hash_of() {
  local dir="$1" f
  (for f in "${FILES[@]}"; do cat "$dir/$f" 2>/dev/null || true; done) \
    | { command -v sha256sum >/dev/null && sha256sum || shasum -a 256; } | cut -d' ' -f1
}

for f in "${FILES[@]}"; do
  [[ -f "$SRC/$f" ]] || { echo "STOP: the package lacks $SRC/$f; no Operations file was changed." >&2; exit 1; }
done
mkdir -p "$DEST"
want="$(hash_of "$SRC")"
have="$(hash_of "$DEST")"
if [[ "$want" == "$have" ]]; then
  echo "$want" >"$STAMP"
  echo "Operations files already current -> $DEST"
  exit 0
fi
if [[ "${HART_OVERWRITE_OPS:-0}" != "1" ]] \
    && pgrep -f 'java .*(apps\.PanelPro\.PanelPro|apps\.gui3\.dp3\.DecoderPro3|apps\.DecoderPro|cats\.apps\.Crandic)' >/dev/null 2>&1; then
  echo "SKIP Operations files: JMRI is running and would overwrite them. Deploy again with it closed."
  exit 0
fi
if [[ "$GUARD" == "--guard" && -f "$STAMP" && "$have" != "$(cat "$STAMP")" \
      && "${HART_OVERWRITE_OPS:-0}" != "1" ]]; then
  echo "STOP: $DEST changed since the last deploy. Run make ops-pull to bring the changes into the repo." >&2
  exit 1
fi
mkdir -p "$DEST/backups"
backup="$(mktemp -d "$DEST/backups/pre_deploy_$(date +%Y%m%d_%H%M%S).XXXXXX")"
# All six destinations are saved before the first write; a file the destination lacks is noted so a restore removes it.
for f in "${FILES[@]}"; do
  if [[ -f "$DEST/$f" ]]; then cp -f "$DEST/$f" "$backup/"; else : >"$backup/$f.absent"; fi
done
restore() {
  local g
  for g in "${FILES[@]}"; do
    if [[ -f "$backup/$g.absent" ]]; then rm -f "$DEST/$g"; else cp -f "$backup/$g" "$DEST/$g" || echo "WARN: could not restore $g from $backup" >&2; fi
  done
  echo "STOP: copying the Operations files failed; the previous set is restored from $backup." >&2
}
for f in "${FILES[@]}"; do
  cp -f "$SRC/$f" "$DEST/$f" || { restore; exit 1; }
done
echo "$want" >"$STAMP"
echo "Operations files -> $DEST (backup $backup)"
