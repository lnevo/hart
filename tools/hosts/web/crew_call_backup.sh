#!/usr/bin/env bash
# Daily Crew Call backup on the web server (archive/history/wiki/projects/session-host.md, lane SH-L4): keeps 7 dailies and 4 weeklies.
# usage: crew_call_backup.sh DATA_DIR BACKUP_DIR   (cron, as the site user; paths live only in the server's crontab)
set -euo pipefail
data="${1:?usage: crew_call_backup.sh DATA_DIR BACKUP_DIR}"
out="${2:?usage: crew_call_backup.sh DATA_DIR BACKUP_DIR}"
keep_daily="${CREWCALL_KEEP_DAILY:-7}" keep_weekly="${CREWCALL_KEEP_WEEKLY:-4}"
day="${CREWCALL_TODAY:-$(date +%F)}"
umask 077
[[ -f "$data/crewcall.sqlite" ]] || exit 0
mkdir -p "$out/daily" "$out/weekly"
cd "$out"
work="$(mktemp -d "$out/.work.XXXXXX")"
trap 'rm -rf "$work"' EXIT
# why: VACUUM INTO gives one consistent copy while the app may be writing (WAL), and the server has no sqlite3 CLI.
php -r '$db = new PDO("sqlite:" . $argv[1]); $db->exec("VACUUM INTO " . $db->quote($argv[2]));' \
  "$data/crewcall.sqlite" "$work/crewcall.sqlite"
files=(crewcall.sqlite)
if [[ -f "$data/config.php" ]]; then cp "$data/config.php" "$work/" && files+=(config.php); fi
# why: macOS tar stores a file's extended attributes as ._ entries; GNU tar on the server ignores the variable
COPYFILE_DISABLE=1 tar -czf "$out/daily/$day.tar.gz" -C "$work" "${files[@]}"
if [[ "$(date -d "$day" +%u 2>/dev/null || date -j -f %F "$day" +%u)" == 7 ]]; then
  cp "$out/daily/$day.tar.gz" "$out/weekly/$day.tar.gz"
fi
prune() {
  local dir="$1" keep="$2" n
  n=$(($(find "$dir" -maxdepth 1 -name '*.tar.gz' | wc -l) - keep))
  if ((n > 0)); then
    find "$dir" -maxdepth 1 -name '*.tar.gz' | sort | head -n "$n" | while read -r f; do rm -f "$f"; done
  fi
}
prune "$out/daily" "$keep_daily"
prune "$out/weekly" "$keep_weekly"
