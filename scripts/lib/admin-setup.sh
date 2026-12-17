#!/usr/bin/env bash
# Sourced by the WaterWall Manager 2 installer.
# Creates one administrator and a random, path-mounted HTTP panel URL.

wwm2_prompt_admin_settings() {
  local tty_fd username password confirmation acknowledgement
  set +x

  if ! exec {tty_fd}<>/dev/tty 2>/dev/null; then
    printf '%s\n' "Cannot ask for administrator credentials: no controlling terminal is available." >&2
    return 2
  fi

  printf '\n'
  printf '%s\n' \
    "HTTP security notice:" \
    "The panel URL and login will use plain HTTP as configured for this installation." \
    "Passwords and session cookies are not encrypted in transit." \
    "Restrict the selected TCP port to trusted source IPs with your provider and host firewalls." \
    "A random URL path is defense-in-depth; it is not encryption or a replacement for login."
  printf '%s' "Type YES to acknowledge and continue: " >&"$tty_fd"
  IFS= read -r acknowledgement <&"$tty_fd" || {
    exec {tty_fd}>&-
    return 2
  }
  if [[ "$acknowledgement" != "YES" ]]; then
    exec {tty_fd}>&-
    printf '%s\n' "Installation cancelled. No Manager 2 service was installed." >&2
    return 2
  fi

  while true; do
    printf '%s' "Panel administrator username [admin]: " >&"$tty_fd"
    IFS= read -r username <&"$tty_fd" || {
      exec {tty_fd}>&-
      return 2
    }
    username="${username:-admin}"
    if [[ "$username" =~ ^[A-Za-z0-9_.-]{3,32}$ ]]; then
      break
    fi
    printf '%s\n' "Use 3-32 letters, digits, dots, underscores or hyphens." >&"$tty_fd"
  done

  while true; do
    printf '%s' "Panel administrator password (at least 12 characters): " >&"$tty_fd"
    IFS= read -r -s password <&"$tty_fd" || {
      exec {tty_fd}>&-
      return 2
    }
    printf '\n' >&"$tty_fd"
    if (( ${#password} < 12 )); then
      printf '%s\n' "Password must contain at least 12 characters." >&"$tty_fd"
      unset password
      continue
    fi
    printf '%s' "Repeat panel administrator password: " >&"$tty_fd"
    IFS= read -r -s confirmation <&"$tty_fd" || {
      unset password
      exec {tty_fd}>&-
      return 2
    }
    printf '\n' >&"$tty_fd"
    if [[ "$password" == "$confirmation" ]]; then
      break
    fi
    printf '%s\n' "Passwords do not match. Try again." >&"$tty_fd"
    unset password confirmation
  done

  WWM2_ADMIN_USERNAME="$username"
  WWM2_ADMIN_PASSWORD_HASH="$(
    printf '%s' "$password" | python3 -c '
import base64, hashlib, secrets, sys
password = sys.stdin.buffer.read()
if len(password) < 12 or len(password) > 1024:
    raise SystemExit(2)
salt = secrets.token_bytes(16)
digest = hashlib.scrypt(password, salt=salt, n=2**14, r=8, p=1, dklen=32)
enc = lambda value: base64.urlsafe_b64encode(value).decode("ascii")
print("scrypt$16384$8$1$" + enc(salt) + "$" + enc(digest))
'
  )" || {
    unset password confirmation
    exec {tty_fd}>&-
    printf '%s\n' "Could not hash the administrator password." >&2
    return 2
  }"
  unset password confirmation

  WWM2_PANEL_BASE_PATH="/$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  WWM2_PANEL_SESSION_SECRET="$(python3 -c 'import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(48)).decode("ascii"))')"
  if [[ ! "$WWM2_PANEL_BASE_PATH" =~ ^/[A-Za-z0-9_-]{32,100}$ || -z "$WWM2_PANEL_SESSION_SECRET" ]]; then
    exec {tty_fd}>&-
    printf '%s\n' "Could not generate panel authentication secrets." >&2
    return 2
  fi

  exec {tty_fd}>&-
  export WWM2_ADMIN_USERNAME WWM2_ADMIN_PASSWORD_HASH
  export WWM2_PANEL_BASE_PATH WWM2_PANEL_SESSION_SECRET
}

wwm2_write_manager_env() {
  local env_dir="$1"
  local env_file="$2"
  local temporary

  install -d -o root -g waterwall-manager2 -m 0750 "$env_dir" || return 1
  temporary="$(mktemp "${env_dir}/.manager.env.XXXXXX")" || return 1
  chmod 0600 "$temporary"

  {
    printf 'WATERWALL_MANAGER2_PORT=%s\n' "$WWM2_PANEL_HTTP_PORT"
    printf 'WATERWALL_MANAGER2_ADMIN_USERNAME=%s\n' "$WWM2_ADMIN_USERNAME"
    printf 'WATERWALL_MANAGER2_ADMIN_PASSWORD_HASH=%s\n' "$WWM2_ADMIN_PASSWORD_HASH"
    printf 'WATERWALL_MANAGER2_BASE_PATH=%s\n' "$WWM2_PANEL_BASE_PATH"
    printf 'WATERWALL_MANAGER2_SESSION_SECRET=%s\n' "$WWM2_PANEL_SESSION_SECRET"
    printf 'WATERWALL_MANAGER2_ALLOWED_HOSTS=\n'
  } >"$temporary" || {
    rm -f -- "$temporary"
    return 1
  }

  chown root:waterwall-manager2 "$temporary" || {
    rm -f -- "$temporary"
    return 1
  }
  chmod 0640 "$temporary" || {
    rm -f -- "$temporary"
    return 1
  }
  mv -f -- "$temporary" "$env_file" || {
    rm -f -- "$temporary"
    return 1
  }
}

wwm2_prompt_panel_install_settings() {
  if ! declare -F wwm2_prompt_panel_http_port >/dev/null 2>&1; then
    printf '%s\n' "Source scripts/lib/panel-port.sh before requesting panel settings." >&2
    return 2
  fi

  wwm2_prompt_panel_http_port || return $?
  if [[ -z "${WWM2_PANEL_HTTP_PORT:-}" ]]; then
    printf '%s\n' "The panel port prompt did not set a port." >&2
    return 2
  fi

  wwm2_prompt_admin_settings || return $?
  export WWM2_PANEL_HTTP_PORT
}

wwm2_print_panel_access() {
  printf '\n'
  printf 'Panel URL: http://SERVER_IP:%s%s/\n' "$WWM2_PANEL_HTTP_PORT" "$WWM2_PANEL_BASE_PATH"
  printf 'Replace SERVER_IP with this server public IP or trusted VPN address.\n'
  printf 'Administrator username: %s\n' "$WWM2_ADMIN_USERNAME"
  printf 'Use the password entered during installation.\n'
  printf '\n'
  printf 'HTTP only: the panel does not use HTTPS.\n'
  printf 'The random path is private. Do not share it publicly or include it in support logs.\n'
  printf 'The firewall must restrict this TCP port to trusted source IPs.\n'
}
