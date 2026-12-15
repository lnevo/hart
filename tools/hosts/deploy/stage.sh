#!/usr/bin/env bash
# Deploy step 2: build the host packages once, into a folder. Nothing leaves this machine and nothing outside
# the folder is written.
#
# Usage: stage.sh [--pi] [--win] DIR     (no host flag builds both)
#   DIR/pi   the Pi's package         DIR/win   Windows' package
#
# The package is what lands in a temporary folder on a host; the apply scripts install it from there.
# Hosts are not git clones. Panels are path-rewritten per user-files, and the payload is a subset (no wiki,
# screenshots, linear layouts, or CATS src). The repo keeps the host scripts in tools/hosts/pi and
# tools/hosts/windows; the package still carries them at cats/scripts/pi and cats/scripts/windows, as the hosts
# expect. The Pi and Windows packages differ only in the panels (their icon paths name the host's user files)
# and the stamp's target, so stage_package builds the rest once and stage_host_finish adds those two per host.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
STAGE_DIR=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --pi) DO_PI=1 ;;
    --win) DO_WIN=1 ;;
    -*) echo "stage.sh: unknown option: $1" >&2; exit 1 ;;
    *) [[ -z "$STAGE_DIR" ]] || { echo "stage.sh: one folder only" >&2; exit 1; }; STAGE_DIR="$1" ;;
  esac
  shift
done
[[ -n "$STAGE_DIR" ]] || { echo "Usage: stage.sh [--pi] [--win] DIR" >&2; exit 1; }
[[ "$DO_PI" -eq 1 || "$DO_WIN" -eq 1 ]] || { DO_PI=1; DO_WIN=1; }
# Settings defaults.env holds no real value for (hart_need in load_env.sh, ruling R26); fill_broker writes the broker.
hart_need HART_MQTT_BROKER || exit 1
[[ "$DO_WIN" -eq 0 ]] || hart_need HART_WIN_USERFILES || exit 1

deploy_facts
tables_facts

# Finder litter is never copied: an rsync that skips it never reads a .DS_Store that vanishes while it copies (a
# test plants and removes them in the checkout; rsync then stops with code 24). The find -delete below still clears
# what a cp step brings.
LITTER_EXCLUDES=(--exclude '.DS_Store' --exclude '._*')

# stage_dirs STAGE: STAGE emptied, with the folders the copies below write into.
stage_dirs() {
  local stage="$1"
  rm -rf "$stage"
  mkdir -p \
    "$stage/cats/panels" \
    "$stage/cats/resources/buttons" \
    "$stage/cats/resources/icons/USS/sensor" \
    "$stage/cats/resources/misc" \
    "$stage/cats/resources/roster" \
    "$stage/cats/scripts" \
    "$stage/jmri/layouts/hart/scripts" \
    "$stage/jmri/scripts"
}

# stage_resources STAGE: the panel images, the JMRI web override and the mimic page, under cats/resources.
stage_resources() {
  local stage="$1" f
  for f in "$ROOT/jmri/resources/buttons/"lamp_*.png \
           "$ROOT/jmri/resources/buttons/"triangle_*.png; do
    [[ -f "$f" ]] && cp -f "$f" "$stage/cats/resources/buttons/"
  done
  if [[ -d "$ROOT/jmri/resources/icons/USS/sensor" ]]; then
    cp -f "$ROOT/jmri/resources/icons/USS/sensor/"yellow-*.gif \
      "$stage/cats/resources/icons/USS/sensor/" 2>/dev/null || true
  fi
  if [[ -d "$ROOT/jmri/resources/roster" ]]; then
    cp -f "$ROOT/jmri/resources/roster/"*.jpg "$stage/cats/resources/roster/" 2>/dev/null || true
  fi

  cp -f "$ROOT/jmri/resources/misc/"* "$stage/cats/resources/misc/"

  rsync -a "${LITTER_EXCLUDES[@]}" "$ROOT/jmri/resources/jmri-web/" "$stage/cats/resources/jmri-web/"
  "$PY" "$ROOT/tools/mqtt-mimic/build_mimic_web.py" --out "$stage/cats/resources/jmri-web/mimic"
}

