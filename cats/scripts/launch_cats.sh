#!/usr/bin/env bash
# Launch CATS from the JMRI install (cats.jar next to jmri.jar):
#   - select your JMRI profile (MQTT / tables)
#   - auto-open a Digicon panel XML
#
# Usage:
#   ./cats/scripts/launch_cats.sh
#   ./cats/scripts/launch_cats.sh cats/panels/HART_ABS.xml
#   JMRI_PROFILE=My_JMRI_Railroad.3ef75bfd ./cats/scripts/launch_cats.sh
#
# macOS Local Network / MQTT:
#   A java started from another app (an editor, an agent's shell) has that app's Local
#   Network permission (System Settings → Privacy & Security → Local Network). Grant it
#   to the app once and restart the app, or hand off to Terminal.app, which usually has
#   it: CATS_LAUNCH_VIA=terminal. PanelPro often never appears in that list.
#   CATS_LAUNCH_VIA=direct (default; auto is the same) | terminal
#
# Logs (stdout+stderr via 2>&1 | tee):
#   Default: cats/logs/cats_launch.log
#   CATS_LAUNCH_LOG=/tmp/cats.log ./cats/scripts/launch_cats.sh
#   CATS_LAUNCH_LOG= ./cats/scripts/launch_cats.sh   # disable
#
# Do not use sudo. CATS starts its own JMRI and loads the profile Start Up
# (tables.xml, then scripts) — same beans PanelPro edits. Launch PanelPro
# alone to change/store JMRI tables; quit it before CATS. Never Store tables
# while a CATS layout is open (Rodney Black / cats-users). Do not run both
# on the same profile (MQTT client-id collide).
# Emergency only: CATS_FORCE_LAUNCH=1
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
source "$ROOT/tools/hosts/profile_tables_guard.sh"
refuse_unrestored_profile "launch CATS"
JMRI_HOME="${JMRI_HOME:-/Applications/JMRI}"
# Default: live CATS CTC (HOLD_ONLY; JMRI SML).
# ABS: ./cats/scripts/launch_cats.sh cats/panels/HART_ABS.xml
# Always use direct cats.csh unless you explicitly set CATS_LAUNCH_VIA=terminal.
PANEL="${1:-$HOME/JMRI_UserFiles/cats/panels/HART_CTC.xml}"
JMRI_PROFILE="${JMRI_PROFILE:-My_JMRI_Railroad.3ef75bfd}"
CATS_LAUNCH_VIA="${CATS_LAUNCH_VIA:-direct}"
# Capture Java/JMRI stdout+stderr (ClassCast, MQTT, "not in a Block", …).
# Override: CATS_LAUNCH_LOG=/path/to.log   or CATS_LAUNCH_LOG=  to disable.
CATS_LAUNCH_LOG="${CATS_LAUNCH_LOG-$ROOT/cats/logs/cats_launch.log}"   # set and empty: no log
# The folder CATS opens panels from; both launch paths pass it.
CATS_FOLDER="$HOME/JMRI_UserFiles/cats/panels"

if [[ ! -f "$JMRI_HOME/cats.jar" || ! -f "$JMRI_HOME/cats.csh" ]]; then
  echo "CATS not installed in $JMRI_HOME" >&2
  echo "Run: $ROOT/cats/scripts/install_into_jmri.sh" >&2
  exit 1
fi
if [[ ! -f "$PANEL" ]]; then
  echo "Panel not found: $PANEL" >&2
  exit 1
fi
PANEL="$(cd "$(dirname "$PANEL")" && pwd)/$(basename "$PANEL")"

# A JMRI or CATS JVM of this user (not this script, ssh or grep): hartlib.layout.tables._JMRI_PROCESS, which
# cats/scripts/tests/test_launch_cats.py holds both launch_cats.sh copies to.
JMRI_PROCESS='java .*(cats\.apps\.Crandic|apps\.PanelPro\.PanelPro|apps\.gui3\.dp3\.DecoderPro3|apps\.DecoderPro|apps\.DispatcherPro)'
if [[ "${CATS_FORCE_LAUNCH:-}" != "1" ]] && pgrep -u "$(id -u)" -f "$JMRI_PROCESS" >/dev/null 2>&1; then
  echo "Refusing to launch CATS: JMRI/PanelPro/CATS is already running locally." >&2
  echo "Quit PanelPro first (use it only to edit/store JMRI tables), then relaunch CATS." >&2
  echo "Do not run both at once. Emergency override: CATS_FORCE_LAUNCH=1" >&2
  pgrep -lf "$JMRI_PROCESS" 2>/dev/null | head -5 >&2 || true
  exit 1
