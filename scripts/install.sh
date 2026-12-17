#!/usr/bin/env bash
# WaterWall Manager 2 one-line installer.
# Usage: curl -fsSL https://raw.githubusercontent.com/hatinati2/WaterWall-Manager2/main/scripts/install.sh | sudo bash

set -Eeuo pipefail
set +x
umask 077

readonly REPOSITORY_URL="https://github.com/hatinati2/WaterWall-Manager2.git"
readonly REPOSITORY_BRANCH="${WATERWALL_MANAGER2_INSTALL_BRANCH:-main}"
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
readonly CORE_RUNTIME_DIR="${STATE_DIR}/core-runtime"
readonly CORE_CONTROL_SERVICE_NAME="waterwall-manager2-core-control.service"
readonly CORE_CONTROL_SERVICE_FILE="/etc/systemd/system/${CORE_CONTROL_SERVICE_NAME}"
readonly CORE_CONTROL_DAEMON="/usr/local/libexec/waterwall-manager2-core-control.py"

INSTALL_COMMITTED=0
INSTALL_ROOT_CREATED=0
INSTALL_ACCOUNT_CREATED=0
INSTALL_SERVICE_CREATED=0
INSTALL_CORE_SERVICE_CREATED=0
INSTALL_CORE_CONTROL_SERVICE_CREATED=0
INSTALL_CORE_CONTROL_DAEMON_CREATED=0
INSTALL_ENV_DIR_CREATED=0
TEMP_CLONE=""

log() { printf '[WaterWall Manager 2] %s\n' "$*"; }
die() { printf '[WaterWall Manager 2] ERROR: %s\n' "$*" >&2; exit 1; }

cleanup_on_error() {
  local status=$?
  trap - EXIT
  if (( status != 0 && INSTALL_COMMITTED == 0 )); then
    printf '\n[WaterWall Manager 2] Installation stopped (exit %s); rolling back this attempt only.\n' "$status" >&2

    if (( INSTALL_SERVICE_CREATED == 1 )); then
      systemctl disable --now "$SERVICE_NAME" >/dev/null 2>&1 || true
      rm -f -- "$SERVICE_FILE" || status=1
      systemctl daemon-reload >/dev/null 2>&1 || status=1
    fi
    if (( INSTALL_CORE_SERVICE_CREATED == 1 )); then
      systemctl disable --now "$CORE_SERVICE_NAME" >/dev/null 2>&1 || true
      rm -f -- "$CORE_SERVICE_FILE" || status=1
      systemctl daemon-reload >/dev/null 2>&1 || status=1
    fi
    if (( INSTALL_CORE_CONTROL_SERVICE_CREATED == 1 )); then
      systemctl disable --now "$CORE_CONTROL_SERVICE_NAME" >/dev/null 2>&1 || true
      rm -f -- "$CORE_CONTROL_SERVICE_FILE" || status=1
      systemctl daemon-reload >/dev/null 2>&1 || status=1
    fi
    if (( INSTALL_CORE_CONTROL_DAEMON_CREATED == 1 )); then
      rm -f -- "$CORE_CONTROL_DAEMON" || status=1
    fi
    if (( INSTALL_ENV_DIR_CREATED == 1 )) && [[ -d "$ENV_DIR" && ! -L "$ENV_DIR" ]]; then
      rm -f -- "$ENV_FILE" || status=1
      rmdir "$ENV_DIR" 2>/dev/null || true
    fi
    if (( INSTALL_ROOT_CREATED == 1 )) && [[ -d "$INSTALL_ROOT" && ! -L "$INSTALL_ROOT" ]]; then
      rm -rf -- "$INSTALL_ROOT" || status=1
    fi
    if (( INSTALL_ACCOUNT_CREATED == 1 )); then
      if account_record="$(getent passwd "$ACCOUNT_NAME" 2>/dev/null)"; then
        IFS=: read -r account_name _ _ _ _ account_home account_shell <<<"$account_record"
        if [[ "$account_name" == "$ACCOUNT_NAME" && "$account_home" == "$STATE_DIR" && "$account_shell" == "/usr/sbin/nologin" ]]; then
          userdel --remove "$ACCOUNT_NAME" >/dev/null 2>&1 || status=1
          getent group "$ACCOUNT_NAME" >/dev/null 2>&1 && groupdel "$ACCOUNT_NAME" >/dev/null 2>&1 || true
        fi
      fi
    fi
    printf '[WaterWall Manager 2] Existing WaterWall installations, services, firewall rules and unrelated files were not intentionally changed.\n' >&2
  fi
  if [[ -n "$TEMP_CLONE" && -d "$TEMP_CLONE" ]]; then
    rm -rf -- "$TEMP_CLONE"
  fi
  exit "$status"
}
trap cleanup_on_error EXIT

