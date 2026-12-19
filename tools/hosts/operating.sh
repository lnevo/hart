#!/usr/bin/env bash
# The Yardmaster flag (wiki/rulings.toml, the Yardmaster): who holds the layout. One holder at a time:
# owner (operating or working on the layout), speedmatch (set when a speed-matching job starts) or agent
# (one agent, one named task the owner ordered). No flag = idle. While it is set, the main guard hook
# (.claude/hooks/main_guard.py) blocks agents from what reaches the Pi and Windows, except the session
# working on the agent holder's task. One flag file on the Mac, where the agents run: ~/.hart_operating
# (HART_OPERATING_FLAG overrides the path, for tests).
#
#   operating.sh on [--by owner|speedmatch|agent TASK] [--layout-off] [REASON...]
#                              set it (default --by owner). TASK is the worktree folder of the session the
#                              owner handed the layout to. --layout-off (agent only) records the owner's word
#                              that the layout is off, which the sensor mimic needs.
#   operating.sh off [--owner | --by speedmatch | --by agent TASK]
#                              clear it; only the holder or the owner (--owner) clears it. Plain `off`
#                              clears nothing; --by speedmatch is drop_job.sh's own clear (agents are blocked).
#   operating.sh status        print it; exit 0 when set, 1 when clear
#   operating.sh guard WHAT    for a layout deploy: exit 0 when clear, else say so and exit 3;
#                              HART_DEPLOY_WHILE_OPERATING=1 is the owner's override; an agent holder's task
#                              passes from its worktree once FLAG.session is recorded. An unreadable flag is set.
#   operating.sh holder WHAT   for a layout command (cs105.sh consist, reboot): exit 0 only for the agent holder's
#                              task, from its worktree, as guard checks it; else say why and exit 3, idle included.
#
# The owner sets and clears owner and hands agent to one named task; the agent clears it when done;
# speed matching sets and clears its own. A flag left set stays set. An owner `on` takes over a
# speedmatch or agent flag; any other second `on` keeps the first.
set -euo pipefail
FLAG="${HART_OPERATING_FLAG:-$HOME/.hart_operating}"
usage() { sed -n '2,25p' "$0"; }

field() { sed -n "s/^$1=//p" "$FLAG" 2>/dev/null | head -1; }
valid_task() { [[ "$1" =~ ^[A-Za-z0-9._][A-Za-z0-9._-]*$ ]]; }  # why: a task never starts with -, so a flag is not read as one
shown() {
  local task; task="$(field task)"
  echo "by=$(field by)${task:+ task=$task} since=$(field since) layout_off=$(field layout_off) reason=$(field reason)"
}

holder_here() {
  local common root cwd
  common="$(git -C "$(dirname "$0")" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" || return 1
  [[ "$common" == */.git ]] || return 1
  root="$(cd "${common%/.git}" && pwd -P)" || return 1
  cwd="$(pwd -P)/"
  [[ "$cwd" == "$root/.claude/worktrees/$1/"* ]] || return 1
  [[ -r "$FLAG.session" ]] || return 1
  [[ "$(sed -n 1p "$FLAG.session")" == "since=$(field since)" && -n "$(sed -n 's/^session=//p' "$FLAG.session")" ]]
}

