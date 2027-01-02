#!/usr/bin/env bash
# Publish the public portal build to www.hartrailroad.com. Server details are in the owner's private notes
# (private/web-server/ in the main checkout, gitignored), not in the repo.
# Builds with prepare_site.py, smoke-tests links (check_portal_build.py), and stops
# if a count (files, pages, share cards, archive, logos, gallery, fleet) fell more than 10%
# since the last deploy (--force overrides). ADR-040: one deploy at a time (a lock in the
# shared git dir), never from a checkout behind origin/main (--allow-behind overrides), and
# the last deploy's commit, branch, dirty flag, worktree and time are kept in the manifest
# (make orient shows them; --status prints them). It stops before the build when main's push run of check.yml for
# HEAD ended red, and waits for a run still going when the changes need it (tools/hosts/deploy/ci_wait.py --site).
# robots.txt, llms.txt and sitemap.xml come from the build (they replace the panel's robots.txt).
# --portal builds the status portal (factory/status/build.py, ADR-040 amendment of 2026-11-30) and copies netdata.json
# to status/data/, then the work files of the build (WORK_DATA, and projects/) to admin/data/ once admin/ asks for a login, and first the pages when they changed; cron runs it every minute, under its own lock (a run still going skips the minute),
# and it builds nothing while factory/agent/portal_skip.py finds its inputs unchanged within 3 minutes (D1220-2b96 A).
# It copies nothing unless status/ asks for a login,
# and the site deploy never deletes status/.
# The site deploy copies nothing unless admin/ asks for a login too: both are checked.
# It never deletes the WORK_DATA files, projects/ or the FEED_DATA files in admin/data/.
# Only top-level *.json files in data/ go up; any other file there needs the script changed.
# --portal-pages copies only the pages (the build without data/) to status/ and leaves status/data/ alone. Nothing starts it:
# for the owner only (the build reads the Pi). An agent finding cron stopped or pages wrong reads the log, tells the owner. Locks, checks login.
# --feed cuts the checkout's build-times feed into the three files the admin pages load (build_times_views.py, FEED_DATA)
# and copies them to admin/data/, once admin/ asks for a login; the hourly housekeeping runs it. It takes no lock: each
# file is put in place whole, and the site deploy keeps it.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(git -C "$ROOT" rev-parse --show-toplevel)"
# Default: the rsync-only deploy alias (~/.ssh/config "Host hart-deploy"), whose forced rrsync command
# roots paths at the docroot. HART_WEB_HOST=<admin host> with HART_WEB_DOCROOT=<docroot path> uses a
# normal login and the absolute path; both values are in the private notes.
if [[ -n "${HART_WEB_HOST:-}" ]]; then
  if [[ -z "${HART_WEB_DOCROOT:-}" ]]; then
    echo "HART_WEB_HOST needs HART_WEB_DOCROOT (the site's docroot, in the private notes)" >&2
    exit 2
  fi
  DEST="$HART_WEB_HOST:${HART_WEB_DOCROOT%/}/"
else
  DEST="hart-deploy:"
fi
# macOS /usr/bin/rsync is openrsync, which the server's rrsync rejects; prefer Homebrew rsync.
RSYNC="${HART_RSYNC:-$(command -v /opt/homebrew/bin/rsync || command -v rsync)}"  # HART_RSYNC: tests only
if [[ "$DEST" == hart-deploy:* ]] && "$RSYNC" --version 2>&1 | grep -i openrsync >/dev/null; then
  echo "Refusing to deploy: $RSYNC is openrsync, which the deploy key's rrsync rejects. Run: brew install rsync" >&2
  echo "(or set HART_WEB_HOST and HART_WEB_DOCROOT to deploy with a normal login)" >&2
  exit 1
fi
# Last deploy's counts; gitignored, outside the docroot. Kept at the main checkout's root
# (via the shared git dir) so a deploy from any worktree compares with the same record.
COMMON="$(git -C "$ROOT" rev-parse --path-format=absolute --git-common-dir)"
MANIFEST="$(cd "$COMMON/.." && pwd)/.deploy-manifest.json"
# The data files about the work, which the admin pages read from admin/data/; netdata.json stays the network's.
# admin/data/ also holds files others send (build-times.json, rulings.json, test-timings.json), so these go by name.
WORK_DATA="work-light headquarters summary news cards cards-detail layout"
FEED_DATA="build-times build-times-hq code-size"
FORCE=""
ALLOW_BEHIND=""
PORTAL=""
PAGES=""
FEED=""
for arg in "$@"; do
  case "$arg" in
    --force) FORCE="--allow-drop" ;;
    --allow-behind) ALLOW_BEHIND=1 ;;
    --portal) PORTAL=1 ;;
    --portal-pages) PORTAL=1; PAGES=1 ;;
    --feed) FEED=1 ;;
    --status)
      if [[ -f "$MANIFEST" ]]; then cat "$MANIFEST"; else echo "No deploy record at $MANIFEST"; fi
      exit 0 ;;
    *) echo "usage: $0 [--force] [--allow-behind] [--status] [--portal | --portal-pages | --feed]" >&2; exit 2 ;;
  esac