fi

if [[ -z "${JAVA_HOME:-}" ]]; then
  for ver in 21 17 11; do
    if JH=$(/usr/libexec/java_home -v "$ver" 2>/dev/null); then
      export JAVA_HOME="$JH"
      break
    fi
  done
fi
if [[ -z "${JAVA_HOME:-}" || ! -x "${JAVA_HOME}/bin/java" ]]; then
  echo "Need Java 11+ (JMRI 5.16). Install a JDK and retry." >&2
  /usr/libexec/java_home -V 2>&1 || true
  exit 1
fi

echo "JAVA_HOME=$JAVA_HOME"
"${JAVA_HOME}/bin/java" -version 2>&1 | head -1
echo "Starting CATS from $JMRI_HOME"
echo "JMRI profile: $JMRI_PROFILE"
echo "Auto-open Digicon: $PANEL"
echo "Quit PanelPro first if it is using this profile (tables load via Start Up)."

resolve_via() {
  # auto (or empty) means direct cats.csh; any other value is passed on for the case below to refuse.
  case "$1" in
    auto|"") echo "direct" ;;
    *) echo "$1" ;;
  esac
}

VIA="$(resolve_via "$CATS_LAUNCH_VIA")"
echo "Launch via: $VIA (CATS_LAUNCH_VIA=$CATS_LAUNCH_VIA)"
if [[ -n "$CATS_LAUNCH_LOG" ]]; then
  mkdir -p "$(dirname "$CATS_LAUNCH_LOG")"
  : >"$CATS_LAUNCH_LOG"
  echo "Logging stdout+stderr → $CATS_LAUNCH_LOG"
fi

# Do NOT touch MQTT from launch (no retain clear/sync/seed, no broker probes).
# Field + broker are SoR. Occasional junk cleanup is manual only:
#   python3 tools/mqtt/clear_mqtt_cmd_sensor_retain.py

# Run cats.csh with optional tee of combined stdout/stderr.
run_cats() {
  local profile="$1" panel="$2"
  if [[ -n "$CATS_LAUNCH_LOG" ]]; then
    # Keep Terminal/console live; also append everything to the log.
    ./cats.csh -Dcats.folder="$CATS_FOLDER" --profile="$profile" "$panel" 2>&1 | tee -a "$CATS_LAUNCH_LOG"
  else
    exec ./cats.csh -Dcats.folder="$CATS_FOLDER" --profile="$profile" "$panel"
  fi
}

launch_direct() {
  cd "$JMRI_HOME"
  export ARCH=aarch64
  # Profile via JMRI -D; panel path is the sole Crandic layout argv (avoid "--"
  # leaking a second bare token → "Multiple layouts are being requested").
  run_cats "$JMRI_PROFILE" "$PANEL"
}

launch_terminal() {
  # Runs cats.csh inside Terminal.app (usually already has Local Network).
  # stdout+stderr tee'd into CATS_LAUNCH_LOG when set.
  local cmd
  if [[ -n "$CATS_LAUNCH_LOG" ]]; then
    cmd=$(printf 'export JAVA_HOME=%q; export ARCH=aarch64; mkdir -p %q; : > %q; cd %q && ./cats.csh -Dcats.folder=%q --profile=%q %q 2>&1 | tee -a %q; echo EXIT:$? | tee -a %q' \
      "$JAVA_HOME" "$(dirname "$CATS_LAUNCH_LOG")" "$CATS_LAUNCH_LOG" \
      "$JMRI_HOME" "$CATS_FOLDER" "$JMRI_PROFILE" "$PANEL" "$CATS_LAUNCH_LOG" "$CATS_LAUNCH_LOG")
  else
    cmd=$(printf 'export JAVA_HOME=%q; export ARCH=aarch64; cd %q && exec ./cats.csh -Dcats.folder=%q --profile=%q %q' \
      "$JAVA_HOME" "$JMRI_HOME" "$CATS_FOLDER" "$JMRI_PROFILE" "$PANEL")
  fi
  echo "Handing off to Terminal.app…"
  osascript -e "tell application \"Terminal\" to do script \"$cmd\"" >/dev/null
}

case "$VIA" in
  direct) launch_direct ;;
  terminal) launch_terminal ;;
  *)
    echo "Unknown CATS_LAUNCH_VIA=$VIA (use auto|direct|terminal)" >&2
    exit 1
    ;;
esac