[[ "$(id -u)" -eq 0 ]] || die "Run the installer as root: sudo bash install.sh"
[[ -r /etc/os-release ]] || die "Cannot identify this operating system."
# shellcheck disable=SC1091
source /etc/os-release
[[ "${ID:-}" == "ubuntu" ]] || die "This installer currently supports Ubuntu 24.04 or newer only."
dpkg --compare-versions "${VERSION_ID:-0}" ge "24.04" || die "Ubuntu 24.04 or newer is required."

for command_name in git python3 node npm systemctl getent useradd userdel groupdel install mkdir rmdir id stat chown chmod runuser curl dpkg seq sha256sum uname; do
  command -v "$command_name" >/dev/null 2>&1 || die "$command_name is required. Install it before running this installer."
done

git check-ref-format --branch "$REPOSITORY_BRANCH" >/dev/null 2>&1 || die "WATERWALL_MANAGER2_INSTALL_BRANCH is not a valid Git branch name."
python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' || die "Python 3.11 or newer is required."
node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 20 ? 0 : 1)' || die "Node.js 20 or newer is required."
python3 -m venv --help >/dev/null 2>&1 || die "Python venv support is required."

[[ ! -e "$INSTALL_ROOT" && ! -L "$INSTALL_ROOT" ]] || die "$INSTALL_ROOT already exists. The installer will not overwrite an existing installation."
[[ ! -e "$ENV_DIR" && ! -L "$ENV_DIR" ]] || die "$ENV_DIR already exists. The installer will not overwrite existing panel settings."
[[ ! -e "$SERVICE_FILE" && ! -L "$SERVICE_FILE" ]] || die "$SERVICE_FILE already exists. The installer will not replace an existing service."
[[ ! -e "$CORE_SERVICE_FILE" && ! -L "$CORE_SERVICE_FILE" ]] || die "$CORE_SERVICE_FILE already exists. The installer will not replace an existing Core service."
[[ ! -e "$CORE_CONTROL_SERVICE_FILE" && ! -L "$CORE_CONTROL_SERVICE_FILE" ]] || die "$CORE_CONTROL_SERVICE_FILE already exists. The installer will not replace an existing control service."
[[ ! -e "$CORE_CONTROL_DAEMON" && ! -L "$CORE_CONTROL_DAEMON" ]] || die "$CORE_CONTROL_DAEMON already exists. The installer will not replace an existing controller."
! getent passwd "$ACCOUNT_NAME" >/dev/null 2>&1 || die "The $ACCOUNT_NAME account already exists. The installer will not adopt it."
! getent group "$ACCOUNT_NAME" >/dev/null 2>&1 || die "The $ACCOUNT_NAME group already exists. The installer will not adopt it."

TEMP_CLONE="$(mktemp -d /tmp/waterwall-manager2-install.XXXXXX)"
log "Downloading WaterWall Manager 2 source (branch: $REPOSITORY_BRANCH)."
git clone --quiet --depth 1 --branch "$REPOSITORY_BRANCH" "$REPOSITORY_URL" "$TEMP_CLONE/source" || die "Could not download the selected repository branch."

# All interactive input is collected before creating accounts, services or install paths.
# shellcheck source=lib/panel-port.sh
source "$TEMP_CLONE/source/scripts/lib/panel-port.sh"
# shellcheck source=lib/admin-setup.sh
source "$TEMP_CLONE/source/scripts/lib/admin-setup.sh"
# shellcheck source=lib/core-install.sh
source "$TEMP_CLONE/source/scripts/lib/core-install.sh"
log "Choose the HTTP panel port and administrator credentials."
wwm2_prompt_panel_install_settings || die "Panel setup was not completed."

wwm2_select_core_asset || die "This server CPU architecture is not supported by the pinned official WaterWall Core release."
CORE_ARCHIVE="$TEMP_CLONE/$WWM2_CORE_ASSET"
CORE_STAGED_BINARY="$TEMP_CLONE/Waterwall"
log "Downloading official WaterWall Core $WWM2_CORE_RELEASE ($WWM2_CORE_ARCH)."
wwm2_download_core_archive "$CORE_ARCHIVE" || die "Could not verify the official WaterWall Core download."
wwm2_extract_core_binary "$CORE_ARCHIVE" "$CORE_STAGED_BINARY" || die "Could not extract the official WaterWall Core binary."
wwm2_verify_core_binary "$CORE_STAGED_BINARY" || die "The downloaded WaterWall Core binary failed its version check."