done

# need_login, the check that status/ and admin/ ask for a login before anything is copied there.
LOGIN_CHECK="$ROOT/scripts/deploy_need_login.sh"
if [[ ! -f "$LOGIN_CHECK" ]]; then
  echo "Refusing to deploy: $LOGIN_CHECK is missing; it holds the login check, so nothing is built or copied. Restore it from git." >&2
  exit 1
fi
# why: an exported need_login, or a program of that name, must not stand in for a file that does not define it
unset -f need_login
source "$LOGIN_CHECK"
if ! declare -F need_login >/dev/null; then
  echo "Refusing to deploy: $LOGIN_CHECK does not define need_login, the login check, so nothing is built or copied. Restore it from git." >&2
  exit 1
fi

if [[ -n "$FEED" ]]; then
  feed="$ROOT/admin/data/build-times.json"
  [[ -s "$feed" ]] || { echo "feed: not sent, $feed is missing or empty" >&2; exit 1; }
  need_login "${HART_ADMIN_URL:-https://www.hartrailroad.com/admin/}" "copy the build-times feed"
  cut="$(mktemp -d)"
  trap 'rm -rf "$cut"' EXIT
  python3 "$ROOT/scripts/build_times_views.py" "$feed" "$cut"
  files=()
  for name in $FEED_DATA; do files+=("$cut/$name.json"); done
  "$RSYNC" -az --chmod=F644 "${files[@]}" "${DEST}admin/data/"
  exit 0
fi

# One deploy at a time across every worktree: rsync --delete from two builds would interleave.
# The lock is a directory that holds the owner's PID from the moment it exists: it is built
# under a private name and renamed into place (rename onto a non-empty directory fails, so
# only one deploy wins). A lock whose PID is gone is renamed aside, and checked, before it is taken.
# --portal has a lock of its own: it copies only status/, which the site deploy never touches, so the two may overlap.
LOCK="$COMMON/hart-site-deploy.lock"
[[ -z "$PORTAL" ]] || LOCK="$COMMON/hart-portal-deploy.lock"
# The deploy lock every deploy shares, the layout's included (ML-L2), first-come; a held lock stops here and names
# its holder. The portal's cron run copies only status/ and keeps its own lock alone.
DEPLOY_LOCK=0
# A run that holds the deploy lock writes step-timings rows: one per phase (runner deploy-site) and, when it stops
# before the copy to the server starts, the whole deploy's (deploy site; events.py writes it once the copy started).
source "$REPO/tools/hosts/deploy/timing.sh"
deploy_timing_init "$REPO" deploy-site
HART_DEPLOY_TIMED=0
if [[ -z "$PORTAL" ]]; then
  python3 "$REPO/tools/hosts/deploy/deploy_lock.py" deploy-take --pid $$ --what "site deploy" --where "$ROOT" || exit $?
  DEPLOY_LOCK=1
  HART_DEPLOY_TIMED=1
  # until cleanup's trap below
  trap 'code=$?; deploy_whole site "$code"; python3 "$REPO/tools/hosts/deploy/deploy_lock.py" deploy-release --pid $$ || true' EXIT
