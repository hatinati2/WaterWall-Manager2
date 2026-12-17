#!/usr/bin/env bash
# Safe in-place WaterWall Manager 2 application updater.
# Usage: curl -fsSL https://raw.githubusercontent.com/hatinati2/WaterWall-Manager2/main/scripts/update.sh | sudo bash

set -Eeuo pipefail
set +x
umask 077

readonly REPOSITORY_URL="https://github.com/hatinati2/WaterWall-Manager2.git"
readonly UPDATE_BRANCH="${WATERWALL_MANAGER2_UPDATE_BRANCH:-main}"
readonly INSTALL_ROOT="/opt/waterwall-manager2"
readonly SOURCE_DIR="${INSTALL_ROOT}/source"
readonly VENV_DIR="${INSTALL_ROOT}/venv"
readonly ENV_DIR="/etc/waterwall-manager2"
readonly ENV_FILE="${ENV_DIR}/manager.env"
readonly SERVICE_NAME="waterwall-manager2.service"
readonly SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}"
readonly ACCOUNT_NAME="waterwall-manager2"
readonly STATE_DIR="/var/lib/waterwall-manager2"
readonly CORE_DIR="${INSTALL_ROOT}/core"
readonly CORE_BINARY="${CORE_DIR}/Waterwall"
readonly CORE_MANIFEST="${CORE_DIR}/manifest.json"
readonly CORE_SERVICE_NAME="waterwall-manager2-core.service"
readonly CORE_SERVICE_FILE="/etc/systemd/system/${CORE_SERVICE_NAME}"
readonly CORE_CONTROL_SERVICE_NAME="waterwall-manager2-core-control.service"
readonly CORE_CONTROL_SERVICE_FILE="/etc/systemd/system/${CORE_CONTROL_SERVICE_NAME}"

UPDATE_WORK_DIR=""
SOURCE_BACKED_UP=0
VENV_BACKED_UP=0
NEW_SOURCE_INSTALLED=0
NEW_VENV_INSTALLED=0
PANEL_WAS_ACTIVE=0
UPDATE_COMMITTED=0

log() { printf '[WaterWall Manager 2] %s\n' "$*"; }
die() { printf '[WaterWall Manager 2] ERROR: %s\n' "$*" >&2; exit 1; }

rollback_and_cleanup() {
  local status=$?
  trap - EXIT
  if (( status != 0 && UPDATE_COMMITTED == 0 )); then
    printf '\n[WaterWall Manager 2] Update failed; restoring the previous panel application.\n' >&2
    if (( NEW_SOURCE_INSTALLED == 1 )); then
      rm -rf -- "$SOURCE_DIR" || true
    fi
    if (( NEW_VENV_INSTALLED == 1 )); then
      rm -rf -- "$VENV_DIR" || true
    fi
    if (( SOURCE_BACKED_UP == 1 )) && [[ -d "${UPDATE_WORK_DIR}/source.previous" ]]; then
      mv -- "${UPDATE_WORK_DIR}/source.previous" "$SOURCE_DIR" || status=1
    fi
    if (( VENV_BACKED_UP == 1 )) && [[ -d "${UPDATE_WORK_DIR}/venv.previous" ]]; then
      mv -- "${UPDATE_WORK_DIR}/venv.previous" "$VENV_DIR" || status=1
    fi
    if (( PANEL_WAS_ACTIVE == 1 )); then
      systemctl start "$SERVICE_NAME" >/dev/null 2>&1 || {
        printf '[WaterWall Manager 2] ERROR: The previous panel service could not be restarted.\n' >&2
        status=1
      }
    fi
    printf '[WaterWall Manager 2] Existing panel settings and Core runtime files were not intentionally changed.\n' >&2
  fi
  if [[ -n "$UPDATE_WORK_DIR" && -d "$UPDATE_WORK_DIR" ]]; then
    rm -rf -- "$UPDATE_WORK_DIR" || status=1
  fi
  exit "$status"
}
trap rollback_and_cleanup EXIT

[[ "$(id -u)" -eq 0 ]] || die "Run the updater as root: sudo bash update.sh"
[[ -r /etc/os-release ]] || die "Cannot identify this operating system."
# shellcheck disable=SC1091
source /etc/os-release
[[ "${ID:-}" == "ubuntu" ]] || die "This updater currently supports Ubuntu 24.04 or newer only."
dpkg --compare-versions "${VERSION_ID:-0}" ge "24.04" || die "Ubuntu 24.04 or newer is required."

