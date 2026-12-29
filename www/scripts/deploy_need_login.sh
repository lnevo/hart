# shellcheck shell=bash
# The login check of deploy_hartrailroad.sh, sourced by it; tests/test_deploy_script.py runs its table of answers
# against this file alone.

# The portal and /admin/ show LAN addresses and device names: copy nothing unless the server asks for the login there.
# The passkey login (ADR-045) sends a visitor without its cookie to /oauth2/start, which must hand over to the
# identity provider's /authorize.
need_login() {  # need_login <address of status/ or admin/> <what is refused>
  local site="${1%/status/}" answer code start
  site="${site%/admin/}"
  answer="$(curl -s -o /dev/null -m 15 -w '%{http_code} %{redirect_url}' "$1" || true)"
  code="${answer%% *}"
  if [[ "$code" == 302 && "$answer" == "302 $site/oauth2/start?"* ]]; then
    start="$(curl -s -o /dev/null -m 15 -w '%{http_code} %{redirect_url}' "${answer#302 }" || true)"
    # why: 401 stands for "a login is asked for", so the copy goes on only when the hand-over is real
    if [[ "$start" == "302 https://auth.hartrailroad.com/authorize?"*"client_id="* ]]; then code=401; else code="${start%% *}"; fi
  fi
  if [[ "$code" != 401 ]]; then
    echo "Refusing to $2: $1 answered $code, not 401 or a redirect to the passkey login (its login is missing)." >&2
    exit 1
  fi
}
