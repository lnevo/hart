#!/usr/bin/env bash
# Quit PanelPro on the Pi with PanelPro's own Quit, answering "No" to its Store prompt, so a
# deploy (or make ops-pull) can run. The counterpart of pi_start_panelpro.sh.
#
# It drops a Jython file for jmri_cmd_watcher.py (part of the Pi Start Up) that calls
# Apps.handleQuit() and clicks "No" only on JMRI's store-on-quit request
# (StoreAndCompareDialog: "...since the last store. Do you want to Store ALL tables and
# panels?", buttons No / Yes / Cancel). Any other modal dialog is left alone and reported,
# and the script exits 4 so a person looks at it. It never stores and publishes nothing.
#
# With --for-deploy, a successful quit leaves ~/.hart_panelpro_quit_for_deploy on the Pi
# and the next Pi deploy within 2 h starts PanelPro again (sync_hart_package.sh,
# pi/panelpro_restart_due.sh). A plain quit (end of a session, before ops-pull) leaves no
# marker, so PanelPro stays closed. Not running → no marker.
#
# What counts as running on the profile: pi/jmri_profile_match.sh, sent to the Pi ahead of
# the remote part below.
#
# Exit: 0 quit (or not running) · 1 still running after the wait · 2 watcher not ready or a
# command already pending · 3 the dropped Jython failed · 4 another dialog appeared ·
# 5 the Pi's processes could not be listed · 64 an unknown argument (nothing is run).
#
# Usage: tools/hosts/pi_quit_panelpro.sh            (host from HART_PI_SSH, default "pi")
#        tools/hosts/pi_quit_panelpro.sh --for-deploy  (quit before a Pi deploy, which restarts it)
#        tools/hosts/pi_quit_panelpro.sh --print    (print the Jython it would drop, no ssh)
set -euo pipefail
USAGE="usage: pi_quit_panelpro.sh [--for-deploy | --print]"
FOR_DEPLOY=0
PRINT=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --for-deploy) FOR_DEPLOY=1 ;;
    --print) PRINT=1 ;;
    *) printf 'pi_quit_panelpro.sh: unknown argument: %s\n%s\n' "$1" "$USAGE" >&2; exit 64 ;;
  esac
  shift
done
if (( FOR_DEPLOY && PRINT )); then
  printf 'pi_quit_panelpro.sh: --for-deploy and --print exclude each other\n%s\n' "$USAGE" >&2
  exit 64
fi
HOSTS="$(cd "$(dirname "$0")" && pwd)"
source "$(cd "$HOSTS/../env" && pwd)/load_env.sh"  # hosts: environment, hart.env, default
PI_HOST="$HART_PI_SSH"
PROFILE="$HART_PI_PROFILE"
WAIT_S=120

read -r -d '' JYTHON <<'PY' || true
import time
from java.awt import Window
from java.lang import Runnable
from javax.swing import AbstractButton, JDialog, JLabel, SwingUtilities

LOG = "/tmp/pi_quit_panelpro.log"
WAIT_S = 115
# JMRI 5.16 configurexml/swing Bundle.properties StoreAndCompareRequest. The permission-
# denied variant ("...since the last store but") is not this text and is not answered.
STORE_REQUEST = ("since the last store.<br>", "Store ALL tables and panels")
STORE_BUTTONS = ["Cancel", "No", "Yes"]


def note(text):
    f = open(LOG, "a")
    f.write(text + "\n")
    f.close()


def walk(c, labels, buttons):
    if isinstance(c, AbstractButton):
        buttons.append(c)
    elif isinstance(c, JLabel) and c.getText():
        labels.append(unicode(c.getText()))
    try:
        for k in c.getComponents():
            walk(k, labels, buttons)
    except Exception:
        pass


class _Quit(Runnable):
    def run(self):
        try:
            from apps import Apps
            Apps.handleQuit()
        except Exception, e:
            note("QUIT FAILED %s" % e)


class _Scan(Runnable):
    """Runs on the EDT: answers the store request, reports other modal dialogs once."""
    def __init__(self, seen):
        self.seen = seen

    def run(self):
        for w in Window.getWindows():
            if not (isinstance(w, JDialog) and w.isShowing()):
                continue
            labels, buttons = [], []
            walk(w.getContentPane(), labels, buttons)
            text = " ".join(labels)
            names = sorted([unicode(b.getText()) for b in buttons])
            key = id(w)
            if all(s in text for s in STORE_REQUEST) and names == STORE_BUTTONS:
                if key not in self.seen:
                    self.seen.add(key)
                    [b for b in buttons if unicode(b.getText()) == "No"][0].doClick()
                    note("store prompt answered No")
            elif w.isModal() and key not in self.seen:
                self.seen.add(key)
                note("OTHER DIALOG %s | %s | %s" % (w.getTitle(), text[:200], ", ".join(names)))