for command_name in git python3 node npm systemctl getent stat chown chmod runuser curl install mkdir mktemp mv rm flock sha256sum sed seq sleep; do
  command -v "$command_name" >/dev/null 2>&1 || die "$command_name is required."
done

git check-ref-format --branch "$UPDATE_BRANCH" >/dev/null 2>&1 || die "WATERWALL_MANAGER2_UPDATE_BRANCH is not a valid Git branch name."
python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' || die "Python 3.11 or newer is required."
node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 20 ? 0 : 1)' || die "Node.js 20 or newer is required."

[[ -d "$INSTALL_ROOT" && ! -L "$INSTALL_ROOT" ]] || die "An existing Manager 2 installation was not found."
[[ -d "$SOURCE_DIR" && ! -L "$SOURCE_DIR" ]] || die "The installed application source directory is missing."
[[ -d "$VENV_DIR" && ! -L "$VENV_DIR" ]] || die "The installed Python environment is missing."
[[ -d "$ENV_DIR" && ! -L "$ENV_DIR" && -f "$ENV_FILE" && ! -L "$ENV_FILE" ]] || die "The private panel settings file is missing."
[[ -f "$SERVICE_FILE" && ! -L "$SERVICE_FILE" ]] || die "The Manager 2 systemd service file is missing."
[[ -f "$CORE_SERVICE_FILE" && ! -L "$CORE_SERVICE_FILE" ]] || die "The managed Core systemd service file is missing."
[[ -f "$CORE_CONTROL_SERVICE_FILE" && ! -L "$CORE_CONTROL_SERVICE_FILE" ]] || die "The Core control service file is missing."
[[ -x "$CORE_BINARY" && -f "$CORE_MANIFEST" ]] || die "The installed official Core binary or manifest is missing."
[[ -x "$VENV_DIR/bin/python" && -f "$SOURCE_DIR/backend/requirements.txt" && -f "$SOURCE_DIR/frontend/package.json" ]] || die "The installed application layout is not recognized."

account_record="$(getent passwd "$ACCOUNT_NAME" 2>/dev/null)" || die "The dedicated Manager 2 service account is missing."
IFS=: read -r account_name _ _ _ _ account_home account_shell <<<"$account_record"
[[ "$account_name" == "$ACCOUNT_NAME" && "$account_home" == "$STATE_DIR" && "$account_shell" == "/usr/sbin/nologin" ]] || die "The Manager 2 service account does not match the expected restricted account."
getent group "$ACCOUNT_NAME" >/dev/null 2>&1 || die "The dedicated Manager 2 service group is missing."

grep -Fq "WorkingDirectory=$SOURCE_DIR" "$SERVICE_FILE" || die "The panel service does not use the expected application directory."
grep -Fq "EnvironmentFile=$ENV_FILE" "$SERVICE_FILE" || die "The panel service does not use the expected private settings file."
grep -Fq "ExecStart=$VENV_DIR/bin/python -m waterwall_manager2.server" "$SERVICE_FILE" || die "The panel service command does not match the supported installation."

[[ "$(stat -c '%U:%G' "$ENV_FILE")" == "root:$ACCOUNT_NAME" ]] || die "The private panel settings file has unexpected ownership."
[[ "$(stat -c '%a' "$ENV_FILE")" == "640" ]] || die "The private panel settings file has unexpected permissions."

# Read only the non-secret port and private path without sourcing or printing
# the environment file. These values are used solely for a loopback health check.
panel_settings="$(python3 - "$ENV_FILE" <<'PY'
import re
import sys

wanted = {}
with open(sys.argv[1], encoding="utf-8") as handle:
    for raw in handle:
        line = raw.rstrip("\n")
        for key in ("WATERWALL_MANAGER2_PORT", "WATERWALL_MANAGER2_BASE_PATH"):
            prefix = key + "="
            if line.startswith(prefix):
                wanted[key] = line[len(prefix):]

port = wanted.get("WATERWALL_MANAGER2_PORT", "")
base = wanted.get("WATERWALL_MANAGER2_BASE_PATH", "")
if not re.fullmatch(r"[0-9]{1,5}", port):
    raise SystemExit(2)
if not 1024 <= int(port) <= 65535:
    raise SystemExit(2)
if not re.fullmatch(r"/[A-Za-z0-9_-]{32,100}", base):
    raise SystemExit(2)
print(port)
print(base)
PY
)" || die "The private panel settings could not be safely validated."
panel_port="$(printf '%s\n' "$panel_settings" | sed -n '1p')"
panel_base_path="$(printf '%s\n' "$panel_settings" | sed -n '2p')"
unset panel_settings
[[ -n "$panel_port" && -n "$panel_base_path" ]] || die "The private panel settings could not be safely validated."

