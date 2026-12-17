#!/usr/bin/env bash
# Root-owned, fixed-scope control broker for the Manager 2 Core systemd unit.
set -Eeuo pipefail
set +x

readonly UNIT="waterwall-manager2-core.service"
readonly SYSTEMCTL="/usr/bin/systemctl"

[[ "$(id -u)" -eq 0 ]] || {
  printf '%s\n' "The Core control helper must be run through its restricted sudo rule." >&2
  exit 77
}
[[ -x "$SYSTEMCTL" ]] || exit 69

case "${1:-}" in
  status)
    active="$("$SYSTEMCTL" show --property=ActiveState --value "$UNIT" 2>/dev/null || true)"
    enabled="$("$SYSTEMCTL" is-enabled "$UNIT" 2>/dev/null || true)"
    [[ -n "$active" ]] || active="not-found"
    [[ -n "$enabled" ]] || enabled="unknown"
    printf '%s|%s\n' "$active" "$enabled"
    ;;
  start)
    exec "$SYSTEMCTL" enable --now "$UNIT"
    ;;
  stop)
    exec "$SYSTEMCTL" disable --now "$UNIT"
    ;;
  restart)
    "$SYSTEMCTL" enable "$UNIT" >/dev/null
    exec "$SYSTEMCTL" restart "$UNIT"
    ;;
  *)
    printf '%s\n' "Unsupported Core service action." >&2
    exit 64
    ;;
esac