fi
rename() { python3 -c 'import os, sys; os.rename(sys.argv[1], sys.argv[2])' "$1" "$2" 2>/dev/null; }
take_lock() {
  local mine="$LOCK.new.$$"
  rm -rf "$mine"; mkdir "$mine"; echo $$ >"$mine/pid"; echo "$ROOT" >"$mine/where"
  rename "$mine" "$LOCK" || { rm -rf "$mine"; return 1; }
}
if ! take_lock; then
  holder="$(cat "$LOCK/pid" 2>/dev/null || true)"
  if [[ -z "$holder" ]] || kill -0 "$holder" 2>/dev/null; then
    [[ -z "$PAGES" ]] || { echo "portal-pages: a portal run is going; nothing was copied, run it again in a minute" >&2; exit 1; }
    [[ -z "$PORTAL" ]] || { echo "portal: the last portal run is still going; skipped this minute" >&2; exit 0; }
    echo "Refusing to deploy: another site deploy is running (PID ${holder:-?}, $(cat "$LOCK/where" 2>/dev/null || echo '?'))." >&2
    exit 1
  fi
  aside="$LOCK.stale.$$"
  if ! rename "$LOCK" "$aside" || [[ "$(cat "$aside/pid" 2>/dev/null)" != "$holder" ]]; then
    [[ -d "$aside" ]] && rename "$aside" "$LOCK"  # it was not the stale lock: put it back
    echo "Refusing to deploy: another deploy took the lock at the same moment." >&2
    exit 1
  fi
  rm -rf "$aside"
  echo "Took over a stale deploy lock (PID $holder is gone)." >&2
  take_lock || { echo "Refusing to deploy: another deploy took the lock at the same moment." >&2; exit 1; }
fi
WORK=""
SHIPPING=0   # 1 once the copy to the server starts: only then is there a deploy event to write
# The portal's cron log gets one "portal: step <name> <seconds>s" line per step and a total line on every exit.
clock() { perl -MTime::HiRes=time -e 'printf "%.2f\n", time'; }
T0="$(clock)"; TSTEP="$T0"
# One step-timings row for each run, for the Code Size page's list of what runs the most; it never fails a run.
portal_row() {
  [[ "${HART_EVENTS_DIR:-}" != off ]] && declare -F step_timing >/dev/null || return 0
  step_timings_open "$REPO" portal 2>/dev/null || return 0
  step_timing portal run "$(awk -v a="$T0" -v b="$(clock)" 'BEGIN{printf "%.0f", b-a}')" "$([[ "$1" == 0 ]] && echo ok || echo failed)" "" 2>/dev/null
}
step_done() { local t; t="$(clock)"; echo "portal: step $1 $(awk -v a="$TSTEP" -v b="$t" 'BEGIN{printf "%.2f", b-a}')s"; TSTEP="$t"; }
cleanup() {
  local code=$?
  deploy_phase_end "$code"
  [[ "$SHIPPING" -eq 1 || "$DEPLOY_LOCK" -eq 0 ]] || deploy_whole site "$code"
  [[ -z "$PORTAL" ]] || echo "portal: total $(awk -v a="$T0" -v b="$(clock)" 'BEGIN{printf "%.2f", b-a}')s exit $code"
  [[ -z "$PORTAL" ]] || portal_row "$code" || true
  [[ -n "$WORK" ]] && rm -rf "$WORK"; rm -rf "$LOCK"
  [[ "$DEPLOY_LOCK" -eq 0 ]] || python3 "$REPO/tools/hosts/deploy/deploy_lock.py" deploy-release --pid $$ || true
  # The status portal's deploy event (ADR-040 amendment of 2026-11-30); a failure to write it never changes the deploy's exit.
  [[ "$SHIPPING" -eq 0 ]] || python3 "$REPO/tools/hosts/deploy/deploy_row.py" "website deploy exit $code" \
    host=website "exit=$code" "commit=${COMMIT:-}" "branch=${BRANCH:-}" 2>/dev/null || true
}
trap cleanup EXIT