# stage_speedmatch STAGE: the speed-match live view for the Pi (/web/speedmatch/): the page, and the publisher with
# the files it reads, laid out as in the repo (scripts/speedmatch, data/block_lengths.csv with
# block_lengths_measured.csv beside it, and the 2026-11-08 reference speeds).
stage_speedmatch() {
  local stage="$1" sm="$ROOT/jmri/layouts/hart/scripts/speedmatch"
  "$PY" "$sm/dashboard/publish_live.py" --build-page "$stage/cats/resources/speedmatch-web" >/dev/null
  mkdir -p "$stage/cats/speedmatch-live/scripts/speedmatch/dashboard" "$stage/cats/speedmatch-live/data"
  cp -f "$sm/analyze.py" "$sm/analyze_log.py" "$sm/analyze_records.py" "$sm/analyze_report.py" "$sm/liverule.py" \
    "$sm/routes.json" \
    "$stage/cats/speedmatch-live/scripts/speedmatch/"
  cp -f "$sm/dashboard/dashstate.py" "$sm/dashboard/dashparse.py" "$sm/dashboard/dashsources.py" \
    "$sm/dashboard/export_site_runs.py" "$sm/dashboard/publish_live.py" \
    "$stage/cats/speedmatch-live/scripts/speedmatch/dashboard/"
  cp -f "$ROOT/jmri/layouts/hart/data/block_lengths.csv" "$ROOT/jmri/layouts/hart/data/block_lengths_measured.csv" \
    "$ROOT/jmri/layouts/hart/data/speed_by_step_2026-11-08.csv" \
    "$stage/cats/speedmatch-live/data/"
}

# fill_broker FILE: FILE's one @HART_MQTT_BROKER@ replaced by this machine's HART_MQTT_BROKER, bytes otherwise kept.
fill_broker() {
  "$PY" - "$1" "$HART_MQTT_BROKER" <<'PY' || exit 1
import pathlib, sys
path, broker = pathlib.Path(sys.argv[1]), sys.argv[2].encode()
data = path.read_bytes()
if data.count(b"@HART_MQTT_BROKER@") != 1:
    sys.exit(f"stage.sh: {path} must hold @HART_MQTT_BROKER@ once")
path.write_bytes(data.replace(b"@HART_MQTT_BROKER@", broker))
PY
}

# stage_host_scripts STAGE: the host scripts, the hartlib modules they import and JMRI's MQTT race overlay.
stage_host_scripts() {
  local stage="$1"
  # Host scripts live in tools/hosts/ but land where the hosts and their shortcuts expect them (ADR-007).
  rsync -a "${LITTER_EXCLUDES[@]}" "$ROOT/tools/hosts/pi/" "$stage/cats/scripts/pi/"
  rsync -a "${LITTER_EXCLUDES[@]}" "$ROOT/tools/hosts/windows/" "$stage/cats/scripts/windows/"
  fill_broker "$stage/cats/scripts/windows/patch_windows_mqtt.ps1"
  cp -f "$ROOT/cats/scripts/install_jmri_web_override.sh" \
    "$ROOT/cats/scripts/rewrite_button_icon_paths.py" \
    "$ROOT/cats/scripts/patch_jmri_startup.py" \
    "$ROOT/cats/scripts/install_ops_files.sh" \
    "$ROOT/tools/hosts/panel_window_sizes.py" \
    "$stage/cats/scripts/"
  # The part of hartlib the two profile scripts above import (hartlib.control.jmri_profile), where their own search for
  # tools/hartlib/src finds it. The rest of hartlib needs a checkout (hartlib.layout.paths) and stays out.
  local module
  for module in "${HARTLIB_HOST_MODULES[@]}"; do
    mkdir -p "$(dirname "$stage/tools/hartlib/src/hartlib/$module")"
    cp -f "$ROOT/tools/hartlib/src/hartlib/$module" "$stage/tools/hartlib/src/hartlib/$module"
  done
  # JMRI's MQTT race overlay until JMRI/JMRI#16004 reaches a release the hosts run (ADR-034).
  mkdir -p "$stage/jmri/mqtt_overlay"
  cp -f "$ROOT/jmri/scripts/mqtt_overlay/hart-mqtt-race-fix.jar" \
    "$ROOT/jmri/scripts/mqtt_overlay/install_overlay.py" "$stage/jmri/mqtt_overlay/"
}

