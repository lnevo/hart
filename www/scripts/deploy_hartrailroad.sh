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
# --portal builds the status portal (factory/status/build.py, ADR-040 amendment of 2026-11-30) and copies only its data,
# status/data/*.json, never the pages; cron runs it every minute, under its own lock (a run still going skips the minute),
# and it builds nothing while factory/agent/portal_skip.py finds its inputs unchanged within 3 minutes (D1220-2b96 A).
# It copies nothing unless status/ asks for a login, nothing when the built data is unchanged since the last upload (D1215-b904),
# and the site deploy never deletes status/.
# Only top-level *.json files in data/ go up; any other file there needs the script changed.
# --portal-pages copies only the pages (the build without data/) to status/ and leaves status/data/ alone. Run it by hand
# after factory/status/site changed on origin/main, never from cron. It takes the portal lock and checks the login first.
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
FORCE=""
ALLOW_BEHIND=""
PORTAL=""
PAGES=""
for arg in "$@"; do
  case "$arg" in
    --force) FORCE="--allow-drop" ;;
    --allow-behind) ALLOW_BEHIND=1 ;;
    --portal) PORTAL=1 ;;
    --portal-pages) PORTAL=1; PAGES=1 ;;
    --status)
      if [[ -f "$MANIFEST" ]]; then cat "$MANIFEST"; else echo "No deploy record at $MANIFEST"; fi
      exit 0 ;;
    *) echo "usage: $0 [--force] [--allow-behind] [--status] [--portal | --portal-pages]" >&2; exit 2 ;;
  esac
done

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
step_done() { local t; t="$(clock)"; echo "portal: step $1 $(awk -v a="$TSTEP" -v b="$t" 'BEGIN{printf "%.2f", b-a}')s"; TSTEP="$t"; }
cleanup() {
  local code=$?
  deploy_phase_end "$code"
  [[ "$SHIPPING" -eq 1 || "$DEPLOY_LOCK" -eq 0 ]] || deploy_whole site "$code"
  [[ -z "$PORTAL" ]] || echo "portal: total $(awk -v a="$T0" -v b="$(clock)" 'BEGIN{printf "%.2f", b-a}')s exit $code"
  [[ -n "$WORK" ]] && rm -rf "$WORK"; rm -rf "$LOCK"
  [[ "$DEPLOY_LOCK" -eq 0 ]] || python3 "$REPO/tools/hosts/deploy/deploy_lock.py" deploy-release --pid $$ || true
  # The status portal's deploy event (ADR-040 amendment of 2026-11-30); a failure to write it never changes the deploy's exit.
  [[ "$SHIPPING" -eq 0 ]] || python3 "$REPO/tools/hosts/deploy/deploy_row.py" "website deploy exit $code" \
    host=website "exit=$code" "commit=${COMMIT:-}" "branch=${BRANCH:-}" 2>/dev/null || true
}
trap cleanup EXIT