case "${1:-}" in
  on)
    shift
    by=owner task="" layout_off=no
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --by) by="${2:-}"; shift 2 || shift
              if [[ "$by" == agent ]]; then task="${1:-}"; shift || true; fi ;;
        --layout-off) layout_off=yes; shift ;;
        *) break ;;
      esac
    done
    if [[ "$by" != owner && "$by" != speedmatch && "$by" != agent ]]; then
      echo "operating.sh: --by must be owner, speedmatch or agent TASK, not '${by}'" >&2; exit 2
    fi
    if [[ "$by" == agent ]] && ! valid_task "$task"; then
      echo "operating.sh: --by agent needs the task's worktree folder (letters, digits, . _ -, not starting with -), not '${task}'" >&2; exit 2
    fi
    if [[ "$layout_off" == yes && "$by" != agent ]]; then
      echo "operating.sh: --layout-off goes with --by agent TASK only" >&2; exit 2
    fi
    reason="${*:-}"
    tmp="$(mktemp "${FLAG}.XXXXXX")"
    printf 'by=%s\ntask=%s\nsince=%s\nlayout_off=%s\nreason=%s\n' \
      "$by" "$task" "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$layout_off" "$reason" > "$tmp"
    if [[ -f "$FLAG" && "$by" == owner && "$(field by)" != owner ]]; then
      was="$(field by)"
      rm -f "$FLAG.session"
      mv "$tmp" "$FLAG"            # the owner outranks any other holder: only --owner clears it now
      echo "operating flag taken over by the owner${reason:+: $reason} (was $was)"
      exit 0
    fi
    # ln without -f fails when the flag exists: two calls at once cannot both set it
    if ln "$tmp" "$FLAG" 2>/dev/null; then
      rm -f "$tmp" "$FLAG.session"  # why: main_guard records the agent holder's session there
      echo "operating flag set: by=$by${task:+ task=$task}${reason:+ reason=$reason}"
    else
      rm -f "$tmp"
      echo "already set: $(shown)"
    fi
    ;;
  off)
    shift
    if [[ ! -f "$FLAG" ]]; then
      echo "operating flag already clear"; exit 0
    fi
    holder="$(field by)" task="$(field task)"
    case "${1:-}" in
      --owner) ok=1 ;;
      --by) case "${2:-}" in
              speedmatch) [[ "$holder" == speedmatch ]] && ok=1 || ok=0 ;;
              agent) [[ "$holder" == agent && -n "$task" && "${3:-}" == "$task" ]] && ok=1 || ok=0 ;;
              *) echo "operating.sh: off --by takes speedmatch or agent TASK" >&2; exit 2 ;;
            esac ;;
      "") ok=0 ;;  # why: a plain off clears nothing; speedmatch is cleared by drop_job.sh (--by speedmatch) or the owner
      *) usage >&2; exit 2 ;;
    esac
    if [[ "$ok" != 1 ]]; then
      echo "operating.sh: the flag is held by $holder${task:+ (task $task)} since $(field since); only that holder or the owner (--owner, when the owner says) clears it" >&2
      exit 1
    fi
    rm -f "$FLAG" "$FLAG.session"
    echo "operating flag cleared"
    ;;
  status)
    if [[ -f "$FLAG" ]]; then
      echo "operating: $(shown)"; exit 0
    fi
    echo "not operating"; exit 1
    ;;
  guard)
    # sync_hart_package.sh (to the Pi or Windows) and redeploy_commit.sh call this, so a deploy run from a terminal
    # stops too, not only one an agent types.
    what="${2:-a deploy to the Pi or Windows}"
    [[ -e "$FLAG" ]] || exit 0
    if [[ "${HART_DEPLOY_WHILE_OPERATING:-0}" == 1 ]]; then
      echo "operating flag is set, but HART_DEPLOY_WHILE_OPERATING=1 (the owner's override): going ahead with $what" >&2
      exit 0
    fi
    # the agent holder's own task: the main guard lets only that task's session run the deploy
    # why: the same holder check as main_guard: the cwd is that task's worktree of the main checkout (read from git,
    # not from the cwd or the environment) and the holder session's record matches this flag
    if [[ -r "$FLAG" && "$(field by)" == agent && -n "$(field task)" ]] && holder_here "$(field task)"; then
      echo "operating flag held by agent task $(field task): going ahead with $what for it" >&2
      exit 0
    fi
    if [[ -r "$FLAG" ]]; then
      echo "REFUSED: the operating flag is set ($(shown)), so $what waits." >&2
    else
      echo "REFUSED: the operating flag file $FLAG cannot be read; it counts as set, so $what waits." >&2
    fi
    echo "  Its holder clears it when done (tools/hosts/operating.sh off ...), or the owner overrides with HART_DEPLOY_WHILE_OPERATING=1." >&2
    exit 3
    ;;
  holder)
    # why: only the Yardmaster commands the layout (R74); with no holder an agent has no layout command at all
    what="${2:-a layout command}"
    if [[ -f "$FLAG" && -r "$FLAG" && "$(field by)" == agent && -n "$(field task)" ]] && holder_here "$(field task)"; then
      echo "operating flag held by agent task $(field task): going ahead with $what for it" >&2
      exit 0
    fi
    if [[ ! -e "$FLAG" && ! -L "$FLAG" ]]; then
      echo "REFUSED: no Yardmaster holds the layout, so $what is not sent." >&2
    elif [[ -f "$FLAG" && -r "$FLAG" ]]; then
      echo "REFUSED: $what is only for the agent task that holds the layout, from its worktree; the flag says $(shown)." >&2
    else
      echo "REFUSED: the operating flag file $FLAG cannot be read, so $what is not sent." >&2
    fi
    echo "  The owner hands the layout to one task: ! tools/hosts/operating.sh on --by agent <worktree folder> (R74)." >&2
    exit 3
    ;;
  ""|-h|--help) usage ;;
  *) usage >&2; exit 2 ;;
esac
