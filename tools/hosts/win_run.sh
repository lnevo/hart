#!/usr/bin/env bash
# Run a repo command (checks, tests, builds) on the Windows box's WSL Ubuntu instead of the Mac,
# to spare the Mac's CPU (8 cores, often busy). Output streams back; the exit code is the command's.
#
#   tools/hosts/win_run.sh [--ref REF] [--keep] [--] COMMAND...
#   make remote CMD="./factory/check.sh"
#
# REF defaults to the current branch. The Windows clone (~/hart in WSL) fetches from GitHub; a commit origin lacks
# goes along inside the run's script as a git bundle of what it adds to origin/main (the bundle block), so an
# unpushed commit runs too, and refuses while this checkout has uncommitted or untracked files. Each run gets its own worktree under
# ~/wt there, with the gitignored mirrors (media, ops/car-cards, ops/hart-ops/.venv) linked and
# every submodule checked out, so runs from several agents do not collide.
# Every run's whole output is saved on the Mac in <cache>/remote-logs (the newest WIN_RUN_KEEP_LOGS, default 20),
# with the remote's stderr merged into stdout; the run ends with its failed jobs, then "log: <path> (failed: <jobs>)".
# --keep leaves that worktree for a look afterwards. Python is ~/.cache/hart/venv-<version> (the commit's .python-version,
# built by tools/hosts/remote/setup_wsl_python.sh), kept at the commit's requirements.txt.
# A long command is shown cut in the status lines; WIN_RUN_VERBOSE=1 shows it whole (WIN_RUN_SHOW_CHARS sets the cut, default 160).
#
# Not for: make panelpro-test, screenshots, deploys, or anything that reads the Mac's
# JMRI_UserFiles. Refuses while the operating flag is set: agents do nothing on that box then (R74).
# Exit 3 means the box could not be used (flag set, unreachable, setup failed): run the command on the Mac.
# No cores are held back for CATS (R74): WSL's CPUs are what processors= in %USERPROFILE%\.wslconfig gives it.
# At most WIN_RUN_SLOTS runs at once from this Mac: a run waits for a free slot /tmp/hart-remote.lock.N (the mac lock block).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
source "$ROOT/tools/env/load_env.sh"
source "$ROOT/tools/hosts/profile_tables_guard.sh"     # hart_cache_dir: the Mac's folder of run logs
source "$ROOT/factory/pipeline/step_timings.sh"        # step_timings_open: the log wait_row writes its row to
WIN="${HART_WIN_SSH:?HART_WIN_SSH is not set}"
PORT="${HART_WIN_SSH_PORT:-2222}"
DISTRO="${HART_WIN_WSL_DISTRO:-Ubuntu-24.04}"

ref="" keep=0 print_script=0 bundle_lines=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --ref) ref="${2:?--ref needs a value}"; shift 2 ;;
    --keep) keep=1; shift ;;
    --print-script) print_script=1; shift ;;   # print what would run on Windows (sha = this HEAD) and stop: for tests
    --) shift; break ;;
    -h|--help) sed -n '2,21p' "$0"; exit 0 ;;
    -*) echo "win_run.sh: unknown option $1" >&2; exit 2 ;;
    *) break ;;
  esac
