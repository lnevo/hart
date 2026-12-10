#!/usr/bin/env bash
# Resolve repo paths and host settings for shell scripts. Source it by its path, e.g. from ops/hart-ops/bin/*.sh:
#   source "$(dirname "$0")/../../../tools/env/load_env.sh"
# Overrides: copy hart.env.example to hart.env, or export variables before sourcing.

_hart_env_loaded="${_hart_env_loaded:-}"
if [[ -n "$_hart_env_loaded" ]]; then
  return 0 2>/dev/null || exit 0
fi
_hart_env_loaded=1

_env_dir="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
export HART_REPO_ROOT="${HART_REPO_ROOT:-$(cd "${_env_dir}/../.." && pwd)}"

# Host settings, read in the same order as tools/hartlib/src/hartlib/control/hosts.py: the environment
# first, then hart.env, then defaults.env. Older names follow the new one in each list.
_hart_host_names="HART_MQTT_BROKER MQTT_HOST HART_MQTT_HOST HART_MQTT_PORT HART_JMRI_JSON JMRI_JSON
  HART_PI_SSH HART_PI_USERFILES HART_PI_WEB_HOST HART_WIN_SSH HART_WIN_SSH_PORT HART_WIN_USERFILES"
for _n in $_hart_host_names; do
  eval "_hart_env_${_n}=\"\${${_n}:-}\""
done

