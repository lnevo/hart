#!/usr/bin/env bash
# make mac-launch (owner only): bring the Mac's PanelPro up on the latest main.
#
# Starting PanelPro on the Mac connects to the live Pi MQTT broker: the live profile has an enabled MQTT connection.
# The agent guards (.claude/hooks/main_guard.py, subagent_guard.py) refuse this script and the make target.
#
# Run it in the main checkout. Every refusal comes before anything changes:
#   1. CATS runs, or a JMRI app other than PanelPro (hartlib's running check and pgrep); the main checkout is not on
#      branch main; DRY is not 0 or 1
#   2. the operating flag is set, any holder (tools/hosts/operating.sh status)
#   then: git fetch, git merge --ff-only origin/main in the main checkout only (git refuses by itself when the merge
#   would touch a changed file; a dirty checkout is fine otherwise; worktrees are separate folders and stay as they are)
#   3. a Store has not been pulled (profile_tables_unpulled with the .tables_deployed.sha256 stamp, ADR-029);
#      HART_OVERWRITE_PROFILE_TABLES=1 overrides it once, and the Store is kept with hart_keep_store (pulled Stores)
#   4. PanelPro is quit with osascript, never storing; still running after HART_MAC_LAUNCH_QUIT_WAIT seconds
#      (default 20; a Store dialog is up) stops the run: this script never answers a Store dialog
#   5. jmri/layouts/hart/output/tables.xml goes into the profile's user files folder (pp_profile), with one backup of
#      what it replaced (tables.xml.mac-launch.bak) and the stamp updated; then tools/hosts/deploy/ship_mac.sh installs
#      the rest of the Mac's user files, as the Mac branch of sync_hart_package.sh does
#   6. prints the MQTT broker the profile connects to, the commit and the tables hash, then opens PanelPro.app
#
# DRY=1 runs every check and changes nothing: it fetches, then checks that origin/main fast-forwards and runs the
# Store check against origin/main's tables.xml, without merging, quitting, installing or starting anything.
set -euo pipefail

STEP_QUIT_WAIT="${HART_MAC_LAUNCH_QUIT_WAIT:-20}"
DRY="${DRY:-0}"
CATS_PROCESS='java .*cats\.apps\.Crandic'
OTHER_JMRI_PROCESS='java .*(apps\.gui3\.dp3\.DecoderPro3|apps\.DecoderPro|apps\.DispatcherPro)'
TABLES_REL="jmri/layouts/hart/output/tables.xml"
unset HART_GUARD_JMRI_RUNNING   # why: a hook override left in the owner's shell must not hide a running JMRI here

stop() {
  echo "mac-launch: STOP: $*" >&2
  exit 1
}

case "$DRY" in
  0 | 1) ;;
  *) stop "DRY=$DRY: use DRY=1 for the checks alone" ;;
esac

# 0 while a JMRI application or CATS runs or the check cannot say: hartlib's check (any exit but 1 counts, so a crash
# counts as running) and pgrep on the same pattern (HART_JMRI_APP, jmri_profile_match.sh) must both say stopped.
jmri_up() {
  local rc=0
  "$PY" "$PP_PROFILE_PY" jmri-running >/dev/null 2>&1 || rc=$?
  [[ $rc -ne 1 ]] || process_running "$HART_JMRI_APP"
}

cats_running() {
  jmri_up || return 1
  process_running "$CATS_PROCESS"
}

# 0 while a process of this user matches $1 or pgrep cannot say; 1 when none does.
process_running() {
  local rc=0
  pgrep -u "$(id -u)" -f "$1" >/dev/null 2>&1 || rc=$?
  [[ $rc -ne 1 ]]
}

quit_panelpro() {
  local deadline=$((SECONDS + STEP_QUIT_WAIT)) helper
  jmri_up || { echo "PanelPro is not running"; return 0; }
  # why: osascript's tell starts an application that is not running, so it is sent only while the shared pattern
  # (HART_JMRI_APP) matches and neither CATS nor another JMRI app does: then the match is PanelPro
  if process_running "$OTHER_JMRI_PROCESS" || process_running "$CATS_PROCESS"; then
    stop "CATS or a JMRI application other than PanelPro is running (DecoderPro or DispatcherPro): quit it first"
  fi
  process_running "$HART_JMRI_APP" || { echo "PanelPro is not running"; return 0; }
  echo "Quitting PanelPro (never storing; waiting up to ${STEP_QUIT_WAIT} s)"
  # why: osascript waits for the quit's reply, which a Store dialog holds back; it runs aside and is stopped after
  osascript -e 'tell application "PanelPro" to quit' >/dev/null 2>&1 &
  helper=$!
  while jmri_up; do
    if (( SECONDS >= deadline )); then
      kill "$helper" 2>/dev/null || true
      wait "$helper" 2>/dev/null || true
      stop "PanelPro is still running after ${STEP_QUIT_WAIT} s: a Store dialog is probably up. Answer it yourself, then run make mac-launch again."
    fi
    sleep "$(_pp_poll 1)"
  done
  wait "$helper" 2>/dev/null || true
  echo "PanelPro quit"
}

