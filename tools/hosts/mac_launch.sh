#!/usr/bin/env bash
# make mac-launch (owner only): bring the Mac's PanelPro up on the latest main.
#
# Starting PanelPro on the Mac connects to the live Pi MQTT broker: the live profile has an enabled MQTT connection.
# The agent guards (.claude/hooks/main_guard.py, subagent_guard.py) refuse this script and the make target.
#
# Run it in the main checkout. Every refusal comes before anything changes:
#   1. CATS runs (hartlib's running check, then CATS alone); the main checkout is not on branch main
#   2. the operating flag is set, any holder (tools/hosts/operating.sh status)
#   then: git fetch, git merge --ff-only origin/main in the main checkout only (git refuses by itself when the merge
#   would touch a changed file; a dirty checkout is fine otherwise; worktrees are separate folders and stay as they are)
#   3. a Store has not been pulled (profile_tables_unpulled with the .tables_deployed.sha256 stamp, ADR-029);
#      HART_OVERWRITE_PROFILE_TABLES=1 overrides it once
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
TABLES_REL="jmri/layouts/hart/output/tables.xml"

stop() {
  echo "mac-launch: STOP: $*" >&2
  exit 1
}

# 0 while CATS runs or the check cannot say; 1 when it does not. hartlib's check first (any JMRI app or CATS); only
# when that finds one is CATS asked for alone, since a running PanelPro is quit below.
cats_running() {
  local rc=0
  pp_jmri_running || return 1
  pgrep -u "$(id -u)" -f "$CATS_PROCESS" >/dev/null 2>&1 || rc=$?
  [[ $rc -ne 1 ]]
}

quit_panelpro() {
  local deadline=$((SECONDS + STEP_QUIT_WAIT)) helper
  pp_jmri_running || { echo "PanelPro is not running"; return 0; }
  echo "Quitting PanelPro (never storing; waiting up to ${STEP_QUIT_WAIT} s)"
  # why: osascript waits for the quit's reply, which a Store dialog holds back; it runs aside and is stopped after
  osascript -e 'tell application "PanelPro" to quit' >/dev/null 2>&1 &
  helper=$!
  while pp_jmri_running; do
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
  local kept="$PP_USER_FILES/tables.xml.mac-launch.bak"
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
    stop "a Store has not been pulled: run make tables-pull ($PP_USER_FILES/tables.xml changed since the last install; HART_OVERWRITE_PROFILE_TABLES=1 replaces it, keeping it as tables.xml.mac-launch.bak)"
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