# stage_jython STAGE: the jython, each file at its repo path, then a check that STAGE holds every row of
# jython_scripts.txt.
stage_jython() {
  local stage="$1" f
  for f in "${HART_JYTHON_SCRIPTS[@]}"; do
    [[ -f "$ROOT/$f" ]] && cp -f "$ROOT/$f" "$stage/$(dirname "$f")/"
  done
  cp -f "$ROOT/jmri/scripts/signal_coordinator.py" "${JYTHON_SIBLING_MODULES[@]}" "$stage/jmri/scripts/"
  cp -f "${JYTHON_PANEL_STATUS_PARTS[@]}" "$stage/jmri/layouts/hart/scripts/"
  # The Pi and Windows apply steps read jython_scripts.txt from the package and stop on a row whose script it lacks:
  # a row the copies above leave out (a new row or a missing script) stops here, before any host changes.
  local jython_rows row_role row_rel jython_missing=()
  jython_rows="$(jython_list "$ROOT/tools/hosts/pi/jython_scripts.txt")" || exit 1
  while read -r row_role row_rel; do
    [[ -f "$stage/$row_rel" ]] || jython_missing+=("$row_role $row_rel")
  done <<<"$jython_rows"
  if [[ ${#jython_missing[@]} -gt 0 ]]; then
    echo "stage: the package lacks jython that tools/hosts/pi/jython_scripts.txt lists (a missing or" \
      "unstaged script; HART_JYTHON_SCRIPTS in common.sh ships the startup, macpi and pi rows):" \
      "${jython_missing[*]}" >&2
    exit 1
  fi
}

# stage_tables_ops STAGE: tables.xml (when tables_facts set TABLES) and the Operations Pro files.
stage_tables_ops() {
  local stage="$1"
  if [[ -n "$TABLES" ]]; then
    cp -f "$TABLES" "$stage/tables.xml"
  fi
  mkdir -p "$stage/operations"
  cp -f "$ROOT/jmri/layouts/hart/operations/"*.xml "$stage/operations/"
}

# stage_roster STAGE: the DecoderPro roster (ADR-039 amendment 2026-11-26), roster.xml and the entry files it names,
# as the hosts keep them under JMRI_UserFiles (tools/hosts/pi/install_roster.sh and the Windows apply install it). A
# master that names a file it lacks stops the staging, so the gate's trial staging (G7) stops the deploy.
stage_roster() {
  local stage="$1" roster_names name
  roster_names="$(source "$ROOT/tools/hosts/pi/roster_sha.sh" && roster_files "$ROSTER_MASTER")" \
    || { echo "stage.sh: cannot read the DecoderPro roster master $ROSTER_MASTER/roster.xml" >&2; exit 1; }
  [[ -n "$roster_names" ]] || { echo "stage.sh: $ROSTER_MASTER/roster.xml names no locomotive file" >&2; exit 1; }
  mkdir -p "$stage/roster/roster"
  cp -f "$ROSTER_MASTER/roster.xml" "$stage/roster/"
  while IFS= read -r name; do
    [[ -f "$ROSTER_MASTER/roster/$name" ]] \
      || { echo "stage.sh: $ROSTER_MASTER/roster.xml names roster/$name, which is not there" >&2; exit 1; }
    cp -f "$ROSTER_MASTER/roster/$name" "$stage/roster/roster/"
  done <<<"$roster_names"
}

# stage_tidy STAGE: the shell scripts made executable, and no Finder litter (.DS_Store, AppleDouble) from a
# gitignored corner of the checkout, whichever copy step brought it.
stage_tidy() {
  local stage="$1"
  chmod +x "$stage/cats/scripts/pi/"*.sh "$stage/cats/scripts/"*.sh 2>/dev/null || true
  find "$stage" \( -name '.DS_Store' -o -name '._*' \) -type f -delete
}

# stage_package STAGE: what both hosts get, in STAGE; stage_host_finish adds each host's panels and stamp.
stage_package() {
  local stage="$1"
  stage_dirs "$stage"
  stage_resources "$stage"
  stage_speedmatch "$stage"
  stage_host_scripts "$stage"
  stage_jython "$stage"
  stage_tables_ops "$stage"
  stage_roster "$stage"
  stage_tidy "$stage"
}

# stage_host_finish STAGE USER_FILES TARGET: the panels rewritten for the host, then its stamp.
stage_host_finish() {
  local stage="$1" user_files="$2" target="$3" p
  for p in "${LIVE_PANELS[@]}"; do
    "$PY" "$REWRITE" --panel "$ROOT/cats/panels/$p" \
      --user-files "$user_files" --out "$stage/cats/panels/$p"
  done
  # The host apply scripts install this last, so it only changes once a deploy has finished.
  write_deploy_stamp "$stage/cats/deploy_stamp.txt" "$target"
}

# stage_hosts DIR: DIR/pi and DIR/win for the hosts named, from one staged build.
stage_hosts() {
  local dir="$1" first=pi
  [[ "$DO_PI" -eq 1 ]] || first=win
  stage_package "$dir/$first"
  if [[ "$DO_PI" -eq 1 && "$DO_WIN" -eq 1 ]]; then
    rsync -a "${LITTER_EXCLUDES[@]}" "$dir/pi/" "$dir/win/"
  fi
  [[ "$DO_PI" -eq 0 ]] || stage_host_finish "$dir/pi" "$PI_USERFILES" pi
  [[ "$DO_WIN" -eq 0 ]] || stage_host_finish "$dir/win" "$WIN_USERFILES" win
}

# stage_reuse DIR: the tests' shortcut, off unless HART_STAGE_REUSE names a folder (a real deploy never sets it). The
# caller keys the folder on everything the build reads, so a folder that holds a finished build for the hosts named is
# the build: it is copied in and only the stamps are written again (they carry the date and the redeploy facts).
# Otherwise the build runs and is kept there for the next run with the same key.
stage_reuse() {
  local dir="$1" hosts="" cache host
  [[ "$DO_PI" -eq 0 ]] || hosts="pi"
  [[ "$DO_WIN" -eq 0 ]] || hosts="${hosts:+$hosts+}win"
  cache="$HART_STAGE_REUSE/$hosts"
  if [[ -f "$cache/.complete" ]]; then
    for host in pi win; do
      [[ ! -d "$cache/$host" ]] || rsync -a "${LITTER_EXCLUDES[@]}" "$cache/$host/" "$dir/$host/"
    done
    [[ "$DO_PI" -eq 0 ]] || write_deploy_stamp "$dir/pi/cats/deploy_stamp.txt" pi
    [[ "$DO_WIN" -eq 0 ]] || write_deploy_stamp "$dir/win/cats/deploy_stamp.txt" win
    return 0
  fi
  stage_hosts "$dir"
  # Built beside the folder and renamed in, so a run that reads it never sees half a build; a second run that
  # built the same one at the same time keeps the first.
  local part="$cache.part.$$"
  mkdir -p "$part"
  for host in pi win; do
    [[ ! -d "$dir/$host" ]] || rsync -a "${LITTER_EXCLUDES[@]}" "$dir/$host/" "$part/$host/"
  done
  : >"$part/.complete"
  mv "$part" "$cache" 2>/dev/null || rm -rf "$part"
  # why: when the other run's folder is already there, mv moves this one inside it instead of failing
  rm -rf "${cache:?}/${part##*/}"
}

mkdir -p "$STAGE_DIR"
if [[ -n "${HART_STAGE_REUSE:-}" ]]; then
  mkdir -p "$HART_STAGE_REUSE"
  stage_reuse "$STAGE_DIR"
else
  stage_hosts "$STAGE_DIR"
fi
