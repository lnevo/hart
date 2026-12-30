#!/usr/bin/env bash
# gate.sh's CI question (sourced by gate.sh after common.sh, never run), as a function a test can call with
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