# Recheck port availability immediately before host changes.
wwm2_panel_http_port_available "$WWM2_PANEL_HTTP_PORT" || die "The selected panel port is no longer available."

log "Creating the dedicated Manager 2 service account."
useradd --system --user-group --create-home --home-dir "$STATE_DIR" --shell /usr/sbin/nologin "$ACCOUNT_NAME"
INSTALL_ACCOUNT_CREATED=1
chmod 0700 "$STATE_DIR"

log "Installing application files and the verified WaterWall Core binary."
install -d -o root -g "$ACCOUNT_NAME" -m 0750 "$INSTALL_ROOT"
INSTALL_ROOT_CREATED=1
install -d -o root -g "$ACCOUNT_NAME" -m 0750 "$CORE_DIR"
install -o root -g "$ACCOUNT_NAME" -m 0750 "$CORE_STAGED_BINARY" "$CORE_BINARY"
CORE_MANIFEST_TEMP="$(mktemp "$CORE_DIR/.manifest.XXXXXX")"
python3 - "$CORE_MANIFEST_TEMP" "$WWM2_CORE_VERSION" "$WWM2_CORE_RELEASE" "$WWM2_CORE_ARCH" "$WWM2_CORE_ASSET" "$WWM2_CORE_SHA256" <<'PY'
import json, sys
path, version, release, architecture, asset, digest = sys.argv[1:]
manifest = {
    "schema_version": 1,
    "version": version,
    "release": release,
    "architecture": architecture,
    "asset": asset,
    "sha256": digest,
    "checksum_verified": True,
    "runtime_state": "not_configured",
}
with open(path, "w", encoding="utf-8") as handle:
    json.dump(manifest, handle, sort_keys=True)
    handle.write("\n")
PY
chown root:"$ACCOUNT_NAME" "$CORE_MANIFEST_TEMP"
chmod 0640 "$CORE_MANIFEST_TEMP"
mv -f -- "$CORE_MANIFEST_TEMP" "$CORE_MANIFEST"
mv "$TEMP_CLONE/source" "$SOURCE_DIR"
rm -f -- "$CORE_ARCHIVE" "$CORE_STAGED_BINARY"
rmdir "$TEMP_CLONE" 2>/dev/null || true
TEMP_CLONE=""

log "Installing the restricted WaterWall Core service."
install -d -o "$ACCOUNT_NAME" -g "$ACCOUNT_NAME" -m 0700 "$CORE_RUNTIME_DIR"
install -d -o "$ACCOUNT_NAME" -g "$ACCOUNT_NAME" -m 0700 "$CORE_RUNTIME_DIR/logs" "$CORE_RUNTIME_DIR/libs"

install -d -o root -g root -m 0755 /usr/local/libexec
install -o root -g root -m 0755 "$SOURCE_DIR/scripts/core-control-daemon.py" "$CORE_CONTROL_DAEMON"
INSTALL_CORE_CONTROL_DAEMON_CREATED=1

cat >"$CORE_SERVICE_FILE" <<EOF
[Unit]
Description=WaterWall Core managed by WaterWall Manager 2
Wants=network-online.target
After=network-online.target
StartLimitIntervalSec=60
StartLimitBurst=3

[Service]
Type=simple
User=$ACCOUNT_NAME
Group=$ACCOUNT_NAME
WorkingDirectory=$CORE_RUNTIME_DIR
ExecStart=$CORE_BINARY --config:$CORE_RUNTIME_DIR/core.json
Restart=on-failure
RestartSec=3
SuccessExitStatus=143 SIGTERM
TimeoutStopSec=20
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectSystem=strict
ProtectHome=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=true
LockPersonality=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
ReadOnlyPaths=$CORE_DIR
ReadWritePaths=$CORE_RUNTIME_DIR

[Install]
WantedBy=multi-user.target
EOF
chmod 0644 "$CORE_SERVICE_FILE"
INSTALL_CORE_SERVICE_CREATED=1

cat >"$CORE_CONTROL_SERVICE_FILE" <<EOF
[Unit]
Description=Restricted WaterWall Manager 2 Core control broker
After=local-fs.target
Before=waterwall-manager2.service

