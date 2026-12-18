#!/usr/bin/env bash
# Full installer/auth/API smoke test. Run only on an ephemeral Ubuntu CI runner.
set -Eeuo pipefail
umask 077

[[ "$(id -u)" -eq 0 ]] || {
  printf '%s\n' "Run this smoke test as root." >&2
  exit 2
}

readonly INSTALL_ROOT="/opt/waterwall-manager2"
readonly ENV_DIR="/etc/waterwall-manager2"
readonly SERVICE_FILE="/etc/systemd/system/waterwall-manager2.service"
readonly CORE_BINARY="/opt/waterwall-manager2/core/Waterwall"
readonly CORE_MANIFEST="/opt/waterwall-manager2/core/manifest.json"
readonly CORE_SERVICE_FILE="/etc/systemd/system/waterwall-manager2-core.service"
readonly CORE_CONTROL_DAEMON="/usr/local/libexec/waterwall-manager2-core-control.py"
readonly CORE_CONTROL_SERVICE_FILE="/etc/systemd/system/waterwall-manager2-core-control.service"
readonly CORE_CONTROL_SOCKET="/run/waterwall-manager2/core-control.sock"
readonly ACCOUNT_NAME="waterwall-manager2"
readonly STATE_DIR="/var/lib/waterwall-manager2"
readonly REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
readonly LOG_DIR="$(mktemp -d /tmp/wwm2-installer-smoke.XXXXXX)"
readonly INSTALL_LOG="$LOG_DIR/installer-output.log"
readonly COOKIE_JAR="$LOG_DIR/cookies.txt"
readonly RESPONSE="$LOG_DIR/response.json"
password=""
port_holder_pid=""
CURRENT_STAGE="preflight"

command -v script >/dev/null 2>&1 || {
  printf '%s\n' "The util-linux script command is required for the interactive installer smoke test." >&2
  exit 2
}
script --help 2>&1 | grep -q -- '--echo' || {
  printf '%s\n' "The util-linux script command must support --echo=never to protect test credentials." >&2
  exit 2
}

for path in "$INSTALL_ROOT" "$ENV_DIR" "$SERVICE_FILE"; do
  [[ ! -e "$path" && ! -L "$path" ]] || {
    printf '%s\n' "Refusing to overwrite pre-existing path: $path" >&2
    exit 2
  }
done
! getent passwd "$ACCOUNT_NAME" >/dev/null 2>&1 || {
  printf '%s\n' "Refusing to adopt a pre-existing service account." >&2
  exit 2
}

cleanup() {
  local status=$?
  trap - EXIT
  if [[ -n "$port_holder_pid" ]]; then
    kill "$port_holder_pid" >/dev/null 2>&1 || true
    wait "$port_holder_pid" 2>/dev/null || true
  fi
  if (( status != 0 )); then
    printf '[installer-smoke] Failed stage: %s\n' "$CURRENT_STAGE" >&2
    printf '[installer-smoke] Core service state (non-sensitive systemd fields):\n' >&2
    systemctl show waterwall-manager2-core.service \
      --property=LoadState --property=ActiveState --property=SubState --property=Result \
      --property=ExecMainCode --property=ExecMainStatus --property=NRestarts >&2 || true
    printf '[installer-smoke] Core controller state (non-sensitive systemd fields):\n' >&2
    systemctl show waterwall-manager2-core-control.service \
      --property=LoadState --property=ActiveState --property=SubState --property=Result \
      --property=ExecMainCode --property=ExecMainStatus --property=NRestarts >&2 || true
    printf '[installer-smoke] Core control socket directory and socket permissions:\n' >&2
    stat -c '%U:%G %a %F' /run/waterwall-manager2 /run/waterwall-manager2/core-control.sock >&2 || true
    printf '[installer-smoke] Recent controller-only diagnostics:\n' >&2
    journalctl -u waterwall-manager2-core-control.service -n 20 --no-pager >&2 || true
    printf '\n[installer-smoke] Installer output (private path redacted):\n' >&2
    if [[ -f "$INSTALL_LOG" ]]; then
      sed -E -e 's#(Panel URL: http://SERVER_IP:[0-9]+)/[A-Za-z0-9_-]{32,100}/#\1/[REDACTED]/#g' -e "s#${password:-DUMMY_REDACTION_SENTINEL}#[REDACTED]#g" "$INSTALL_LOG" | tail -n 80 >&2
    else
      printf '%s\n' "Installer output was not created." >&2
    fi
    printf '\\n[installer-smoke] Update output (credentials and private path redacted):\\n' >&2
    if [[ -f "$LOG_DIR/update-output.log" ]]; then
      python3 - "$LOG_DIR/update-output.log" "${password:-}" "${panel_path:-}" <<'PY' | tail -n 100 >&2
import pathlib, sys
content = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace")
for secret in sys.argv[2:]:
    if secret:
        content = content.replace(secret, "[REDACTED]")
sys.stdout.write(content)
PY
    else
      printf '%s\\n' "Update output was not created." >&2
    fi
  fi
  systemctl disable --now waterwall-manager2-core.service >/dev/null 2>&1 || true
  systemctl disable --now waterwall-manager2-core-control.service >/dev/null 2>&1 || true
  rm -f -- "$CORE_SERVICE_FILE" "$CORE_CONTROL_SERVICE_FILE" "$CORE_CONTROL_DAEMON"
  systemctl disable --now waterwall-manager2.service >/dev/null 2>&1 || true
  rm -f -- "$SERVICE_FILE"
  systemctl daemon-reload >/dev/null 2>&1 || true
  if getent passwd "$ACCOUNT_NAME" >/dev/null 2>&1; then
    userdel --remove "$ACCOUNT_NAME" >/dev/null 2>&1 || true
  fi
  rm -rf -- "$INSTALL_ROOT" "$ENV_DIR"
  rm -rf -- "$LOG_DIR"
  exit "$status"
}
trap cleanup EXIT