open(LOG, "w").close()
note("quit requested")
SwingUtilities.invokeLater(_Quit())
seen = set()
for _ in range(WAIT_S * 2):
    time.sleep(0.5)
    try:
        SwingUtilities.invokeAndWait(_Scan(seen))
    except Exception, e:
        note("scan error %s" % e)
RESULT = "done"
PY

if (( PRINT )); then
  printf '%s\n' "$JYTHON"
  exit 0
fi

# Quitting PanelPro shuts its signal masts down and can publish: it waits while someone holds the layout (R74).
"$HOSTS/operating.sh" guard "quitting PanelPro on the Pi" || exit $?
# why: the watcher runs only a stamped job; an assignment, so a failed stamp stops the script here
JOB_B64="$(printf '%s\n' "$JYTHON" | python3 "$HOSTS/jmri_cmd_stamp.py" pi_quit_panelpro | base64 | tr -d '\n')"

read -r -d '' REMOTE <<'REMOTE' || true
set -euo pipefail
profile="$1"; wait_s="$2"; jython_b64="$3"; for_deploy="$4"
CMD=/tmp/jmri_cmd.py OUT=/tmp/jmri_cmd.out READY=/tmp/jmri_watcher.ready LOG=/tmp/pi_quit_panelpro.log
state=0
pid="$(jmri_profile_panelpro_pid "$profile")" || state=$?
if [[ "$state" -gt 1 ]]; then
  echo "Cannot tell whether PanelPro runs on the Pi (ps could not list its processes)." >&2
  exit 5
fi
if [[ -z "$pid" ]]; then
  echo "PanelPro is not running on the Pi; nothing to quit."
  exit 0
fi
# The ready file outlives PanelPro, so it only counts when this JVM wrote it.
started=$(( $(date +%s) - $(ps -o etimes= -p "$pid" | tr -d ' ') ))
if [[ ! -f "$READY" ]] || (( $(stat -c %Y "$READY") < started )); then
  echo "jmri_cmd_watcher is not running in this PanelPro; quit it by hand." >&2
  exit 2
fi
if [[ -e "$CMD" ]]; then
  echo "A command is already waiting in $CMD; quit PanelPro by hand." >&2
  exit 2
fi
rm -f "$OUT" "$LOG"
printf '%s' "$jython_b64" | base64 -d > "$CMD.tmp"
mv "$CMD.tmp" "$CMD"
status=1
for _ in $(seq 1 "$wait_s"); do
  sleep 1
  if [[ -f "$OUT" ]] && grep -q '^error' <<<"$(head -1 "$OUT")"; then status=3; break; fi
  if grep -qs '^QUIT FAILED' "$LOG"; then status=3; break; fi
  if grep -qs '^OTHER DIALOG' "$LOG"; then status=4; break; fi
  state=0
  jmri_profile_running "$profile" || state=$?
  if [[ "$state" -eq 1 ]]; then status=0; break; fi    # 2 (ps failed) is no proof it quit: wait on
done
# Never leave an unread quit behind: the watcher would set it aside at the next start, and until then it blocks the next wrapper.
if [[ -e "$CMD" ]]; then rm -f "$CMD"; echo "removed the unread $CMD" >&2; fi
cat "$LOG" 2>/dev/null || true
case "$status" in
  0) if [[ "$for_deploy" == 1 ]]; then
       date -Is > "$HOME/.hart_panelpro_quit_for_deploy"
       echo "PanelPro quit on the Pi (the Pi deploy starts it again)."
     else
       echo "PanelPro quit on the Pi."
     fi ;;
  3) cat "$OUT" 2>/dev/null >&2 || true; echo "The quit command failed; see above." >&2 ;;
  4) echo "PanelPro showed another dialog (above); a person needs to answer it." >&2 ;;
  *) echo "PanelPro is still running on the Pi after ${wait_s} s." >&2 ;;
esac
exit "$status"
REMOTE

{ cat "$HOSTS/pi/jmri_profile_match.sh"; printf '%s\n' "$REMOTE"; } \
  | ssh -o BatchMode=yes -o ConnectTimeout=10 "$PI_HOST" bash -s -- \
      "$PROFILE" "$WAIT_S" "$JOB_B64" "$FOR_DEPLOY"