if [[ -n "$PORTAL" ]]; then
  # The v2 report cards' daily run (wiki/projects/kpi-v2.md, Strategy step 6), in the background: once a day it
  # measures and scores, and the portal shows the result beside the recorded scores.
  if [[ -n "$PAGES" ]]; then
    :  # why: the cron's side jobs (the daily run, the desk snapshot) are not started by a hand-run page copy
  elif [[ -f "$REPO/factory/agent/report_cards_v2.py" ]]; then
    mkdir -p "$HOME/.cache/hart/report-cards"
    nohup python3 "$REPO/factory/agent/report_cards_v2.py" daily >>"$HOME/.cache/hart/report-cards/daily.log" 2>&1 </dev/null &
  else
    # why: a moved script would otherwise stop the daily run with no line in the cron log
    echo "warning: no $REPO/factory/agent/report_cards_v2.py; the report cards' daily run did not start" >&2
  fi
  # why: the dispatch desk's optional snapshot (D1215-10cf) runs detached, so it never slows or fails this run; the helper exits quietly when the private tick.sh is absent
  [[ -n "$PAGES" || ! -f "$ROOT/scripts/desk_tick.sh" ]] || nohup /bin/bash "$ROOT/scripts/desk_tick.sh" >/dev/null 2>&1 </dev/null &
  # why: the job list closes rows whose PR merged or closed (factory/jobs.py sync, at most every 5 minutes) detached; it never slows or fails this run
  [[ -n "$PAGES" ]] || { mkdir -p "$HOME/.cache/hart" && nohup python3 "$REPO/factory/jobs.py" sync >>"$HOME/.cache/hart/jobs-sync.log" 2>&1 </dev/null & } || true
  step_done start
  # why: D1220-2b96 A; the minute build is skipped while its watched inputs are unchanged and the last build is under
  # 3 minutes old (factory/agent/portal_skip.py); only its exit 3 skips, a crash builds
  if [[ -z "$PAGES" ]]; then
    skip_rc=0
    skip_line="$(python3 "$REPO/factory/agent/portal_skip.py" check --repo "$REPO")" || skip_rc=$?
    [[ -z "$skip_line" ]] || echo "$skip_line"
    [[ "$skip_rc" -eq 0 || "$skip_rc" -eq 3 ]] || echo "portal: skip check exit $skip_rc, building"
    step_done inputs
    [[ "$skip_rc" -ne 3 ]] || exit 0
  fi
  WORK="$(mktemp -d)"
  python3 "$REPO/factory/status/build.py" "$WORK/status"
  chmod -R u+rwX,go+rX,go-w "$WORK/status"
  step_done build
  # The portal shows LAN addresses and device names: copy nothing unless the server asks for the login there.
  # The passkey login (ADR-045) sends a visitor without its cookie to /oauth2/start, which must hand over to the
  # identity provider's /authorize.
  portal="${HART_PORTAL_URL:-https://www.hartrailroad.com/status/}"
  site="${portal%/status/}"
  answer="$(curl -s -o /dev/null -m 15 -w '%{http_code} %{redirect_url}' "$portal" || true)"
  code="${answer%% *}"
  if [[ "$code" == 302 && "$answer" == "302 $site/oauth2/start?"* ]]; then
    start="$(curl -s -o /dev/null -m 15 -w '%{http_code} %{redirect_url}' "${answer#302 }" || true)"
    # why: 401 stands for "a login is asked for", so the copy below goes on only when the hand-over is real
    if [[ "$start" == "302 https://auth.hartrailroad.com/authorize?"*"client_id="* ]]; then code=401; else code="${start%% *}"; fi
  fi
  if [[ "$code" != 401 ]]; then
    echo "Refusing to copy the portal: ${HART_PORTAL_URL:-https://www.hartrailroad.com/status/} answered $code, not 401 or a redirect to the passkey login (its login is missing)." >&2
    exit 1
  fi
  step_done login_check
  # why: the build stamps "built" into every data file, so each build differs; the hash blanks that one field, so only
  # a real change in the data goes up. Written after a successful upload, never before.
  cache="$HOME/.cache/hart"
  last="$cache/portal-upload.sha256"
  # why: a function, because bash 3.2 cannot parse a case pattern inside $( )
  hash_one() {
    echo "$1"
    if [[ "$1" == *.json ]]; then LC_ALL=C sed -E 's/"built": ?"[^"]*"/"built":""/g' "$1" | shasum; else shasum <"$1"; fi
  }
  # why: the cron sends data/*.json and, when the pages changed, the pages too, so the data and the pages that read it
  # never come from two builds; the pages have their own hash, kept apart from the data's
  now=""
  pages_now=""
  pages_last="$cache/portal-pages-upload.sha256"
  if [[ -z "$PAGES" ]]; then
    [[ -d "$WORK/status/data" ]] || { echo "portal: not uploading, the build made no data/ folder" >&2; exit 1; }
    now="$(cd "$WORK/status/data" && find . -maxdepth 1 -type f -name '*.json' | LC_ALL=C sort | while IFS= read -r f; do hash_one "$f"; done | shasum | cut -d' ' -f1)"
    pages_now="$(cd "$WORK/status" && find . -path ./data -prune -o -type f -print | LC_ALL=C sort | while IFS= read -r f; do hash_one "$f"; done | shasum | cut -d' ' -f1)"
    step_done hash
    if [[ -n "$now" && -f "$last" && "$(cat "$last")" == "$now" && -n "$pages_now" && -f "$pages_last" && "$(cat "$pages_last")" == "$pages_now" ]]; then
      echo "portal: unchanged since the last upload, no upload"
      python3 "$REPO/factory/agent/portal_skip.py" done --repo "$REPO" || true
      exit 0
    fi
  fi
  # why: the host key is checked against a file the owner makes (the server's line from ~/.ssh/known_hosts), so ssh
  # never adds a key on its own (the "Permanently added" warning) and a changed key stops the copy
  known="$cache/deploy_known_hosts"
  if [[ ! -s "$known" ]]; then
    echo "portal: not uploading, $known is missing or empty; the owner must create it with the deploy server's host key line" >&2
    exit 1
  fi
  if [[ -n "$PAGES" ]]; then
    # why: the pages and the cron's data stay apart: nothing under data/ is sent, and --delete never reaches it
    "$RSYNC" -az --delete --exclude='/data/' --filter='P /data/' -e "ssh -o UserKnownHostsFile=$known -o StrictHostKeyChecking=yes" "$WORK/status/" "${DEST}status/"
    step_done upload_pages
    exit 0
  fi
  if [[ -n "$pages_now" ]] && ! { [[ -f "$pages_last" ]] && [[ "$(cat "$pages_last")" == "$pages_now" ]]; }; then
    # why: pages first, so a page that reads a new data field is live before the data that has it
    "$RSYNC" -az --delete --exclude='/data/' --filter='P /data/' -e "ssh -o UserKnownHostsFile=$known -o StrictHostKeyChecking=yes" "$WORK/status/" "${DEST}status/"
    step_done upload_pages
    mkdir -p "$cache" && echo "$pages_now" >"$pages_last.new" && mv "$pages_last.new" "$pages_last"
  fi
  # why: the include list sends data/*.json only; the excluded rest of status/data/ on the server is not deleted
  "$RSYNC" -az --delete --include='*.json' --exclude='*' -e "ssh -o UserKnownHostsFile=$known -o StrictHostKeyChecking=yes" "$WORK/status/data/" "${DEST}status/data/"
  step_done upload
  mkdir -p "$cache" && echo "$now" >"$last.new" && mv "$last.new" "$last"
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
SHIPPING=1
deploy_phase rsync
# status/ is the status portal (ADR-040 amendment of 2026-11-30), deployed by --portal from its own build: the site's --delete leaves it alone.
"$RSYNC" -az --delete --filter='P /status/' "$DIST/" "$DEST"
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