done
[[ $# -gt 0 ]] || { echo "win_run.sh: no command given (try --help)" >&2; exit 2; }

# --- stamp name (tests run this block alone)
# stamp_name GITDIR REF SHA prints the name REF's run logs start with: "main" for main, else the branch name with
# every character but letters, digits, - and _ made _, cut to 60, and the first 10 hex of git's hash of the full name
# (so a/b and a_b get two names); REF that names no local or remote-tracking branch (a commit, a tag, HEAD~1) gives
# SHA.
stamp_name() {
  local branch="" safe LC_ALL=C     # bytes, not the locale's letters: é is two _, as on every machine
  if git -C "$1" show-ref --verify -q "refs/heads/$2"; then branch="$2"
  elif git -C "$1" show-ref --verify -q "refs/remotes/$2"; then branch="${2#*/}"
  fi
  if [[ -z "$branch" ]]; then
    [[ "$3" =~ ^[0-9a-f]{40}$ ]] || { echo "win_run.sh: $3 is not a commit sha (for $2's log name)" >&2; return 2; }
    echo "$3"; return 0
  fi
  if [[ "$branch" == main ]]; then echo main; return 0; fi
  safe="${branch//[^A-Za-z0-9_-]/_}"
  echo "${safe:0:60}-$(printf '%s' "$branch" | git hash-object --stdin | cut -c1-10)"
}
# --- end stamp name

# --- bundle (tests run this block alone)
# bundle_fetch GITDIR REF SHA prints the fetch lines the box runs for a commit origin lacks: a git bundle of what SHA
# adds to origin/main, base64 in a here-document of the run's own script (one ssh, each run its own file $wt.bundle),
# fetched into the shared clone under the clone's lock after origin/main, whose commits are the bundle's
# prerequisites; an EXIT trap removes the file until the run's own cleanup trap takes over, and a failed fetch ends
# the setup with exit 3 (run it on the Mac). A bundle over WIN_RUN_BUNDLE_MAX bytes (default 20000000) exits 3. REF must be a local branch or this checkout's HEAD (a bundle names a ref); else exit 2.
bundle_fetch() {
  local name tmp data
  name="$(git -C "$1" rev-parse --symbolic-full-name "$2" 2>/dev/null || true)"
  if [[ "$name" != refs/heads/* ]]; then
    [[ "$(git -C "$1" rev-parse HEAD)" == "$3" ]] || {
      echo "win_run.sh: $2 ($3) is not on origin and is not a local branch or HEAD; push it, or check it out" >&2
      return 2; }
    name=HEAD
  fi
  tmp="$(mktemp "${TMPDIR:-/tmp}/win_run.XXXXXX")"
  if ! git -C "$1" bundle create -q "$tmp" "$name" --not origin/main 2>/dev/null; then
    rm -f "$tmp"
    echo "win_run.sh: could not bundle $2 ($3) against origin/main; push it, or run the command on the Mac" >&2
    return 3
  fi
  local size max="${WIN_RUN_BUNDLE_MAX:-20000000}"
  size="$(wc -c <"$tmp" | tr -d ' ')"
  if [[ ! "$max" =~ ^[0-9]+$ ]] || (( size > max )); then
    rm -f "$tmp"
    echo "win_run.sh: the bundle of $2 is $size bytes, over WIN_RUN_BUNDLE_MAX ($max); push it, or run the command on the Mac" >&2
    return 3
  fi
  data="$(base64 <"$tmp" | tr -d '\n' | fold -w 76)"
  rm -f "$tmp"
  echo 'flock "$main/.git/win_run.lock" git -C "$main" fetch -q origin "+refs/heads/main:refs/remotes/origin/main"'
  echo 'bundle="$wt.bundle"'
  echo "trap 'rm -f \"\$bundle\"' EXIT"
  printf "base64 -d >\"\$bundle\" <<'HART_BUNDLE_END'\n%s\nHART_BUNDLE_END\n" "$data"
  printf 'flock "$main/.git/win_run.lock" git -C "$main" fetch -q "$bundle" %q || { rm -f "$bundle"; false; }\n' "$name"
  echo 'rm -f "$bundle"'
}
# --- end bundle

if [[ -z "$ref" ]]; then
  ref="$(git -C "$ROOT" rev-parse --abbrev-ref HEAD)"
  [[ "$ref" != HEAD ]] || ref="$(git -C "$ROOT" rev-parse HEAD)"
fi
if [[ $print_script -eq 0 ]]; then
# operating.sh status: 0 = set, 1 = clear. Anything else (broken, missing) counts as set: fail closed.
flag_rc=0
"$ROOT/tools/hosts/operating.sh" status >/dev/null 2>&1 || flag_rc=$?
if [[ $flag_rc -ne 1 ]]; then
  echo "win_run.sh: the operating flag is set (or unreadable, status $flag_rc), so the Windows box is left to CATS; run the command on the Mac." >&2
  exit 3
fi

# The commit to run: the branch's (or REF's), which origin must have.
sha="$(git -C "$ROOT" rev-parse --verify "$ref^{commit}")" || { echo "win_run.sh: unknown ref $ref" >&2; exit 2; }
if ! git -C "$ROOT" fetch -q origin; then
  echo "win_run.sh: could not fetch origin from the Mac; run the command on the Mac." >&2
  exit 3
fi
dirty="$(git -C "$ROOT" status --porcelain)"
if ! git -C "$ROOT" branch -r --contains "$sha" | grep . >/dev/null; then
  if [[ -n "$dirty" ]]; then
    echo "win_run.sh: $ref ($sha) is not on origin and this checkout has uncommitted or untracked files, which would not be sent; commit them (or run the command on the Mac)." >&2
    exit 2
  fi
  bundle_lines="$(bundle_fetch "$ROOT" "$ref" "$sha")" || exit $?
  echo "win_run.sh: $ref ($sha) is not on origin; it goes to Windows as a git bundle." >&2
elif [[ -n "$dirty" ]]; then
  echo "win_run.sh: note: uncommitted or untracked files here are not sent; the run uses $sha." >&2
fi
else
  sha="$(git -C "$ROOT" rev-parse HEAD)"
fi
stamps="$(stamp_name "$ROOT" "$ref" "$sha")" || exit 2

cmd="$(printf '%q ' "$@")"
# The command as the status lines show it: a long one (a bash -c script, a base64 bundle) is cut to its first
# WIN_RUN_SHOW_CHARS (default 160) characters and a count; WIN_RUN_VERBOSE=1 shows all of it. The cut text
# loses its \ " $ and backtick, so it is safe inside the remote script's double-quoted echo (%q leaves $( bare inside
# a $'...' section, so a short or verbose command needs this too). What runs is $cmd, whole.
show_max="${WIN_RUN_SHOW_CHARS:-160}"
if [[ "${WIN_RUN_VERBOSE:-0}" == 1 || ${#cmd} -le $show_max ]]; then
  cmd_shown="$(printf '%s' "$cmd" | tr -d '\\"$`')"
else
  cmd_shown="$(printf '%s' "${cmd:0:$show_max}" | tr -d '\\"$`') ... (+$(( ${#cmd} - show_max )) characters; WIN_RUN_VERBOSE=1 shows all)"
fi
run_id="$(date +%Y%m%d-%H%M%S)-$$"
# Concurrent runs allowed on the Windows box (WIN_RUN_SLOTS, default 2); each gets nproc/slots check.sh jobs.
slots="${WIN_RUN_SLOTS:-2}"
[[ "$slots" =~ ^[1-9][0-9]*$ ]] || { echo "win_run.sh: WIN_RUN_SLOTS must be a whole number above 0, got $slots" >&2; exit 2; }
# Seconds a run waits between looks at the slots on Windows (WIN_RUN_SLOT_POLL, default 10); no whole number above 0 gives 10.
slot_poll="${WIN_RUN_SLOT_POLL:-10}"
[[ "$slot_poll" =~ ^[1-9][0-9]*$ ]] || slot_poll=10
# The newest remote-run logs kept on the Mac (the log block, below).
keep_logs="${WIN_RUN_KEEP_LOGS:-20}"
[[ "$keep_logs" =~ ^[1-9][0-9]*$ ]] || { echo "win_run.sh: WIN_RUN_KEEP_LOGS must be a whole number above 0, got $keep_logs" >&2; exit 2; }

# The remote script goes over stdin to bash inside WSL, so no quoting passes through Windows' shell; the command
# itself reads /dev/null, or it would eat the rest of the script. Exit codes: a setup failure there is 3 (use the
# Mac); the command's own 3 or 255 becomes 1, so 3 and 255 always mean the box, never the command.
# The script is printed in parts (remote_script runs them in order); each part fills in this run's values ($sha,
# $run_id, $keep, $slots, $cmd) and escapes what the remote shell expands.
remote_setup() {   # the shell options, the worktree for $sha and its links and submodules; ends in the worktree
  cat <<EOF
set -euo pipefail
trap 'echo "win_run.sh: setup on Windows failed; run the command on the Mac." >&2; exit 3' ERR
export PATH="\$HOME/.local/bin:\$PATH"
main="\$HOME/hart" wt="\$HOME/wt/$run_id"
mkdir -p "\$HOME/wt"
# --- fetch (tests run this block alone)
# One fetch at a time into the shared clone: parallel runs would fight over its ref locks. origin/main comes too:
# check.sh's changed paths (factory/ci/changed_kind.py --git) are the diff from the merge base with it, and a stale
# copy lists every file main changed since. A commit origin lacks comes from the run's own bundle (the bundle block).
EOF
  if [[ -n "$bundle_lines" ]]; then
    printf '%s\n' "$bundle_lines"
  else
    echo "flock \"\$main/.git/win_run.lock\" git -C \"\$main\" fetch -q origin $sha \"+refs/heads/main:refs/remotes/origin/main\""
  fi
  cat <<EOF
# --- end fetch
git -C "\$main" worktree add -q --detach "\$wt" $sha
cleanup() {
  if [[ $keep -eq 1 ]]; then echo "win_run.sh: kept \$wt" >&2
  else git -C "\$main" worktree remove --force "\$wt" || echo "win_run.sh: warning: could not remove \$wt" >&2; fi
}
trap cleanup EXIT
# The links must not show as untracked (a dirty tree changes what some tests stage), as in factory/agent/worktree_mirrors.py.
exclude="\$(git -C "\$main" rev-parse --path-format=absolute --git-common-dir)/info/exclude"
for rel in media ops/car-cards ops/hart-ops/.venv; do
  grep -qxF "/\$rel" "\$exclude" 2>/dev/null || echo "/\$rel" >> "\$exclude"
  if [[ -e "\$main/\$rel" ]]; then ln -sfn "\$main/\$rel" "\$wt/\$rel"; fi
done
# Every submodule, borrowing objects from the main clone's copy when it has one (a new submodule it lacks).
git -C "\$wt" config -f .gitmodules --get-regexp '\.path\$' | while read -r _ sub; do
  if git -C "\$main/\$sub" rev-parse --git-dir >/dev/null 2>&1; then
    git -C "\$wt" submodule update --init -q --reference "\$main/\$sub" "\$sub"
  else
    git -C "\$wt" submodule update --init -q "\$sub"
  fi
done
cd "\$wt"
EOF
}
remote_ruff() {   # the ruff the commit pins, first on PATH
  cat <<EOF
# --- ruff (tests run this block alone)
# The ruff this commit pins (requirements.txt, read by factory/audit/check_ruff.py --pin), installed once per version in
# ~/.cache/hart/ruff/<version> with uv and put first on PATH: runs of commits that pin other versions never share an
# install. A commit from before the pin installs nothing. A failed install is a warning, not a setup failure: check.sh's
# ruff job then says which ruff it lacks, and any other command runs as before.
install_ruff() {   # <folder> <ruff==X>: into a temp folder, then moved into place, so a half install is never used
  [[ -x "\$1/bin/ruff" ]] && return 0
  rm -rf "\$1.tmp"
  uv pip install -q --target "\$1.tmp" "\$2" && mv "\$1.tmp" "\$1"
}
if [[ -f factory/audit/check_ruff.py ]]; then
  if want="\$(python3 factory/audit/check_ruff.py --pin 2>&1)"; then
    rdir="\$HOME/.cache/hart/ruff/\${want#ruff==}"
    mkdir -p "\$HOME/.cache/hart/ruff"
    if ( flock 8 && install_ruff "\$rdir" "\$want" ) 8>"\$HOME/.cache/hart/ruff/.lock" >&2; then
      export PATH="\$rdir/bin:\$PATH"
    else
      echo "win_run.sh: warning: could not install \$want into \$rdir; the ruff job will fail" >&2
    fi
  else
    echo "win_run.sh: warning: no ruff pin (\$want); the ruff job will fail" >&2
  fi
fi
# --- end ruff
EOF
}
remote_venv() {   # the repo's venv-<version> brought up to the commit's requirements.txt, first on PATH
  cat <<EOF
# --- venv (tests run this block alone)
# The venv is ~/.cache/hart/venv-<version> for the version in the commit's .python-version, built by
# tools/hosts/remote/setup_wsl_python.sh (make venv). A missing venv fails setup (exit 3). It follows the
# requirements.txt of the commit being run: when that file's sha256 differs from the one the venv last took, the
# venv's own python runs factory/repo/repo_python.py venv (what make venv runs: PyMuPDF without its dependencies,
# which 3.15 cannot install) under a lock, so two runs never install at once, and records the sha256. A failed install is a
# warning, not a setup failure: the job that needs a missing package then says which one.
venv="\$HOME/.cache/hart/venv-\$(tr -d '[:space:]' < .python-version)"
if [[ ! -x "\$venv/bin/python" ]]; then
  echo "win_run.sh: no \$venv; run tools/hosts/win_run.sh -- tools/hosts/remote/setup_wsl_python.sh" >&2
  exit 3
fi
export PATH="\$venv/bin:\$PATH"
if [[ -f requirements.txt ]]; then
  want_req="\$(sha256sum requirements.txt | cut -d' ' -f1)"
  req_stamp="\$venv/.requirements.sha256"
  if [[ "\$(cat "\$req_stamp" 2>/dev/null || true)" != "\$want_req" ]]; then
    mkdir -p "\$HOME/.cache/hart"
    rp=factory/repo/repo_python.py
    [[ -f "\$rp" ]] || rp=factory/agent/repo_python.py   # a commit from before the move
    if ( flock 8 && "\$venv/bin/python" "\$rp" venv --venv "\$venv" \
           && echo "\$want_req" > "\$req_stamp" ) 8>"\$HOME/.cache/hart/venv.lock" >&2; then
      echo "win_run.sh: \$venv now has this commit's requirements.txt" >&2
    else
      echo "win_run.sh: warning: could not install requirements.txt into \$venv; a job that needs a new package will fail" >&2
    fi
  fi
fi
# --- end venv
EOF
}
remote_slots() {   # a free run slot and the run's CHECK_MAX_JOBS
  cat <<EOF
# --- slots (tests run this block alone)
# At most $slots runs at once, each with its share of the CPUs: more runs only slow each other down. A run waits
# here for a free slot; the slot is held on fd 9 until the command ends.
got=""; waited=0
while [[ -z "\$got" ]]; do
  for i in \$(seq 0 $((slots - 1))); do
    exec 9>"\$main/.git/win_run.slot\$i"
    if flock -n 9; then got=\$i; break; fi
    exec 9>&-
  done
  if [[ -z "\$got" ]]; then
    if [[ \$waited -eq 0 ]]; then echo "win_run.sh: $slots runs already going on Windows; waiting for a free slot" >&2; fi
    waited=\$(( waited + $slot_poll )); sleep $slot_poll
  fi
done
# the Mac's wait_row reads this line from the run's log
if [[ \$waited -gt 0 ]]; then echo "win_run.sh: waited \$waited s for a Windows slot" >&2; fi
export CHECK_MAX_JOBS=\$(( \$(nproc) / $slots > 1 ? \$(nproc) / $slots : 2 ))
# --- end slots
EOF
}
remote_command() {   # the command itself, and its exit code
  cat <<EOF
trap - ERR
echo "win_run.sh: $sha on \$(hostname) (WSL, \$(nproc) CPUs, slot \$got of $slots, \$CHECK_MAX_JOBS jobs): $cmd_shown" >&2
set +e
$cmd </dev/null
rc=\$?
set -e
if [[ \$rc -eq 3 || \$rc -eq 255 ]]; then echo "win_run.sh: the command exited \$rc (reported as 1)" >&2; rc=1; fi
exit \$rc
EOF
}
remote_script() {   # the whole script, its parts in order
  remote_setup && remote_venv && remote_ruff && remote_slots && remote_command
}

if [[ $print_script -eq 1 ]]; then remote_script; exit 0; fi
# --- log (tests run this block alone)
# Every run's whole output (its stderr too) is saved, so a failed run never has to be repeated to see which job failed,
# even when the caller keeps only the last lines: <cache>/remote-logs/<stamp name>-<YYYYmmdd-HHMMSS>-<pid>.log, the
# newest WIN_RUN_KEEP_LOGS (default 20) kept. The run ends with every "--- <job> FAILED" line and, last, "log: <path>",
# with "(failed: <job>, ...)" (or "(failed: exit N, no job named)") after a failure, so even a caller's last line
# shows where to look and what failed. A log that cannot be written is a warning; the run goes on.
start_log() {   # <folder> <name>: prints the log's path, or nothing when it cannot be made
  mkdir -p "$1" 2>/dev/null && : >"$1/$2.log" 2>/dev/null && echo "$1/$2.log"
}
prune_logs() {   # <folder> <keep>: remove all but the newest <keep> .log files (names sort by time per ref; mtime here)
  local -a old=()
  local f
  while IFS= read -r f; do old+=("$f"); done < <(ls -1t "$1"/*.log 2>/dev/null | tail -n +"$(( $2 + 1 ))")
  if (( ${#old[@]} )); then rm -f -- "${old[@]}" || echo "win_run.sh: warning: could not prune old logs in $1" >&2; fi
}
end_log() {   # <log> [exit code]: the failed jobs it holds, then where it is, with those jobs or the exit code
  local failed
  failed="$(grep -E '^--- .* FAILED' "$1" || true)"
  [[ -n "$failed" ]] && echo "$failed"
  if [[ -n "$failed" ]]; then
    echo "log: $1 (failed: $(sed -E 's/^--- (.*) FAILED.*/\1/' <<<"$failed" | paste -sd, - | sed 's/,/, /g'))"
  elif [[ "${2:-0}" != 0 ]]; then echo "log: $1 (failed: exit $2, no job named)"
  else echo "log: $1"; fi
}
finish_log() {   # <log> <folder> <keep> [exit code]: on every exit of a logged run, a stopped one too
  end_log "$1" "${4:-0}"
  prune_logs "$2" "$3"
}
run_logged() {   # <log> <header> COMMAND...: remote_script into COMMAND, its stdout and stderr shown and appended to <log>;
  # returns COMMAND's exit code
  local rcs
  { set +e   # a subshell (the pipeline's left side): the failed command's code is reported, not acted on
    echo "$2"
    remote_script | "${@:3}" 2>&1
    r=${PIPESTATUS[1]}   # COMMAND's: read before any other command resets PIPESTATUS
    echo "win_run.sh: exit $r"
    exit "$r"
  } | tee -a "$1"
  rcs=("${PIPESTATUS[@]}")
  return "${rcs[0]}"
}
# --- end log
# --- mac lock (tests run this block alone)
# At most $slots remote runs at once from this Mac (WIN_RUN_SLOTS, the box's own limit), whoever starts them (the
# owner, a session, make ready). Each slot is the folder <WIN_RUN_LOCK>.<n> for n = 1 .. slots (default
# /tmp/hart-remote.lock.1 and .2), made with mkdir, holding an owner file "pid since-epoch ref". A run takes the first
# free slot and waits, with a line every minute, only when every slot is held. A slot whose owner file names a
# process that is gone (killed with no EXIT trap, SIGKILL) is stale at once; a slot with no owner file or pid (a
# holder killed between mkdir and the write) is stale only once older than WIN_RUN_LOCK_STALE seconds (default 2700).
# A stale slot is renamed away and cleared with a line. release_lock runs on every exit (the EXIT trap below) and
# removes only the slot this process holds.
lock_base="${WIN_RUN_LOCK:-/tmp/hart-remote.lock}"
lock_dir=""
lock_waited=0   # the seconds take_lock waited, for wait_row
claim_slot() {   # <folder> <ref>: 0 when mkdir made the slot for this process
  mkdir "$1" 2>/dev/null || return 1
  lock_dir="$1"
  echo "$$ $(date +%s) $2" >"$1/owner"
}
folder_time() {   # <folder>: its change time in epoch seconds (GNU stat -c, then BSD stat -f), else now
  local t
  t="$(stat -c %Y "$1" 2>/dev/null)" || t="$(stat -f %m "$1" 2>/dev/null)" || t=""
  [[ "$t" =~ ^[0-9]+$ ]] || t="$(date +%s)"
  echo "$t"
}
holder_gone() {   # <pid>: 0 when no process has that pid (kill -0 also fails on another user's live process)
  ! kill -0 "$1" 2>/dev/null && ! ps -p "$1" >/dev/null 2>&1
}
slot_stale() {   # <pid or ""> <age>: 0 when the holder is gone, or with no pid, when the slot is older than the limit
  if [[ "$1" =~ ^[1-9][0-9]*$ ]]; then holder_gone "$1"; else (( $2 > ${WIN_RUN_LOCK_STALE:-2700} )); fi
}
take_lock() {   # <ref>: returns once this process holds a slot, its folder in lock_dir
  local waited=0 i dir pid since age holders line
  while true; do
    holders=""
    for i in $(seq 1 "$slots"); do
      dir="$lock_base.$i"
      if claim_slot "$dir" "$1"; then lock_waited=$waited; return 0; fi
      line="$(cat "$dir/owner" 2>/dev/null || true)"
      read -r pid since _ <<<"$line" || true
      # no owner file (a holder killed between mkdir and the write): the folder's own time stands in
      [[ "$since" =~ ^[0-9]+$ ]] || since="$(folder_time "$dir")"
      age=$(( $(date +%s) - since ))
      if slot_stale "$pid" "$age"; then
        # clear it only if the owner is still the one judged stale, and by a rename, so a waiter that judged the
        # same slot stale cannot remove a claim another waiter has just made
        if [[ -d "$dir" && "$(cat "$dir/owner" 2>/dev/null || true)" == "$line" ]] && mv "$dir" "$dir.stale.$$" 2>/dev/null; then
          echo "win_run.sh: $dir is stale (holder ${pid:-none} gone, $(( age / 60 )) min old); cleared it" >&2
          rm -rf "$dir.stale.$$"
        fi
        if claim_slot "$dir" "$1"; then lock_waited=$waited; return 0; fi
      fi
      holders="$holders ${pid:-?} ($(( age / 60 )) min)"
    done
    if (( waited % ${WIN_RUN_LOCK_SAY:-60} == 0 )); then
      echo "win_run.sh: $(date +%H:%M) all $slots remote slots ($lock_base.N) are held:$holders; waiting" >&2
    fi
    sleep "${WIN_RUN_LOCK_POLL:-5}"
    waited=$(( waited + ${WIN_RUN_LOCK_POLL:-5} ))
  done
}
release_lock() {
  if [[ -n "$lock_dir" ]]; then rm -f "$lock_dir/owner"; rmdir "$lock_dir" 2>/dev/null || true; lock_dir=""; fi
}
# --- end mac lock
# --- wait row (tests run this block alone)
# wait_row LOG MAC_SECONDS: one "wait win-slot" row in the step-timings log (factory/pipeline/step_timings.sh's
# columns, the detail run=<HART_RUN_ID> when make ready set it, then host=<step_timings_host>): the seconds take_lock
# waited on the Mac plus those the slots block reported in LOG. The seconds also go into HART_RUN_WAITS, so make ready's step row leaves them out
# (factory/agent/run_progress.py). A record: nothing here fails the run.
wait_row() {
  local remote secs
  remote="$(grep -o 'win_run.sh: waited [0-9]* s for a Windows slot' "$1" 2>/dev/null | tail -n 1 | tr -dc '0-9')" || remote=""
  secs=$(( $2 + ${remote:-0} ))
  if [[ -n "${HART_RUN_WAITS:-}" ]]; then echo "$secs" >>"$HART_RUN_WAITS" 2>/dev/null || true; fi
  step_timings_open "$ROOT" wait 2>/dev/null || return 0
  [[ -n "${STEP_TIMINGS_LOG:-}" ]] || return 0
  local detail="${HART_RUN_ID:+run=$HART_RUN_ID}"
  detail="${detail}${STEP_TIMINGS_HOST:+${detail:+ }host=$STEP_TIMINGS_HOST}"
  printf '%s\twait\twin-slot\t%s\tok\t\t%s\t\t\t\t%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$secs" \
    "${STEP_TIMINGS_WORKTREE:-}" "$detail" >>"$STEP_TIMINGS_LOG" 2>/dev/null || true
  return 0
}
# --- end wait row
trap 'release_lock' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
take_lock "$ref"
# the wait row on every exit once a slot is held, so a stopped run's step row also leaves its slot wait out
trap 'wait_row /dev/null "$lock_waited"; release_lock' EXIT
logs="$(hart_cache_dir "$ROOT" remote-logs)"
log="$(start_log "$logs" "$stamps-$run_id")" || log=""
if [[ -n "$log" ]]; then
  # on every exit, a stopped or cut-off run too (Ctrl-C, a superseded run's TERM): the failed jobs, the path, the prune
  trap 'rc=$?; wait_row "$log" "$lock_waited"; release_lock; finish_log "$log" "$logs" "$keep_logs" "$rc"' EXIT
else
  echo "win_run.sh: warning: could not write a log in $logs; this run's output is not saved" >&2
fi
set +e
if [[ -n "$log" ]]; then
  run_logged "$log" "win_run.sh: $ref ($sha) on $WIN: $cmd_shown" \
    ssh -o ConnectTimeout=8 -o LogLevel=ERROR -p "$PORT" "$WIN" "wsl.exe -d $DISTRO -- bash -s"
  rc=$?
else
  remote_script | ssh -o ConnectTimeout=8 -o LogLevel=ERROR -p "$PORT" "$WIN" "wsl.exe -d $DISTRO -- bash -s"
  rc=$?
fi
set -e
if [[ $rc -eq 255 ]]; then
  echo "win_run.sh: could not reach $WIN; run the command on the Mac." >&2
  exit 3
fi
exit $rc
