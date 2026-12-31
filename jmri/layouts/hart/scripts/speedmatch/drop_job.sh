#!/usr/bin/env bash
# Copy a job file made by make_job.py to the Pi's jmri_cmd_watcher. The job only STARTS in
# JMRI (the watcher answers "started"); its log on the Pi fills as it runs and ends with END.
#
#   drop_job.sh JOBFILE [--force]  send it; refuses while a runner is still active
#   drop_job.sh --fetch LOG [DIR]  copy a log from the Pi into DIR (default .)
#   drop_job.sh --kill             ask a running job to stop (it sets its own throttle to 0)
#
# A runner (steps or move) creates /tmp/speedrun.active when it starts and removes it when
# it ends. --force overrides that check: use it only after the log shows END (a JMRI crash
# can leave the file behind). A kill flag (/tmp/speedrun.kill) is never removed here: the
# operator removes it (ssh pi rm /tmp/speedrun.kill) once the runner has ended.
#
# Sending a job sets the operating flag (tools/hosts/operating.sh on --by speedmatch) before the
# job starts, so no agent deploys to the Pi or Windows or quits PanelPro there while trains move. Clear it
# once the run is over (the log shows END, or after --kill): the owner runs tools/hosts/operating.sh off --by speedmatch
# (agents are refused); this script clears it itself only when the job does not start.
# No job while another Yardmaster (owner or agent) holds the flag (wiki/rulings.toml, the Yardmaster).
set -euo pipefail
# Hosts: environment, hart.env, default. Sourced first, so hart.env cannot move ROOT. If the repo or
# load_env.sh is not found, warn and use "pi": --kill and usage must still work.
ROOT="$(cd "$(dirname "$0")" && git rev-parse --show-toplevel 2>/dev/null || true)"
if [[ -n "$ROOT" && -f "$ROOT/tools/env/load_env.sh" ]]; then
  source "$ROOT/tools/env/load_env.sh"
else
  echo "drop_job.sh: tools/env/load_env.sh not found; using host ${HART_PI_SSH:-pi}" >&2
fi
PI_HOST="${HART_PI_SSH:-pi}"
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=15)
ssh_pi() { ssh "${SSH_OPTS[@]}" "$PI_HOST" "$@"; }
usage() { sed -n '2,16p' "$0"; }

case "${1:-}" in
  --kill) ssh_pi 'touch /tmp/speedrun.kill'; echo "kill flag set; the runner stops its loco at speed 0 and ends. Remove the flag afterwards: ssh $PI_HOST rm /tmp/speedrun.kill"; exit 0 ;;
  --fetch) [[ -n "${2:-}" ]] || { usage; exit 2; }
    scp -q "${SSH_OPTS[@]}" "$PI_HOST:$2" "${3:-.}/"; echo "copied $2"; exit 0 ;;
  ""|-h|--help) usage; exit 0 ;;
esac
JOB="$1"
FORCE="${2:-}"
[[ -f "$JOB" ]] || { echo "no such job file: $JOB" >&2; exit 1; }
STAMPED="$(mktemp)"   # the job as sent: the watcher runs only a stamped job (tools/hosts/jmri_cmd_stamp.py)
ANSWER="$(mktemp)"
CLEAR_FLAG=0   # 1 while a flag this run set is cleared again if the job is never handed over
on_exit() {
  local rc=$?
  rm -f "$STAMPED" "$ANSWER"
  if [[ "$CLEAR_FLAG" -eq 1 && "$rc" -ne 0 ]]; then
    "$OPERATING" off --by speedmatch >/dev/null && echo "operating flag cleared: the job did not start" >&2
  fi
  [[ "$SHARED" -eq 0 ]] || ssh_mux_close
}
SHARED=0
trap on_exit EXIT
# every call below goes over one ssh connection (ssh_mux_open); a dead one is noticed in 15 s, not left to hang
if [[ -n "$ROOT" && -f "$ROOT/tools/hosts/deploy/common.sh" ]]; then
  source "$ROOT/tools/hosts/deploy/common.sh"
  DO_PI=1
  SSH_OPTS+=(-o ServerAliveInterval=5 -o ServerAliveCountMax=3)
  SHARED=1
  ssh_mux_open