if [[ -n "$PORTAL" ]]; then
  # why: the job records take their PR, merged and closed from the portal's saved PR list (factory/repo/job_record.py sync) detached; it never slows or fails this run
  [[ -n "$PAGES" ]] || { mkdir -p "$HOME/.cache/hart" && nohup python3 "$REPO/factory/repo/job_record.py" sync >>"$HOME/.cache/hart/jobs-sync.log" 2>&1 </dev/null & } || true
  step_done start
  cache="$HOME/.cache/hart"
  known="$cache/deploy_known_hosts"
  # why: every copy to status/ goes through these two: the login and the host key first, then rsync
  portal_gate() {
    need_login "${HART_PORTAL_URL:-https://www.hartrailroad.com/status/}" "copy the portal"
    step_done login_check
    if [[ ! -s "$known" ]]; then
      echo "portal: not uploading, $known is missing or empty; the owner must create it with the deploy server's host key line" >&2
      exit 1
    fi
  }
  # why: the host key is checked against a file the owner makes (the server's line from ~/.ssh/known_hosts), so ssh
  # never adds a key on its own (the "Permanently added" warning) and a changed key stops the copy
  portal_rsync() { "$RSYNC" -az -e "ssh -o UserKnownHostsFile=$known -o StrictHostKeyChecking=yes" "$@"; }
  # why: nothing under data/ is sent with the pages, and --delete never reaches it
  portal_send_pages() {
    portal_rsync --delete --exclude='/data/' --filter='P /data/' "$WORK/status/" "${DEST}status/"
    step_done upload_pages
  }
  # why: D1220-2b96 A; the minute build is skipped while its watched inputs are unchanged and the last build is under
  # 3 minutes old (factory/agent/portal_skip.py); only its exits 3 and 4 skip, a crash builds
  if [[ -z "$PAGES" ]]; then
    skip_rc=0
    skip_line="$(python3 "$REPO/factory/agent/portal_skip.py" check --repo "$REPO")" || skip_rc=$?
    [[ -z "$skip_line" ]] || echo "$skip_line"
    step_done inputs
    # why: each minute's host-load sample is taken beside the run, detached: the Windows box can take 40 s to answer,
    # and a run that waited for it was late and made the next minute's run skip
    python3 "$REPO/factory/agent/portal_skip.py" sample --repo "$REPO" </dev/null &
    case "$skip_rc" in
      0) ;;
      3|4)
        if [[ "$skip_rc" -eq 4 ]]; then
          # why: the network data is a plain copy of a file the network project writes every 5 minutes
          portal_gate
          portal_rsync --chmod=F644 "${HART_NETDATA:-$HOME/dev/net/out/netdata.json}" "${DEST}status/data/netdata.json"
          step_done upload_network
          python3 "$REPO/factory/agent/portal_skip.py" done --repo "$REPO" || true
        fi
        exit 0 ;;
      *) echo "portal: skip check exit $skip_rc, building" ;;
    esac
  fi
  WORK="$(mktemp -d)"
  python3 "$REPO/factory/status/build.py" "$WORK/status"
  chmod -R u+rwX,go+rX,go-w "$WORK/status"
  step_done build
  portal_gate
  if [[ -n "$PAGES" ]]; then
    portal_send_pages
    exit 0
  fi
  [[ -d "$WORK/status/data" ]] || { echo "portal: not uploading, the build made no data/ folder" >&2; exit 1; }
  # why: when the pages changed since the last upload they go up before the data, so a page that reads a new data field
  # is live before the data that has it. The data goes up every time: each build has a new build time
  pages_now="$(cd "$WORK/status" && find . -path ./data -prune -o -type f -print0 | LC_ALL=C sort -z | xargs -0 shasum | shasum | cut -d' ' -f1)"
  pages_last="$cache/portal-pages-upload.sha256"
  step_done hash
  if [[ "$(cat "$pages_last" 2>/dev/null)" != "$pages_now" ]]; then
    portal_send_pages
    echo "$pages_now" >"$pages_last.new" && mv "$pages_last.new" "$pages_last"
  fi
  # why: status/data/ holds the network's file alone. It is sent from a folder of its own, so --delete takes the
  # server's other *.json there (the work files admin/data/ has) and leaves the rest
  mkdir -p "$WORK/net-data"
  [[ ! -f "$WORK/status/data/netdata.json" ]] || cp -p "$WORK/status/data/netdata.json" "$WORK/net-data/"
  portal_rsync --delete --include='*.json' --exclude='*' "$WORK/net-data/" "${DEST}status/data/"
  step_done upload
  need_login "${HART_ADMIN_URL:-https://www.hartrailroad.com/admin/}" "copy the work data"
  names=()
  for name in $WORK_DATA; do names+=(--include="$name.json"); done
  # why: --delete reaches only the named files: everything excluded stays
  portal_rsync --delete "${names[@]}" --exclude='*' "$WORK/status/data/" "${DEST}admin/data/"
  # why: one file per project; --delete removes the files of projects that are gone
  [[ ! -d "$WORK/status/data/projects" ]] ||
    portal_rsync --delete "$WORK/status/data/projects/" "${DEST}admin/data/projects/"
  step_done upload_admin
  python3 "$REPO/factory/agent/portal_skip.py" done --repo "$REPO" || true
  exit 0
fi

# Industry logos come from ops/hart-ops; without them rsync --delete removes them live.
deploy_phase gate-main
if [[ ! -d "$REPO/ops/hart-ops/operator_logos" ]]; then
  echo "Refusing to deploy: ops/hart-ops/operator_logos is missing." >&2
  exit 1
fi
# rsync --delete replaces the whole site, so a checkout that lacks a commit on origin/main
# would take that commit's pages off the site.
if ! git -C "$ROOT" fetch --quiet origin main; then
  if [[ -z "$ALLOW_BEHIND" ]]; then
    echo "Refusing to deploy: cannot fetch origin/main to check this checkout is current (--allow-behind skips)." >&2
    exit 1
  fi
  echo "Warning: origin/main not fetched; deploying without the up-to-date check." >&2
