#!/usr/bin/env bash
# Regenerate the blank equipment-card template (GENERATE_ALL_CARDS=1 adds the full fleet deck).
# Run from anywhere. The spot waybill deck (HART-WB-001) is retired; make waybills prints CCWB-001 labels.
set -euo pipefail

PKG="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$PKG/../../.." && pwd)"
HOPS="$REPO/ops/hart-ops"
CAR="${HART_CAR_CARDS_ROOT:-$REPO/ops/car-cards}"

export HART_CAR_CARDS_ROOT="$CAR"
export HART_CAR_IMAGES_FINAL="${HART_CAR_IMAGES_FINAL:-$REPO/ops/car-cards/car-images/CarImagesFinal}"

bash "$REPO/ops/hart-ops/bin/setup_car_cards_workspace.sh" >/dev/null

cd "$HOPS"
if [[ ! -d .venv ]]; then
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
fi

echo "=== equipment card template ==="
.venv/bin/python card_pipeline/generate_card_template.py

if [[ "${GENERATE_ALL_CARDS:-0}" == "1" ]]; then
  echo "=== full fleet (large) ==="
  .venv/bin/python card_pipeline/generate_all_cards.py
fi

echo "Print outputs: $HOPS/card_pipeline/output/"
ls -lah "$HOPS/card_pipeline/output/"