fi
# one call: line 1 names the files that are there, the rest is what the active runner's marker says
facts="$(ssh_pi 'for f in jmri_watcher.ready jmri_cmd.py speedrun.kill speedrun.active; do if test -f /tmp/$f; then printf "%s " $f; fi; done; echo; if test -f /tmp/speedrun.active; then cat /tmp/speedrun.active; fi')" || facts=""
there=" ${facts%%$'\n'*} "
runner="${facts#"${facts%%$'\n'*}"}"
[[ "$there" == *" jmri_watcher.ready "* ]] || { echo "jmri_cmd_watcher is not running on $PI_HOST (JMRI up?)" >&2; exit 1; }
if [[ "$there" == *" jmri_cmd.py "* ]]; then
  echo "another command is already waiting in /tmp/jmri_cmd.py on $PI_HOST" >&2; exit 1
fi
if grep -q speedrun.active "$JOB"; then
  if [[ "$there" == *" speedrun.kill "* ]]; then
    echo "/tmp/speedrun.kill exists on $PI_HOST: the new runner would stop at once. Once the old runner has ended, remove it: ssh $PI_HOST rm /tmp/speedrun.kill" >&2; exit 1
  fi
  if [[ "$there" == *" speedrun.active "* && "$FORCE" != "--force" ]]; then
    echo "a runner is still active on $PI_HOST (${runner#$'\n'}). Wait for END in its log, or --force after it shows END." >&2; exit 1
  fi
fi
# the layout is in use from here: no host deploy or Pi PanelPro quit until the run is over. Not during
# the owner's session; and a flag set here is cleared again if the job is never handed over.
OPERATING="${ROOT:+$ROOT/tools/hosts/operating.sh}"
if [[ -n "$OPERATING" && -x "$OPERATING" ]]; then
  state="$("$OPERATING" status || true)"
  if [[ "$state" == operating:* && "$state" != *"by=speedmatch "* ]]; then
    echo "the layout has another Yardmaster ($state): no speed-matching job until it is released" >&2; exit 1
  fi
  if [[ "$state" != operating:* ]]; then
    # why: another Yardmaster can take the flag between status and on; "already set" is then not our claim, so the
    # job is refused and their flag is never cleared (CLEAR_FLAG)
    claim="$("$OPERATING" on --by speedmatch "speed matching job $(basename "$JOB")")"
    echo "$claim"
    if [[ "$claim" != "operating flag set:"* ]]; then
      echo "the layout has another Yardmaster (the flag was taken first: $claim): no speed-matching job" >&2; exit 1
    fi
    CLEAR_FLAG=1
  fi
else
  echo "drop_job.sh: tools/hosts/operating.sh not found; no job is sent without the operating flag" >&2; exit 1
fi
# a forced drop clears the old runner's marker only now: every refusal above leaves it in place
if grep -q speedrun.active "$JOB" && [[ "$FORCE" == "--force" ]]; then ssh_pi 'rm -f /tmp/speedrun.active'; fi
python3 "$ROOT/tools/hosts/jmri_cmd_stamp.py" drop_job "$JOB" "$STAMPED"
# remove the old answer, then copy to a temp name; the rename below means the watcher never runs a half-copied file
ssh_pi 'rm -f /tmp/jmri_cmd.out && cat > /tmp/jmri_cmd.py.tmp' <"$STAMPED"
# the rename may complete on the Pi while ssh drops before it answers, and the job may then start: from here the flag
# stays, whatever happens (a failed copy above still clears it)
CLEAR_FLAG=0
# wait_for SECONDS: the Pi's side of the wait, polling there: the answer, or exit 75 when none came
wait_for() { printf 'i=0; while test $i -lt %d; do if test -f /tmp/jmri_cmd.out; then exec cat /tmp/jmri_cmd.out; fi; sleep 1; i=$((i + 1)); done; exit 75' "$1"; }
end=$((SECONDS + 60))
rc=0
ssh_pi "mv /tmp/jmri_cmd.py.tmp /tmp/jmri_cmd.py || exit; echo renamed; $(wait_for 60)" >"$ANSWER" || rc=$?
[[ "$(head -n 1 "$ANSWER")" == renamed ]] || exit "$((rc ? rc : 1))"
if [[ "$rc" -eq 0 ]]; then tail -n +2 "$ANSWER"; exit 0; fi
# the connection was lost after the rename: only the answer is asked for again, the job is never sent twice
while [[ "$rc" -ne 75 && "$SECONDS" -lt "$end" ]]; do
  sleep 1
  rc=0
  ssh_pi "$(wait_for "$((end > SECONDS ? end - SECONDS : 1))")" >"$ANSWER" || rc=$?
  if [[ "$rc" -eq 0 ]]; then cat "$ANSWER"; exit 0; fi
done
echo "no answer from the watcher within 60 s" >&2
exit 1