# Hold one TCP port open so the installer smoke test proves it rejects a
# user-selected busy port and asks the user to enter another one.
python3 - "$LOG_DIR/occupied-port" >/dev/null 2>&1 <<'PY' &
import socket, sys, time
listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(("0.0.0.0", 0))
listener.listen(1)
with open(sys.argv[1], "w", encoding="ascii") as output:
    output.write(str(listener.getsockname()[1]))
while True:
    time.sleep(3600)
PY
port_holder_pid=$!
for _ in $(seq 1 50); do
  [[ -s "$LOG_DIR/occupied-port" ]] && break
  sleep 0.1
done
[[ -s "$LOG_DIR/occupied-port" ]] || {
  printf '%s\n' "Could not reserve a busy TCP port for installer smoke." >&2
  exit 1
}
occupied_port="$(cat "$LOG_DIR/occupied-port")"
source "$REPO_ROOT/scripts/lib/panel-port.sh"
port="$(python3 - "$occupied_port" <<'PY'
import socket, sys
blocked = int(sys.argv[1])
for _ in range(200):
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("0.0.0.0", 0))
    candidate = probe.getsockname()[1]
    probe.close()
    if candidate != blocked:
        print(candidate)
        break
else:
    raise SystemExit("Could not allocate a free candidate panel port.")
PY
)"
wwm2_panel_http_port_available "$port" || {
  printf '%s\n' "The installer smoke test did not obtain a free panel port." >&2
  exit 1
}
password="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
admin_user="ci-admin"
install_branch="${WATERWALL_MANAGER2_INSTALL_BRANCH:-main}"

CURRENT_STAGE="interactive installer asks for a port and retries blank or occupied choices"
printf '%s\n' "" "$occupied_port" "$port" "YES" "$admin_user" "$password" "$password" \
  | script -q -e --echo=never -c "cd '$REPO_ROOT' && WATERWALL_MANAGER2_INSTALL_BRANCH='$install_branch' bash scripts/install.sh" /dev/null \
  >"$INSTALL_LOG"
grep -Fq "Choose HTTP panel TCP port (1024-65535): " "$INSTALL_LOG"
grep -Fq "A panel port is required. Enter a TCP port between 1024 and 65535." "$INSTALL_LOG"
grep -Fq "Port $occupied_port is already in use or unavailable. Choose another port." "$INSTALL_LOG"
prompt_count="$(grep -oF "Choose HTTP panel TCP port (1024-65535): " "$INSTALL_LOG" | wc -l)"
[[ "$prompt_count" -ge 3 ]] || {
  printf '%s\n' "Installer did not repeat the panel port question after blank/occupied choices." >&2
  exit 1
}

