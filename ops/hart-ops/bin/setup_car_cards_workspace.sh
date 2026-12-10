#!/usr/bin/env bash
# Wire the car-cards workspace (symlinks + empty dirs).
set -euo pipefail
[[ "${1:-}" != -h && "${1:-}" != --help ]] || { sed -n '2p' "$0"; exit 0; }

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=../../../tools/env/load_env.sh
source "${SCRIPT_DIR}/../../../tools/env/load_env.sh"

CAR="$HART_CAR_CARDS_ROOT"
HOPS="$HART_OPS_ROOT"
FINAL="$HART_CAR_IMAGES_FINAL"

# Images holds the copies the pipeline works from; incoming/ is only the drop box (bin/cars review and intake
# copy each new photo into Images and move the original to incoming/added/, which nothing reads).
if [[ -L "$CAR/Images" ]]; then
  rm "$CAR/Images"
  mkdir -p "$CAR/Images"
  find "$CAR/incoming" -maxdepth 1 -type f ! -name '.*' -exec cp -p {} "$CAR/Images/" \;
  echo "Images is now a folder with copies of incoming/; the next review or intake moves the originals to incoming/added/"
fi
mkdir -p "$CAR/incoming" "$CAR/Images" "$CAR/CarImages" "$CAR/OcrZoom"
mkdir -p "$FINAL"

link() {
  local target="$1"
  local linkpath="$2"
  if [[ -L "$linkpath" ]]; then return 0; fi
  if [[ -e "$linkpath" && ! -L "$linkpath" ]]; then
    echo "WARN: $linkpath exists and is not a symlink — skipped" >&2
    return 0
  fi
  ln -sf "$target" "$linkpath"
  echo "link $linkpath -> $target"
}

link "car-images/CarImagesFinal" "$CAR/CarImagesFinal"
link "../../ops/hart-ops/data" "$CAR/data"

echo "Car cards workspace ready: $CAR"
echo "  Drop raw photos in: $CAR/incoming/"
echo "  Scripts: $HOPS/card_pipeline/"
echo "  export HART_CAR_CARDS_ROOT=$CAR"
echo "  export HART_CAR_IMAGES_FINAL=$FINAL"
