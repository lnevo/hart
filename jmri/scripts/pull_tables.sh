#!/usr/bin/env bash
# Take a PanelPro Store from ~/JMRI_UserFiles/tables.xml off the Mac (ADR-014, ADR-029, R9d).
#
# tables.xml is an output (jmri/build/schematic/build_tables.py writes it from its sources), so a Store is never copied
# over it. The Store counts as changed when it differs from what was last deployed or pulled (the newer of
# ~/JMRI_UserFiles/.tables_deployed.sha256 and the deploy stamp's tables_sha256, as tools/hosts/pi/unpulled_changes.sh
# reads them; with neither, the generated tables.xml; a Store already split in, store_splits.csv, is not changed). A
# changed Store is kept as mac-<date>.xml in the pulled folder (<main checkout>/media/pulled-stores, or HART_PULLED_DIR: gitignored, shared by every worktree,
# profile_tables_guard.sh hart_pulled_dir), once per hash, with STORE.base beside it
# (tools/hosts/pi/tables_base.sh). It is not recorded as taken: the deploy stays stopped until
# jmri/build/schematic/split_store.py has split it into the sources in a task worktree and that is merged.
#
# --status only reads (make orient's "waiting to ingest" line): it prints "waiting" when a pull would keep a Store,
# "nothing" when not, "absent" when there is no tables.xml, and copies or keeps nothing.
set -euo pipefail
STATUS=0
[[ "${1:-}" != "--status" ]] || STATUS=1

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
UF="${HOME}/JMRI_UserFiles"
SRC="$UF/tables.xml"
GENERATED="$ROOT/jmri/layouts/hart/output/tables.xml"
source "$ROOT/tools/hosts/profile_tables_guard.sh"

if [[ ! -f "$SRC" ]]; then
  [[ "$STATUS" -eq 0 ]] || { echo absent; exit 0; }
  echo "Missing $SRC" >&2
  exit 1
fi
generated_sha="$(shasum -a 256 "$GENERATED" | cut -d' ' -f1)"
# shellcheck disable=SC2046
unpulled="$(bash "$ROOT/tools/hosts/pi/unpulled_changes.sh" "$UF" "$generated_sha" $(hart_split_shas "$ROOT"))" \
  || { echo "Could not check $SRC against what was last deployed; nothing pulled." >&2; exit 1; }
if [[ "$STATUS" -eq 1 ]]; then
  grep -qx tables <<<"$unpulled" && echo waiting || echo nothing
  exit 0
fi
if ! grep -qx tables <<<"$unpulled"; then
  echo "Nothing to pull: $SRC is what was last deployed, or a Store already split in (store_splits.csv)."
  exit 0
fi
tmp="$(mktemp "${TMPDIR:-/tmp}/mac-tables.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
cp "$SRC" "$tmp"
[[ "$(shasum -a 256 "$SRC" | cut -d' ' -f1)" == "$(shasum -a 256 "$tmp" | cut -d' ' -f1)" ]] \
  || { echo "$SRC changed while it was copied (a Store?); nothing pulled; pull again." >&2; exit 1; }
python3 -c 'import sys, xml.etree.ElementTree as ET; ET.parse(sys.argv[1])' "$tmp" \
  || { echo "$SRC does not parse (a Store still writing?); nothing pulled." >&2; exit 1; }
base="$(bash "$ROOT/tools/hosts/pi/tables_base.sh" "$UF")"
PULLED="$(hart_pulled_dir)" || exit 1
saved="$(hart_keep_store "$tmp" "$PULLED" mac "$base")" || exit 1
base="$(<"$saved.base")"   # a Store kept before keeps the base it was kept with
cat <<EOF
Pulled: the Store is kept as $saved (in the main checkout's gitignored media/, shared by every worktree), its base ($base) in $saved.base.
It is not recorded as taken: deploys to the Mac stay stopped until its split is merged.
Next, in a task worktree (make wt TOPIC=store-split): python3 jmri/build/schematic/split_store.py $saved
That reports what goes into the template, what needs the owner's merge or drop, and what the repo keeps.
EOF