elif ! git -C "$ROOT" merge-base --is-ancestor origin/main HEAD; then
  missing="$(git -C "$ROOT" rev-list --count HEAD..origin/main)"
  in_www="$(git -C "$ROOT" rev-list --count HEAD..origin/main -- .)"
  if [[ -z "$ALLOW_BEHIND" ]]; then
    echo "Refusing to deploy: HEAD lacks $missing commit(s) on origin/main, $in_www of them under www/; a deploy would take those off the site." >&2
    echo "Merge or pull origin/main first, or pass --allow-behind." >&2
    exit 1
  fi
  echo "Warning: HEAD lacks $missing commit(s) on origin/main, $in_www of them under www/; deploying anyway (--allow-behind)." >&2
fi
BRANCH="$(git -C "$ROOT" symbolic-ref --quiet --short HEAD || echo detached)"
COMMIT="$(git -C "$ROOT" rev-parse HEAD)"
# Main is not red: ci_wait.py --site decides and prints the line; only its exit 4 (HEAD's push run of check.yml on
# main finished red, or was still going when the wait ran out) stops here, before the build and the upload. It waits
# for a run still going only when the commits since the last deploy change what site_wait.py lists (owner decision
# D1214-1fbf). Any other exit, a crash included, goes on.
deploy_phase gate-ci-wait
main_red_rc=0
main_red_line="$(python3 "$REPO/tools/hosts/deploy/ci_wait.py" --site "$MANIFEST" --commit "$COMMIT")" || main_red_rc=$?
if [[ "$main_red_rc" -eq 4 ]]; then echo "$main_red_line" >&2; exit 1; fi
[[ -z "$main_red_line" ]] || echo "$main_red_line"
DIRTY=no
# Work-in-progress deploys are deliberate, so these only warn.
if [[ -n "$(git -C "$ROOT" status --porcelain -- .)" ]]; then
  DIRTY=yes
  echo "Warning: the portal has uncommitted changes; untracked files are not published." >&2
fi
if [[ "$BRANCH" != main ]]; then
  echo "Warning: deploying from $BRANCH, not main; the next deploy from main replaces it." >&2
fi
STARTED="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

deploy_phase build
WORK="$(mktemp -d)"
DIST="$WORK/hart-dist"
python3 "$ROOT/scripts/prepare_site.py" "$DIST" --require-mirrors
deploy_phase check
python3 "$ROOT/scripts/check_portal_build.py" --dist "$DIST" \
  --manifest "$WORK/manifest.json" --previous "$MANIFEST" $FORCE
chmod -R u+rwX,go+rX,go-w "$DIST"
need_login "${HART_ADMIN_URL:-https://www.hartrailroad.com/admin/}" "deploy"
SHIPPING=1
deploy_phase rsync
# status/ is the status portal (ADR-040 amendment of 2026-11-30), deployed by --portal from its own build: the site's --delete leaves it alone.
# The build-times feed is gitignored (prepare_site.py copies the newest one in); a build that has none keeps the live copy.
keep=()
for name in $WORK_DATA $FEED_DATA; do keep+=(--filter="P /admin/data/$name.json"); done
"$RSYNC" -az --delete --filter='P /status/' --filter='P /admin/data/projects/***' "${keep[@]}" "$DIST/" "$DEST"
# The counts plus what was deployed (ADR-040); make orient reads this record.
deploy_phase record
COMMIT="$COMMIT" BRANCH="$BRANCH" DIRTY="$DIRTY" WORKTREE="$REPO" STARTED="$STARTED" \
  python3 - "$WORK/manifest.json" "$MANIFEST.new" <<'PY' && mv "$MANIFEST.new" "$MANIFEST" || {
import json, os, sys
from datetime import datetime, timezone
data = json.load(open(sys.argv[1], encoding="utf-8"))
data["deploy"] = {
    "commit": os.environ["COMMIT"], "branch": os.environ["BRANCH"], "dirty": os.environ["DIRTY"] == "yes",
    "worktree": os.environ["WORKTREE"], "started": os.environ["STARTED"],
    "finished": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
}
with open(sys.argv[2], "w", encoding="utf-8") as out:
    json.dump(data, out, indent=2)
    out.write("\n")
PY
  echo "The site IS deployed, but the deploy record was NOT updated: $MANIFEST still names the previous deploy." >&2
  exit 1
}
echo "Deployed → https://www.hartrailroad.com/"
