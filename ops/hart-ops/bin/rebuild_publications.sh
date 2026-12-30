#!/usr/bin/env bash
# Regenerate the publications in docs/ops with the hart-ops scripts.
set -euo pipefail
[[ "${1:-}" != -h && "${1:-}" != --help ]] || { sed -n '2p' "$0"; exit 0; }

ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
HOPS="$ROOT/ops/hart-ops"
cd "$HOPS"

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
fi

PY=.venv/bin/python
DOCS="$ROOT/docs/ops"

SCRIPTS=(
  publications/rebuild_scale_operating_instructions.py
  publications/rebuild_dispatcher_train_list.py
  publications/rebuild_yardmaster_sequence.py
  publications/rebuild_crew_instructions.py
  publications/rebuild_station_map.py
  publications/rebuild_local_station_maps.py
  publications/rebuild_station_map_full.py   # assets/station_map_full.png: the primer and the site read it
  publications/rebuild_operator_primer.py
  publications/generate_operator_sheet.py
  publications/update_tt23_station_map.py
)

echo "=== Pipeline 15 — publications rebuild ==="
for s in "${SCRIPTS[@]}"; do
  echo "--- $s ---"
  "$PY" "$s"
done

# www/data/crew.json is written by the site: make publications runs jmri/build/site/site_package.py --tracked after this

echo "Outputs: $DOCS/"
ls -1 "$DOCS"/*.docx 2>/dev/null | wc -l | xargs echo "docx in docs/ops:"
