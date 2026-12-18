#!/usr/bin/env bash
# Deploy step 4: send the Pi's package (rsync, delta) and apply it there (apply_hart_package_local.sh), then start
# PanelPro again if it was quit for this deploy. Every check was made by gate.sh.
#
# Usage: ship_pi.sh [--dry-run] STAGED_PI_DIR     (the pi/ folder stage.sh built)
#   --dry-run  rsync -n --stats only: no drop folder, no apply
# Right before the apply JMRI on the Pi is quit (pi_quit_panelpro.sh --for-deploy) and the Pi's files are checked and
# pulled once, so no late save is replaced (R1); PanelPro quit for this deploy comes back also when this step fails.
# Run alone it repeats the gate's host checks (the Pi answers over ssh, nothing unpulled on it); the entry point
# exports HART_GATED=1 once gate.sh has passed in the same run, and they are not asked twice.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
DO_PI=1
STAGE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    -*) echo "ship_pi.sh: unknown option: $1" >&2; exit 1 ;;
    *) [[ -z "$STAGE" ]] || { echo "ship_pi.sh: one folder only" >&2; exit 1; }; STAGE="$1" ;;
  esac
  shift
done
[[ -d "$STAGE" ]] || { echo "Usage: ship_pi.sh [--dry-run] STAGED_PI_DIR" >&2; exit 1; }
deploy_facts
refuse_before_changing
# run alone, the gate's origin/main check too (G0b, check_on_main)
if [[ "${HART_GATED:-0}" != 1 && "$DRY_RUN" -eq 0 ]]; then
  check_on_main || exit 1
fi

PI_STEP=0   # 1 until the Pi step is done: PanelPro quit for this deploy comes back on any way out
DROP_PENDING=0   # 1 while the Pi holds an unapplied drop (PI_DROP): any way out before the apply removes it
on_exit() {
  if [[ "$PI_STEP" -eq 1 ]]; then
    PI_STEP=0
    pi_restart_if_due
  fi
  [[ "$DROP_PENDING" -eq 0 ]] || ssh_pi "rm -rf '$PI_DROP'" || true
  ssh_mux_close
}
trap on_exit EXIT
ssh_mux_open
if [[ "${HART_GATED:-0}" != 1 && "$DRY_RUN" -eq 0 ]]; then
  preflight_hosts
  check_pi_unpulled
fi
PI_STEP=1

push_rsync() {
  local stage="$1"
  local dest="$2" # user@host:/path/
  local flags=(-az --exclude '.DS_Store' --exclude '._*')
  if [[ "$DRY_RUN" -eq 1 ]]; then
    flags+=(-n --stats)
  fi
  rsync "${flags[@]}" -e "ssh ${PI_SSH_OPTS[*]}" "$stage/" "$dest"
}

echo "Deploy → Pi ($PI_HOST) via rsync..."
PI_DROP="/tmp/hart-deploy.dry-run"
if [[ "$DRY_RUN" -eq 0 ]]; then
  PI_DROP="$(ssh_pi "mktemp -d /tmp/hart-deploy.XXXXXX")"
  DROP_PENDING=1
fi
push_rsync "$STAGE" "${PI_HOST}:${PI_DROP}/"
if [[ "$DRY_RUN" -eq 0 ]]; then
  # The gate ran before the rsync: a Store or an Operations save made since then would be replaced (R1). So JMRI on
  # the Pi is quit first (the JMRI app on the profile that the quit script can reach: nothing can be saved after it), then the Pi's files
  # are asked about once and pulled if they changed, then the apply. A stop removes the drop (on_exit); PanelPro
  # quit for this deploy comes back.
  if [[ "${HART_DISCARD_PI_CHANGES:-0}" != "1" ]]; then   # why: a discard replaces what the Pi holds, so nothing is pulled
    quit_rc=0
    bash "${HART_AUTOPULL_QUIT:-$ROOT/tools/hosts/pi_quit_panelpro.sh}" --for-deploy || quit_rc=$?
    case "$quit_rc" in
      0) ;;
      2) echo "Note: JMRI on the Pi could not be quit by the script (CATS or no command watcher; see above); it is left running, as before, and the Pi's files are still checked." >&2 ;;
      3) exit 3 ;;   # why: the owner holds the layout; the quit script said so, as the operating guard below does
      *) pi_stop "STOP: could not quit JMRI on the Pi (tools/hosts/pi_quit_panelpro.sh --for-deploy exited $quit_rc), so nothing was applied." ;;
    esac
  fi
  check_pi_unpulled
  # The owner may have taken the layout during the transfer: PanelPro's restart is refused then, so apply nothing.
  "$ROOT/tools/hosts/operating.sh" guard "applying the package on the Pi" || exit $?
  DROP_PENDING=0   # the apply removes the drop itself
  # JMRI_USERFILES: the apply installs where the panel paths and the stamp say (HART_PI_USERFILES).
  # HART_PI_PROFILE: the profile whose saved panel window sizes it sets (load_env.sh).
  ssh_pi "HART=${PI_DROP} JMRI_USERFILES='${PI_USERFILES}' HART_PI_PROFILE='${HART_PI_PROFILE}' HART_OVERWRITE_OPS=${HART_OVERWRITE_OPS} bash ${PI_DROP}/cats/scripts/pi/apply_hart_package_local.sh"
fi
echo "Pi deploy done."
PI_STEP=0
pi_restart_if_due
