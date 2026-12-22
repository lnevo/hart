#!/usr/bin/env bash
# gate.sh's two CI questions (sourced by gate.sh after common.sh, never run), as functions a test can call with
# DO_PI, DO_WIN, DRY_RUN, PY and DEPLOY_COMMIT set: tools/hosts/tests/test_deploy_gate_functions.py.

# G0c: main is not red. ci_pass.py --main-red decides and prints the line; only its exit 4 (the commit's push run of
# check.yml on main finished red) stops the deploy, before any ssh. Any other exit, a crash included, goes on; when
# the script did not end with its verdict (another exit, or no line), the gate says so in a line of its own. A
# deploy or dry run to the Pi or Windows asks; a redeploy, --check-only, --stage-only and the Mac alone do not.
# A real deploy to the Pi or Windows first waits for that run to finish (ci_wait.py, owner decisions D1214-1fbf and
# D1222-9584: make land returns at the merge, so main's run may still be going): a pending run is waited for up to
# HART_CI_WAIT_MINUTES (30), then a run still going stops it; a dry run never waits.
main_not_red() {
  local line rc=0 check=("$DEPLOY_STEPS_DIR/ci_pass.py" --main-red)
  if [[ ( "$DO_PI" -eq 1 || "$DO_WIN" -eq 1 ) && "$DRY_RUN" -eq 0 ]]; then check=("$DEPLOY_STEPS_DIR/ci_wait.py"); fi
  line="$("$PY" "${check[@]}" --commit "$DEPLOY_COMMIT")" || rc=$?
  if [[ "$rc" -eq 4 ]]; then echo "$line" >&2; return 1; fi
  [[ -z "$line" ]] || echo "$line"
  if [[ "$rc" -ne 0 || -z "$line" ]]; then
    echo "main red check: ${check[*]##*/} exited $rc without its verdict (see any error above); not blocking"
  fi
}

# g4_covered_by_ci: 0 when CI's full check.sh pass covers the commit shipped (ci_pass.py), so G3's audit and G4's
# regeneration are skipped; 1 otherwise. It prints which way it went. Only a real deploy to the Pi or Windows asks
# (the one run that held its commit to origin/main); a dry run, --stage-only and the Mac alone run both and need no
# network.
g4_covered_by_ci() {
  if [[ ( "$DO_PI" -eq 0 && "$DO_WIN" -eq 0 ) || "$DRY_RUN" -eq 1 ]]; then
    echo "ran G4: a dry run, a staging run or the Mac alone does not ask CI"
    return 1
  fi
  local verdict ci_rc=0
  verdict="$("$PY" "$DEPLOY_STEPS_DIR/ci_pass.py" --commit "$DEPLOY_COMMIT")" || ci_rc=$?
  case "$ci_rc" in
    0) echo "$verdict"; return 0 ;;
    1|3) echo "${verdict:-ran G4: the CI pass check said no and gave no reason (exit $ci_rc)}"; return 1 ;;
    *) echo "ran G4: the CI pass check failed (exit $ci_rc)${verdict:+: $verdict}"; return 1 ;;
  esac
}