# Prevent two updater instances from replacing the same application at once.
exec 9>/run/lock/waterwall-manager2-update.lock
flock -n 9 || die "Another Manager 2 update is already running."

if systemctl is-active --quiet "$SERVICE_NAME"; then
  PANEL_WAS_ACTIVE=1
  health_url="http://127.0.0.1:${panel_port}${panel_base_path}/api/health"
  curl --fail --silent --max-time 3 --output /dev/null "$health_url" >/dev/null 2>&1 || die "The currently running panel did not pass its local health check; no files were changed."
  unset health_url
fi

UPDATE_WORK_DIR="$(mktemp -d "${INSTALL_ROOT}/.update.XXXXXX")"
chown root:"$ACCOUNT_NAME" "$UPDATE_WORK_DIR"
chmod 0710 "$UPDATE_WORK_DIR"
log "Downloading the Manager 2 application source (branch: $UPDATE_BRANCH)."
git clone --quiet --depth 1 --branch "$UPDATE_BRANCH" "$REPOSITORY_URL" "$UPDATE_WORK_DIR/source" || die "Could not download the selected application branch."
[[ -f "$UPDATE_WORK_DIR/source/backend/requirements.txt" && -f "$UPDATE_WORK_DIR/source/frontend/package.json" ]] || die "The downloaded branch does not contain a valid Manager 2 application."

log "Building the English panel."
chown -R "$ACCOUNT_NAME:$ACCOUNT_NAME" "$UPDATE_WORK_DIR/source"
# Keep npm and build caches inside the temporary update workspace. The service
# account's HOME is its persistent state directory, which must remain untouched.
install -d -o "$ACCOUNT_NAME" -g "$ACCOUNT_NAME" -m 0700 "$UPDATE_WORK_DIR/build-home"
runuser -u "$ACCOUNT_NAME" -- env \
  HOME="$UPDATE_WORK_DIR/build-home" \
  NPM_CONFIG_CACHE="$UPDATE_WORK_DIR/build-home/.npm" \
  bash -c 'cd "$1/frontend" && npm install --no-audit --no-fund && npm run build' _ "$UPDATE_WORK_DIR/source"
[[ -f "$UPDATE_WORK_DIR/source/frontend/dist/index.html" ]] || die "The frontend build did not produce its expected output."
chown -R root:"$ACCOUNT_NAME" "$UPDATE_WORK_DIR/source"
chmod -R g+rX,o-rwx "$UPDATE_WORK_DIR/source"

log "Switching the panel application while preserving its private settings and Core runtime."
if (( PANEL_WAS_ACTIVE == 1 )); then
  systemctl stop "$SERVICE_NAME"
fi

mv -- "$SOURCE_DIR" "$UPDATE_WORK_DIR/source.previous"
SOURCE_BACKED_UP=1
mv -- "$VENV_DIR" "$UPDATE_WORK_DIR/venv.previous"
VENV_BACKED_UP=1

# Build the venv at its final absolute path. Python venv script shebangs are
# path-specific, so the environment must not be built in a temporary directory
# and then moved into place.
mkdir -m 0755 "$VENV_DIR"
NEW_VENV_INSTALLED=1
python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/python" -m pip install --upgrade pip
"$VENV_DIR/bin/python" -m pip install -r "$UPDATE_WORK_DIR/source/backend/requirements.txt"
chown -R root:"$ACCOUNT_NAME" "$VENV_DIR"
chmod -R g+rX,o-rwx "$VENV_DIR"

mv -- "$UPDATE_WORK_DIR/source" "$SOURCE_DIR"
NEW_SOURCE_INSTALLED=1

if (( PANEL_WAS_ACTIVE == 1 )); then
  systemctl start "$SERVICE_NAME"
  health_url="http://127.0.0.1:${panel_port}${panel_base_path}/api/health"
  healthy=0
  for _ in $(seq 1 30); do
    if systemctl is-active --quiet "$SERVICE_NAME" && curl --fail --silent --max-time 2 --output /dev/null "$health_url" >/dev/null 2>&1; then
      healthy=1
      break
    fi
    sleep 1
  done
  unset health_url
  (( healthy == 1 )) || die "The updated panel did not pass its local health check."
fi

UPDATE_COMMITTED=1
log "Update completed successfully."
if (( PANEL_WAS_ACTIVE == 1 )); then
  log "The panel service is active."
else
  log "The panel service was inactive before the update and remains stopped."
fi
log "Administrator credentials, panel URL settings, the official Core binary, and Core runtime files were preserved."
log "The Core service and firewall rules were not changed."