CURRENT_STAGE="Core binary and manifest validation"
if grep -Fq -- "$password" "$INSTALL_LOG"; then
  printf '%s\n' "Smoke test unexpectedly exposed its generated administrator password in terminal output." >&2
  exit 1
fi
grep -q "Installation completed" "$INSTALL_LOG"
grep -q "Official WaterWall Core v1.6.4 installed and checksum-verified" "$INSTALL_LOG"
grep -q "Panel URL: http://SERVER_IP:$port/" "$INSTALL_LOG"
[[ -x "$CORE_BINARY" && -r "$CORE_MANIFEST" ]]
"$CORE_BINARY" --version | grep -Fxq "Waterwall version 1.6.4"
python3 - "$CORE_MANIFEST" <<'PY'
import json, sys
manifest = json.load(open(sys.argv[1], encoding="utf-8"))
assert manifest["version"] == "1.6.4"
assert manifest["release"] == "v1.6.4"
assert manifest["architecture"] in {"linux-x64", "linux-arm64"}
assert manifest["checksum_verified"] is True
assert len(manifest["sha256"]) == 64
PY
systemctl is-active --quiet waterwall-manager2.service
systemctl is-enabled --quiet waterwall-manager2.service
[[ -f "$CORE_SERVICE_FILE" && -r "$CORE_CONTROL_DAEMON" && -f "$CORE_CONTROL_SERVICE_FILE" ]]
[[ -S "$CORE_CONTROL_SOCKET" ]]
[[ "$(stat -c '%a' "$CORE_CONTROL_SOCKET")" == "660" ]]
[[ "$(stat -c '%G' "$CORE_CONTROL_SOCKET")" == "$ACCOUNT_NAME" ]]
grep -q "ReadWritePaths=$STATE_DIR/core-runtime" "$CORE_SERVICE_FILE"
grep -q "SuccessExitStatus=143 SIGTERM" "$CORE_SERVICE_FILE"
grep -q "SuccessExitStatus=SIGTERM" "$CORE_CONTROL_SERVICE_FILE"
systemctl is-active --quiet waterwall-manager2-core-control.service
! systemctl is-active --quiet waterwall-manager2-core.service
[[ "$(stat -c '%a' "$CORE_CONTROL_SOCKET")" == "660" ]]

CURRENT_STAGE="private panel path parsing"
# Extract the generated private URL without printing or persisting it outside
# this mode-0700 temporary directory.
panel_path="$(python3 - "$INSTALL_LOG" "$port" <<'PY'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
port = re.escape(sys.argv[2])
match = re.search(rf"Panel URL: http://SERVER_IP:{port}(/[A-Za-z0-9_-]{{32,100}})/", text)
if not match:
    raise SystemExit("Installer did not print a valid path-based panel URL.")
print(match.group(1))
PY
)"
base_url="http://127.0.0.1:$port$panel_path"

CURRENT_STAGE="HTTP path routing and public endpoint checks"
# The root path is not a panel alias. Only the exact installer path works.
root_status="$(curl --silent --output /dev/null --write-out '%{http_code}' "http://127.0.0.1:$port/api/health")"
[[ "$root_status" == "404" ]]

curl --fail --silent --show-error "$base_url/" | grep -q "WaterWall Manager 2"
curl --fail --silent --show-error "$base_url/api/health" | grep -q '"status":"ok"'

unauth_status="$(curl --silent --output /dev/null --write-out '%{http_code}' "$base_url/api/logs")"
[[ "$unauth_status" == "401" ]]

origin="http://127.0.0.1:$port"
CURRENT_STAGE="authentication and CSRF checks"
unauth_core_status="$(curl --silent --output /dev/null --write-out '%{http_code}' "$base_url/api/core/status")"
[[ "$unauth_core_status" == "401" ]]
login_body="$(printf '{"username":"%s","password":"%s"}' "$admin_user" "$password")"
login_response="$(curl --fail --silent --show-error \
  --cookie-jar "$COOKIE_JAR" --cookie "$COOKIE_JAR" \
  -H "Origin: $origin" -H "Content-Type: application/json" \
  --data "$login_body" "$base_url/api/auth/login")"