install_tables() {
  local src="$1" dest="$PP_USER_FILES/tables.xml" stamp="$PP_USER_FILES/.tables_deployed.sha256"
  local kept="$PP_USER_FILES/tables.xml.mac-launch.bak" pulled store
  # why: R1; an unpulled Store replaced under HART_OVERWRITE_PROFILE_TABLES=1 goes where make tables-pull keeps Stores,
  # since the one backup below is written over by the next run
  if HART_OVERWRITE_PROFILE_TABLES=0 profile_tables_unpulled "$src" "$PP_USER_FILES"; then
    pulled="$(hart_pulled_dir)" || stop "no folder for pulled Stores; tables.xml not replaced"
    store="$(hart_keep_store "$dest" "$pulled" mac none)" || stop "could not keep the Store; tables.xml not replaced"
    echo "kept the unpulled Store in $store"
  fi
  if [[ -f "$dest" ]] && ! cmp -s "$src" "$dest"; then
    { cp -p "$dest" "$kept" && cmp -s "$dest" "$kept"; } || stop "could not keep $dest in $kept; tables.xml not replaced"
    echo "kept the replaced tables.xml in $kept"
  fi
  cp -f "$src" "$dest"
  shasum -a 256 "$dest" | cut -d' ' -f1 >"$stamp"
  echo "tables.xml -> $dest"
}

main() {
  local here main_dir branch tables sha
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
  source "$here/tools/hosts/profile_tables_guard.sh"
  main_dir="$(hart_main_checkout "$here")"
  [[ "$main_dir" == "$here" ]] || stop "run make mac-launch in the main checkout ($main_dir), not in $here"
  ROOT="$main_dir"
  source "$ROOT/tools/hosts/panelpro_session.sh"
  refuse_hart_tables "start PanelPro"
  refuse_unrestored_profile "start PanelPro"
  pp_profile
  # why: ship_mac.sh installs into ~/JMRI_UserFiles by name; a profile on another folder would get half an install
  local uf_real
  uf_real="$(cd "$PP_USER_FILES" 2>/dev/null && pwd -P)" || uf_real=""
  [[ -n "$uf_real" && "$uf_real" == "$(cd "$HOME/JMRI_UserFiles" 2>/dev/null && pwd -P)" ]] \
    || stop "the profile's user files folder is $PP_USER_FILES; ship_mac.sh installs into $HOME/JMRI_UserFiles"

  # 1. CATS, the branch
  if cats_running; then
    stop "CATS is running (or the check cannot tell): quit CATS first"
  fi
  if process_running "$OTHER_JMRI_PROCESS"; then
    stop "a JMRI application other than PanelPro is running (DecoderPro or DispatcherPro): quit it first"
  fi
  branch="$(git -C "$ROOT" symbolic-ref --short -q HEAD || true)"
  [[ "$branch" == main ]] || stop "the main checkout is on ${branch:-a detached HEAD}, not main"
  # 2. the operating flag, any holder; an answer other than "clear" counts as set
  local flag_rc=0
  "$ROOT/tools/hosts/operating.sh" status >/dev/null 2>&1 || flag_rc=$?
  [[ $flag_rc -eq 1 ]] || stop "the operating flag is set or unreadable (tools/hosts/operating.sh status): PanelPro is not started while the layout has a holder"

  git -C "$ROOT" fetch -q origin main || stop "git fetch origin main failed"
  if [[ "$DRY" == 1 ]]; then
    git -C "$ROOT" merge-base --is-ancestor HEAD origin/main || stop "main does not fast-forward to origin/main"
    TMP_TABLES="$(mktemp "${TMPDIR:-/tmp}/mac_launch_tables.XXXXXX")"
    trap 'rm -f "$TMP_TABLES"' EXIT
    git -C "$ROOT" show "origin/main:$TABLES_REL" >"$TMP_TABLES" || stop "origin/main has no $TABLES_REL"
    tables="$TMP_TABLES"
  else
    git -C "$ROOT" merge --ff-only -q origin/main || stop "git merge --ff-only origin/main failed (see git's message above)"
    tables="$ROOT/$TABLES_REL"
  fi
  [[ -f "$tables" ]] || stop "$TABLES_REL is missing"

  # 3. the Store check
  if profile_tables_unpulled "$tables" "$PP_USER_FILES"; then
    stop "a Store has not been pulled: run make tables-pull ($PP_USER_FILES/tables.xml changed since the last install; HART_OVERWRITE_PROFILE_TABLES=1 replaces it, keeping it in the pulled Stores folder)"
  fi

  sha="$(shasum -a 256 "$tables" | cut -d' ' -f1)"
  if [[ "$DRY" == 1 ]]; then
    echo "DRY=1: every check passed; would install tables.xml $sha from $(git -C "$ROOT" rev-parse --short origin/main)"
    echo "MQTT broker the profile connects to:"
    "$PY" "$PP_PROFILE_PY" mqtt-brokers --profile "$PROFILE_XML" | sed 's/^/  /' \
      || stop "could not read the profile's MQTT connection"
    return 0
  fi

  # 4. quit, then the Store check again (a Store made while the checks ran)
  quit_panelpro
  if profile_tables_unpulled "$tables" "$PP_USER_FILES"; then
    stop "PanelPro stored tables.xml before it quit: run make tables-pull; PanelPro is left closed"
  fi
  # 5. install
  install_tables "$tables"
  bash "$ROOT/tools/hosts/deploy/ship_mac.sh" || stop "ship_mac.sh failed; PanelPro is left closed"
  # 6. what it will connect to, then start
  echo "MQTT broker the profile connects to:"
  "$PY" "$PP_PROFILE_PY" mqtt-brokers --profile "$PROFILE_XML" | sed 's/^/  /' \
    || stop "could not read the profile's MQTT connection; PanelPro is left closed"
  echo "commit: $(git -C "$ROOT" rev-parse --short HEAD)  tables.xml sha256: $sha"
  open -a "$JMRI_HOME/PanelPro.app"
  echo "PanelPro started"
}

# why: the merge may rewrite this file while it runs; bash reads a script as it goes, so all of it is one line's call
main "$@"; exit $?
