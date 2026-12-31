#!/usr/bin/env bash
# Deploy step 4: send the Pi's package (rsync, delta) and apply it there (apply_hart_package_local.sh), then start
# PanelPro again if it was quit for this deploy. Every check was made by gate.sh.
#
# Usage: ship_pi.sh [--dry-run] STAGED_PI_DIR     (the pi/ folder stage.sh built)
#   --dry-run  rsync -n --stats only: no drop folder, no apply
# Before the rsync JMRI on the Pi is quit (pi_quit_for_deploy in common.sh; JMRI left running stops the deploy), and
# right before the apply the Pi's files are checked and pulled once, so no late save is replaced (R1);
# PanelPro quit for this deploy comes back also when this step fails.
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
  deploy_phase_end "$?"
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

# The gate ran before this step: a Store or an Operations save made since then would be replaced (R1). So JMRI on the
# Pi is quit first, before anything is sent (pi_quit_for_deploy; the entry point has done it already and exports
# HART_PI_QUIT_DONE=1), then the package is sent, then the Pi's files are asked about once and pulled if they changed,
# then the apply. A stop removes the drop (on_exit); PanelPro quit for this deploy comes back.
[[ "${HART_PI_QUIT_DONE:-0}" == 1 ]] || pi_quit_for_deploy

echo "Deploy → Pi ($PI_HOST) via rsync..."
# Each phase is a row in the step-timings log (deploy_phase, timing.sh) in a run that holds the deploy lock.
deploy_phase pi-rsync
PI_DROP="/tmp/hart-deploy.dry-run"
if [[ "$DRY_RUN" -eq 0 ]]; then
  PI_DROP="$(ssh_pi "mktemp -d /tmp/hart-deploy.XXXXXX")"
  DROP_PENDING=1
fi
push_rsync "$STAGE" "${PI_HOST}:${PI_DROP}/"
if [[ "$DRY_RUN" -eq 0 ]]; then
  deploy_phase pi-recheck
  check_pi_unpulled
  # The owner may have taken the layout during the transfer: PanelPro's restart is refused then, so apply nothing.
  "$ROOT/tools/hosts/operating.sh" guard "applying the package on the Pi" || exit $?
  deploy_phase pi-apply
  DROP_PENDING=0   # the apply removes the drop itself
  # JMRI_USERFILES: the apply installs where the panel paths and the stamp say (HART_PI_USERFILES).
  # HART_PI_PROFILE: the profile whose saved panel window sizes it sets (load_env.sh).
  ssh_pi "HART=${PI_DROP} JMRI_USERFILES='${PI_USERFILES}' HART_PI_PROFILE='${HART_PI_PROFILE}' HART_OVERWRITE_OPS=${HART_OVERWRITE_OPS} bash ${PI_DROP}/cats/scripts/pi/apply_hart_package_local.sh"
fi
echo "Pi deploy done."
deploy_phase pi-restart
PI_STEP=0
pi_restart_if_due