csrf_token="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["csrf_token"])' <<<"$login_response")"
[[ ${#csrf_token} -ge 32 ]]

# A mutation without CSRF must be rejected even after login.
missing_csrf_status="$(curl --silent --output /dev/null --write-out '%{http_code}' \
  --cookie "$COOKIE_JAR" -H "Origin: $origin" -H "Content-Type: application/json" \
  --data '{}' "$base_url/api/recipes/tcp.encrypted-forward/build")"
[[ "$missing_csrf_status" == "403" ]]

build_body='{"local_port":25001,"client_listen_address":"127.0.0.1","server_listen_address":"127.0.0.1","server_address":"203.0.113.10","server_port":25002,"destination_address":"127.0.0.1","destination_port":22}'
curl --fail --silent --show-error \
  --cookie "$COOKIE_JAR" \
  -H "Origin: $origin" -H "X-CSRF-Token: $csrf_token" -H "Content-Type: application/json" \
  --data "$build_body" "$base_url/api/recipes/tcp.encrypted-forward/build" >"$RESPONSE"

CURRENT_STAGE="official Core service and two-endpoint traffic roundtrip"
roundtrip_session="$LOG_DIR/core-roundtrip-session.json"
python3 - "$roundtrip_session" "$base_url" "$origin" "$csrf_token" <<'PY'
import json, os, sys
path, base_url, origin, csrf = sys.argv[1:]
with open(path, "x", encoding="utf-8") as handle:
    json.dump({"base_url": base_url, "origin": origin, "csrf_token": csrf}, handle)
os.chmod(path, 0o600)
PY
python3 scripts/tests/core-roundtrip.py "$roundtrip_session" "$COOKIE_JAR" "$ACCOUNT_NAME" "$CORE_BINARY" "$STATE_DIR"

CURRENT_STAGE="official Core encrypted UDP datagram roundtrip"
udp_roundtrip_session="$LOG_DIR/udp-core-roundtrip-session.json"
python3 - "$udp_roundtrip_session" "$base_url" "$origin" "$csrf_token" <<'PY'
import json, os, sys
path, base_url, origin, csrf = sys.argv[1:]
with open(path, "x", encoding="utf-8") as handle:
    json.dump({"base_url": base_url, "origin": origin, "csrf_token": csrf}, handle)
os.chmod(path, 0o600)
PY
python3 scripts/tests/udp-core-roundtrip.py "$udp_roundtrip_session" "$COOKIE_JAR" "$ACCOUNT_NAME" "$CORE_BINARY" "$STATE_DIR"

CURRENT_STAGE="two independent Manager 2 panels and real Core traffic roundtrip"
two_manager_session="$LOG_DIR/two-manager-session.json"
python3 - "$two_manager_session" "$base_url" "$origin" "$csrf_token" <<'PY'
import json, os, sys
path, base_url, origin, csrf = sys.argv[1:]
with open(path, "x", encoding="utf-8") as handle:
    json.dump({"base_url": base_url, "origin": origin, "csrf_token": csrf}, handle)
os.chmod(path, 0o600)
PY
python3 scripts/tests/two-manager-roundtrip.py "$two_manager_session" "$COOKIE_JAR" "$ACCOUNT_NAME" "$CORE_BINARY" "$CORE_MANIFEST" "$STATE_DIR" "$INSTALL_ROOT/source"

CURRENT_STAGE="recipe generation and diagnostics export"
python3 - "$RESPONSE" "$base_url" "$COOKIE_JAR" "$origin" <<'PY'
import json
import subprocess
import sys

response_path, base_url, cookie_jar, origin = sys.argv[1:]
payload = json.load(open(response_path, encoding="utf-8"))
assert payload["ok"] is True
assert payload["configs"]["client"]["config"]["nodes"][1]["settings"] == payload["configs"]["server"]["config"]["nodes"][1]["settings"]
secret = payload["configs"]["client"]["config"]["nodes"][1]["settings"]["password"]

logs = subprocess.check_output(
    ["curl", "--fail", "--silent", "--show-error", "--cookie", cookie_jar,
     "-H", f"Origin: {origin}", f"{base_url}/api/logs/export"],
    text=True,
)
bundle = json.loads(logs)
serialized = json.dumps(bundle)
assert secret not in serialized
assert "203.0.113.10" not in serialized
assert '"nodes"' not in serialized
assert bundle["privacy"]["includes_credentials_or_private_keys"] is False

core_status = subprocess.check_output(
    ["curl", "--fail", "--silent", "--show-error", "--cookie", cookie_jar,
     "-H", f"Origin: {origin}", f"{base_url}/api/core/status"],
    text=True,
)
core = json.loads(core_status)
assert core["installed"] is True
assert core["version"] == "1.6.4"
assert core["release"] == "v1.6.4"
assert core["checksum_verified"] is True
assert core["configured"] is True
assert core["runtime_state"] == "stopped"
assert core["role"] == "server"
assert core["service_state"] == "inactive"
PY


CURRENT_STAGE="rollback-safe in-place update and persistent settings"
file_digest() { sha256sum "$1" | awk '{print $1}'; }
state_digest() {
  find "$STATE_DIR" -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum | awk '{print $1}'
}
env_digest_before="$(file_digest "$ENV_DIR/manager.env")"
state_digest_before="$(state_digest)"
core_binary_digest_before="$(file_digest "$CORE_BINARY")"
core_manifest_digest_before="$(file_digest "$CORE_MANIFEST")"
panel_unit_digest_before="$(file_digest "$SERVICE_FILE")"
core_unit_digest_before="$(file_digest "$CORE_SERVICE_FILE")"
controller_unit_digest_before="$(file_digest "$CORE_CONTROL_SERVICE_FILE")"
core_state_before="$(systemctl is-active waterwall-manager2-core.service 2>/dev/null || true)"
controller_state_before="$(systemctl is-active waterwall-manager2-core-control.service 2>/dev/null || true)"

env WATERWALL_MANAGER2_UPDATE_BRANCH="$install_branch" bash "$REPO_ROOT/scripts/update.sh" >"$LOG_DIR/update-output.log" 2>&1
CURRENT_STAGE="update command reported successful completion"
grep -Fq "Update completed successfully." "$LOG_DIR/update-output.log"
! grep -Fq -- "$password" "$LOG_DIR/update-output.log"
! grep -Fq -- "$panel_path" "$LOG_DIR/update-output.log"

CURRENT_STAGE="updated panel service remains active"
systemctl is-active --quiet waterwall-manager2.service

CURRENT_STAGE="updated panel health endpoint responds"
curl --fail --silent --show-error "$base_url/api/health" | grep -q '"status":"ok"'

CURRENT_STAGE="existing signed administrator session remains valid"
# The existing signed session must remain valid because its signing secret is preserved.
curl --fail --silent --show-error --cookie "$COOKIE_JAR" -H "Origin: $origin" \
  "$base_url/api/core/status" >/dev/null

CURRENT_STAGE="private administrator and panel settings are unchanged"
[[ "$(file_digest "$ENV_DIR/manager.env")" == "$env_digest_before" ]]

CURRENT_STAGE="Core runtime files are unchanged"
[[ "$(state_digest)" == "$state_digest_before" ]]

CURRENT_STAGE="official Core binary and manifest are unchanged"
[[ "$(file_digest "$CORE_BINARY")" == "$core_binary_digest_before" ]]
[[ "$(file_digest "$CORE_MANIFEST")" == "$core_manifest_digest_before" ]]

CURRENT_STAGE="systemd service definitions are unchanged"
[[ "$(file_digest "$SERVICE_FILE")" == "$panel_unit_digest_before" ]]
[[ "$(file_digest "$CORE_SERVICE_FILE")" == "$core_unit_digest_before" ]]
[[ "$(file_digest "$CORE_CONTROL_SERVICE_FILE")" == "$controller_unit_digest_before" ]]

CURRENT_STAGE="Core service runtime states are unchanged"
[[ "$(systemctl is-active waterwall-manager2-core.service 2>/dev/null || true)" == "$core_state_before" ]]
[[ "$(systemctl is-active waterwall-manager2-core-control.service 2>/dev/null || true)" == "$controller_state_before" ]]

printf '%s\n' "Safe in-place update preserved administrator settings, panel URL/session, Core binary, Core runtime files and systemd configuration."

printf '%s\n' "Manager 2 installer, path routing, login, CSRF, recipe generation and diagnostics smoke test passed."
