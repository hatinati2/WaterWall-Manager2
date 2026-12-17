#!/usr/bin/env bash
# Sourced by the WaterWall Manager 2 installer. Does not modify host state.

wwm2_valid_panel_http_port() {
  local value="$1"
  [[ "$value" =~ ^[0-9]{1,5}$ ]] || return 1
  local number=$((10#$value))
  (( number >= 1024 && number <= 65535 ))
}

wwm2_panel_http_port_available() {
  local value="$1"
  wwm2_valid_panel_http_port "$value" || return 1
  command -v python3 >/dev/null 2>&1 || return 1

  python3 - "$((10#$value))" <<'PY'
import errno
import socket
import sys

port = int(sys.argv[1])
families = (
    (socket.AF_INET, ("0.0.0.0", port)),
    (socket.AF_INET6, ("::", port, 0, 0)),
)

for family, address in families:
    sock = None
    try:
        sock = socket.socket(family, socket.SOCK_STREAM)
        if family == socket.AF_INET6:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        sock.bind(address)
    except OSError as exc:
        if family == socket.AF_INET6 and exc.errno in {
            errno.EAFNOSUPPORT,
            errno.EPROTONOSUPPORT,
            errno.EADDRNOTAVAIL,
        }:
            continue
        raise SystemExit(1)
    finally:
        if sock is not None:
            sock.close()
PY
}

wwm2_prompt_panel_http_port() {
  local value
  local tty_fd

  if ! exec {tty_fd}<>/dev/tty 2>/dev/null; then
    printf '%s\n' \
      "Cannot ask for the HTTP panel port: no controlling terminal is available." \
      "Run the installer from an interactive terminal; do not pipe answers through stdin." >&2
    return 2
  fi

  while true; do
    printf '%s' "Choose HTTP panel TCP port (1024-65535): " >&"$tty_fd"
    if ! IFS= read -r value <&"$tty_fd"; then
      printf '%s\n' "Could not read the panel port from the terminal." >&2
      exec {tty_fd}>&-
      return 2
    fi

    if [[ -z "$value" ]]; then
      printf '%s\n' "A panel port is required. Enter a TCP port between 1024 and 65535." >&"$tty_fd"
      continue
    fi

    if ! wwm2_valid_panel_http_port "$value"; then
      printf '%s\n' "Enter a whole TCP port between 1024 and 65535." >&"$tty_fd"
      continue
    fi

    if ! wwm2_panel_http_port_available "$value"; then
      printf '%s\n' "Port $value is already in use or unavailable. Choose another port." >&"$tty_fd"
      continue
    fi

    WWM2_PANEL_HTTP_PORT="$((10#$value))"
    exec {tty_fd}>&-
    return 0
  done
}