[Service]
Type=simple
User=root
Group=$ACCOUNT_NAME
ExecStart=/usr/bin/python3 $CORE_CONTROL_DAEMON
Restart=on-failure
RestartSec=2
SuccessExitStatus=SIGTERM
TimeoutStopSec=10
UMask=0007
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectSystem=strict
ProtectHome=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=true
LockPersonality=true
RestrictAddressFamilies=AF_UNIX
RuntimeDirectory=waterwall-manager2
RuntimeDirectoryMode=0750
RuntimeDirectoryPreserve=no
ReadWritePaths=/run/waterwall-manager2

[Install]
WantedBy=multi-user.target
EOF
chmod 0644 "$CORE_CONTROL_SERVICE_FILE"
INSTALL_CORE_CONTROL_SERVICE_CREATED=1

systemctl daemon-reload
systemctl enable --now "$CORE_CONTROL_SERVICE_NAME" || die "Could not start the restricted Core control service."
log "Creating the isolated Python environment."
python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/python" -m pip install --upgrade pip
"$VENV_DIR/bin/python" -m pip install -r "$SOURCE_DIR/backend/requirements.txt"

log "Building the English panel."
chown -R "$ACCOUNT_NAME:$ACCOUNT_NAME" "$SOURCE_DIR"
runuser -u "$ACCOUNT_NAME" -- bash -c "cd '$SOURCE_DIR/frontend' && npm install --no-audit --no-fund && npm run build"
[[ -f "$SOURCE_DIR/frontend/dist/index.html" ]] || die "Frontend build did not produce frontend/dist/index.html."

# The service account may read and execute the installed application, but it
# cannot modify the application, Python environment, or panel settings.
chown -R root:"$ACCOUNT_NAME" "$INSTALL_ROOT"
chmod -R g+rX,o-rwx "$INSTALL_ROOT"

log "Writing private administrator and panel settings."
INSTALL_ENV_DIR_CREATED=1
wwm2_write_manager_env "$ENV_DIR" "$ENV_FILE" || die "Could not write the private panel environment file."
chown root:"$ACCOUNT_NAME" "$ENV_DIR"
chmod 0750 "$ENV_DIR"

log "Installing the systemd service."
cat >"$SERVICE_FILE" <<EOF
[Unit]
Description=WaterWall Manager 2 HTTP Panel
Wants=network-online.target waterwall-manager2-core-control.service
After=network-online.target waterwall-manager2-core-control.service

[Service]
Type=simple
User=$ACCOUNT_NAME
Group=$ACCOUNT_NAME
WorkingDirectory=$SOURCE_DIR
Environment=PYTHONPATH=$SOURCE_DIR/backend
Environment=PYTHONDONTWRITEBYTECODE=1
EnvironmentFile=$ENV_FILE
ExecStart=$VENV_DIR/bin/python -m waterwall_manager2.server
Restart=on-failure
RestartSec=3
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectSystem=strict
ProtectHome=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=true
LockPersonality=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
ReadOnlyPaths=$INSTALL_ROOT
ReadWritePaths=$STATE_DIR

[Install]
WantedBy=multi-user.target
EOF
chmod 0644 "$SERVICE_FILE"
INSTALL_SERVICE_CREATED=1
systemctl daemon-reload
systemctl enable --now "$SERVICE_NAME"

log "Checking the local HTTP endpoint."
health_url="http://127.0.0.1:$WWM2_PANEL_HTTP_PORT$WWM2_PANEL_BASE_PATH/api/health"
healthy=0
for _ in $(seq 1 20); do
  if curl --fail --silent --show-error --max-time 2 "$health_url" >/dev/null 2>&1; then
    healthy=1
    break
  fi
  sleep 0.5
done
(( healthy == 1 )) || die "The Manager 2 service did not pass its local health check. Inspect: journalctl -u $SERVICE_NAME -n 100 --no-pager"

INSTALL_COMMITTED=1
log "Official WaterWall Core $WWM2_CORE_RELEASE installed and checksum-verified."
log "Installation completed."
wwm2_print_panel_access
printf 'Service status: systemctl status %s\n' "$SERVICE_NAME"
printf 'Service logs:   journalctl -u %s -n 100 --no-pager\n' "$SERVICE_NAME"
printf 'No firewall rules were changed. Restrict TCP %s to trusted source IPs before remote use.\n' "$WWM2_PANEL_HTTP_PORT"
printf '\n'
printf 'IMPORTANT: HTTP does not encrypt passwords or session cookies in transit. Use a trusted VPN or isolated management network.\n'