_env_file="${HART_ENV_FILE:-${_env_dir}/hart.env}"
# A git worktree with no hart.env of its own reads the main checkout's (hartlib/control/hosts.py does the same).
if [[ -z "${HART_ENV_FILE:-}" && ! -f "$_env_file" && -f "${_env_dir}/../../.git" ]]; then
  _hart_gitdir="$(sed -n 's/^gitdir: //p' "${_env_dir}/../../.git")"
  [[ "$_hart_gitdir" == /* ]] || _hart_gitdir="${_env_dir}/../../${_hart_gitdir}"
  if [[ -f "$_hart_gitdir/commondir" ]]; then
    _hart_common="$(<"$_hart_gitdir/commondir")"
    [[ "$_hart_common" == /* ]] || _hart_common="$_hart_gitdir/$_hart_common"
    _env_file="$_hart_common/../tools/env/hart.env"
  fi
  unset _hart_gitdir _hart_common
fi
if [[ -f "$_env_file" ]]; then
  # Callers run under set -u; a hart.env line may name a variable that is only set below
  # (STS_BACKUPS_DIR=$STS_DATA_ROOT/backups), so read the file with nounset off.
  case $- in *u*) _hart_nounset=1; set +u ;; *) _hart_nounset= ;; esac
  # shellcheck disable=SC1090
  source "$_env_file"
  [[ -z "$_hart_nounset" ]] || set -u
  unset _hart_nounset
fi

# First non-empty value: each name as the environment had it, then as hart.env set it, then $1.
_hart_pick() {
  local default="$1" n v
  shift
  for n in "$@"; do
    eval "v=\"\${_hart_env_${n}:-}\""
    [[ -n "$v" ]] && { printf '%s' "$v"; return; }
  done
  for n in "$@"; do
    eval "v=\"\${${n}:-}\""
    [[ -n "$v" ]] && { printf '%s' "$v"; return; }
  done
  printf '%s' "$default"
}

# Defaults: the one copy is defaults.env beside this file (hartlib/control/hosts.py reads it too).
_hart_defaults="${_env_dir}/defaults.env"
if [[ ! -f "$_hart_defaults" ]]; then
  echo "load_env.sh: missing $_hart_defaults" >&2
  unset _hart_env_loaded  # so a later source, once the file is back, loads everything
  return 1 2>/dev/null || exit 1
fi
# Plain KEY=VALUE lines only (tools/hosts/tests/test_load_env.py holds the file to that, so
# hartlib.control.hosts reads the same values); a trailing CR or blank is dropped all the same.
_hart_def_keys=""
while IFS= read -r _line || [[ -n "$_line" ]]; do
  _line="${_line%$'\r'}"
  case "$_line" in ''|'#'*) continue ;; esac
  _key="${_line%%=*}"
  [[ "$_key" =~ ^[A-Z_][A-Z0-9_]*$ ]] || continue
  _val="${_line#*=}"
  _val="${_val%"${_val##*[![:space:]]}"}"
  printf -v "_hart_def_${_key}" '%s' "$_val"
  _hart_def_keys="$_hart_def_keys $_key"
done < "$_hart_defaults"
unset _line _key _val
# Each of these needs a default; refuse rather than export an empty value. HART_WIN_SSH and HART_WIN_USERFILES have
# none (ruling R26): they come from the environment or hart.env, and are exported empty when neither sets them.
for _n in HART_MQTT_BROKER HART_MQTT_PORT HART_JMRI_JSON HART_PI_SSH HART_PI_USERFILES HART_PI_WEB_HOST \
          HART_WIN_SSH_PORT; do
  eval "_v=\"\${_hart_def_${_n}:-}\""
  if [[ -z "$_v" ]]; then
    echo "load_env.sh: $_n has no default in $_hart_defaults" >&2
    for _k in $_hart_def_keys; do unset "_hart_def_${_k}"; done
    unset _hart_env_loaded _hart_def_keys _v _k
    return 1 2>/dev/null || exit 1
  fi
done
unset _v
_hart_default() {
  eval "printf '%s' \"\${_hart_def_$1:-}\""
}

# Older names follow the new one: MQTT_HOST and HART_MQTT_HOST for the broker, JMRI_JSON.
# PI_HOST is not read: only the STS and Docker helpers honoured it, and they put it first themselves.
# Each name the environment and hart.env leave unset takes its default. A name whose value is its default (taken
# here, or exported by a parent script that took it) is listed in HART_DEFAULTED, which hart_need below reads.
HART_DEFAULTED=""
_hart_export() {
  local name="$1" v d
  v="$(_hart_pick "" "$@")"
  d="$(_hart_default "$name")"
  [[ -n "$v" ]] || v="$d"
  [[ -z "$d" || "$v" != "$d" ]] || HART_DEFAULTED="$HART_DEFAULTED $name"
  export "$name=$v"
}
_hart_export HART_MQTT_BROKER MQTT_HOST HART_MQTT_HOST
_hart_export HART_MQTT_PORT
_hart_export HART_JMRI_JSON JMRI_JSON
_hart_export HART_PI_SSH
_hart_export HART_PI_USERFILES
_hart_export HART_PI_WEB_HOST
_hart_export HART_WIN_SSH
_hart_export HART_WIN_SSH_PORT
_hart_export HART_WIN_USERFILES
unset -f _hart_export
for _k in $_hart_def_keys; do
  unset "_hart_def_${_k}"
done
unset -f _hart_default
unset _k _hart_def_keys
unset _hart_defaults
for _n in $_hart_host_names; do
  unset "_hart_env_${_n}"
done
# Kept (not exported) so tools/hosts/redeploy_commit.sh passes exactly these to an old commit.
HART_HOST_NAMES="$_hart_host_names"
unset _n _hart_host_names

# hart_need NAME...: return 1, naming each one, unless the environment or hart.env set every NAME. A defaults.env
# value does not count: it names no LAN address (ruling R26), and what reaches a host needs the real one.
hart_need() {
  local n v missing=()
  for n in "$@"; do
    eval "v=\"\${${n}:-}\""
    [[ -n "$v" && " $HART_DEFAULTED " != *" $n "* ]] || missing+=("$n")
  done
  [[ ${#missing[@]} -eq 0 ]] && return 0
  echo "${missing[*]} not set on this machine: set it in tools/env/hart.env (hart.env.example lists it) or the" \
    "environment, to a value other than the one in tools/env/defaults.env" >&2
  return 1
}

# The JMRI profile PanelPro and CATS run on the Pi ("<name>.<id>"; its folder is ~/.jmri/<name>.jmri). The Pi's
# own launch_cats.sh runs without this repo and keeps a copy (tools/hosts/tests/test_host_copies.py).
export HART_PI_PROFILE="${HART_PI_PROFILE:-TCS_MQTT.3f32a166}"

export HART_RUNTIME_ROOT="${HART_RUNTIME_ROOT:-${HART_REPO_ROOT}}"
export HART_LIVE_ROOT="${HART_LIVE_ROOT:-${HART_REPO_ROOT}}"
export HART_OPS_ROOT="${HART_OPS_ROOT:-${HART_REPO_ROOT}/ops/hart-ops}"
export LCOS_BRIDGE_ROOT="${LCOS_BRIDGE_ROOT:-${HART_REPO_ROOT}/external/lcos-bridge}"
export STS_DOCKER_ROOT="${STS_DOCKER_ROOT:-${HART_REPO_ROOT}/external/sts-docker}"
export STS_HELPERS_ROOT="${STS_HELPERS_ROOT:-${HART_REPO_ROOT}/external/sts-helpers}"
export STS_DATA_ROOT="${STS_DATA_ROOT:-${HART_REPO_ROOT}/external/sts-docker-data}"

export STS_BACKUPS_DIR="${STS_BACKUPS_DIR:-${STS_DATA_ROOT}/backups}"
export STS_DATABASE_DIR="${STS_DATABASE_DIR:-${STS_DATA_ROOT}/database}"
export STS_IMAGES_DIR="${STS_IMAGES_DIR:-${STS_DATA_ROOT}/Rolling Stock photos}"

export HART_CAR_CARDS_ROOT="${HART_CAR_CARDS_ROOT:-${HART_REPO_ROOT}/ops/car-cards}"
export HART_CAR_IMAGES_FINAL="${HART_CAR_IMAGES_FINAL:-${HART_CAR_CARDS_ROOT}/car-images/CarImagesFinal}"
export HART_STS_HELPERS="${HART_STS_HELPERS:-${STS_HELPERS_ROOT}}"
export STS_DOCKER="${STS_DOCKER:-${STS_DOCKER_ROOT}}"
export COMPOSE_PROFILES="${COMPOSE_PROFILES:-build}"
# One layout (hartlib.layout.paths pins it); a stale value from an old archive README is replaced.
if [[ -n "${JMRI_LAYOUT:-}" && "$JMRI_LAYOUT" != hart ]]; then
  echo "load_env.sh: JMRI_LAYOUT=$JMRI_LAYOUT replaced by hart (the only layout)" >&2
fi
export JMRI_LAYOUT=hart
