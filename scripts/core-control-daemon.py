#!/usr/bin/env python3
"""Narrow Unix-socket broker for four fixed WaterWall Core systemd actions."""
from __future__ import annotations

import grp
import json
import os
import pwd
import socket
import stat
import struct
import subprocess
from pathlib import Path
from typing import Any

SOCKET_PATH = Path("/run/waterwall-manager2/core-control.sock")
UNIT = "waterwall-manager2-core.service"
SYSTEMCTL = "/usr/bin/systemctl"
SERVICE_USER = "waterwall-manager2"
MAX_REQUEST_BYTES = 1024
ALLOWED_ACTIONS = frozenset({"status", "start", "stop", "restart"})


def _run_systemctl(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [SYSTEMCTL, *arguments],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _execute(action: str) -> dict[str, Any]:
    if action not in ALLOWED_ACTIONS:
        return {"ok": False, "error_code": "invalid_action"}

    try:
        if action == "status":
            active = _run_systemctl(["show", "--property=ActiveState", "--value", UNIT])
            enabled = _run_systemctl(["is-enabled", UNIT])
            return {
                "ok": True,
                "active_state": active.stdout.strip() if active.returncode == 0 else "not-found",
                "unit_state": enabled.stdout.strip() if enabled.returncode == 0 else "disabled",
            }

        if action == "start":
            command = _run_systemctl(["enable", "--now", UNIT])
            error_code = "core_start_failed"
        elif action == "stop":
            command = _run_systemctl(["disable", "--now", UNIT])
            error_code = "core_stop_failed"
        else:
            enable = _run_systemctl(["enable", UNIT])
            if enable.returncode != 0:
                return {"ok": False, "error_code": "core_restart_failed"}
            command = _run_systemctl(["restart", UNIT])
            error_code = "core_restart_failed"

        if command.returncode != 0:
            return {"ok": False, "error_code": error_code}
        return {"ok": True}
    except (OSError, subprocess.TimeoutExpired):
        return {
            "ok": False,
            "error_code": {
                "start": "core_start_failed",
                "stop": "core_stop_failed",
                "restart": "core_restart_failed",
                "status": "core_control_unavailable",
            }[action],
        }


def _send(connection: socket.socket, payload: dict[str, Any]) -> None:
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n"
    connection.sendall(encoded)


def _handle(connection: socket.socket, expected_uid: int) -> None:
    connection.settimeout(5)
    try:
        credentials = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        _pid, peer_uid, _peer_gid = struct.unpack("3i", credentials)
        if peer_uid != expected_uid:
            _send(connection, {"ok": False, "error_code": "access_denied"})
            return

        data = bytearray()
        while len(data) <= MAX_REQUEST_BYTES and b"\\n" not in data:
            chunk = connection.recv(min(256, MAX_REQUEST_BYTES + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
        if len(data) > MAX_REQUEST_BYTES or b"\\n" not in data:
            _send(connection, {"ok": False, "error_code": "invalid_request"})
            return

        try:
            request = json.loads(bytes(data).split(b"\\n", 1)[0])
        except (json.JSONDecodeError, UnicodeDecodeError):
            _send(connection, {"ok": False, "error_code": "invalid_request"})
            return
        if not isinstance(request, dict) or set(request) != {"action"} or not isinstance(request["action"], str):
            _send(connection, {"ok": False, "error_code": "invalid_request"})
            return
        _send(connection, _execute(request["action"]))
    except (OSError, TimeoutError):
        # A local client that opens the socket but never completes a request
        # must not stall the single fixed-scope controller indefinitely.
        return

def main() -> None:
    if os.geteuid() != 0:
        raise SystemExit("The Core controller must run as root.")
    if not Path(SYSTEMCTL).is_file():
        raise SystemExit("systemctl is unavailable.")

    expected_uid = pwd.getpwnam(SERVICE_USER).pw_uid
    expected_gid = grp.getgrnam(SERVICE_USER).gr_gid
    parent = SOCKET_PATH.parent
    parent_info = parent.stat()
    if not stat.S_ISDIR(parent_info.st_mode) or parent_info.st_uid != 0 or parent_info.st_gid != expected_gid:
        raise SystemExit("The Core control runtime directory has unsafe ownership.")

    try:
        existing = SOCKET_PATH.lstat()
    except FileNotFoundError:
        existing = None
    if existing is not None:
        if not stat.S_ISSOCK(existing.st_mode) or existing.st_uid != 0:
            raise SystemExit("Refusing to replace an unexpected Core control socket path.")
        SOCKET_PATH.unlink()

    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(SOCKET_PATH))
    os.chown(SOCKET_PATH, 0, expected_gid)
    os.chmod(SOCKET_PATH, 0o660)
    server.listen(8)
    try:
        while True:
            connection, _ = server.accept()
            with connection:
                _handle(connection, expected_uid)
    finally:
        server.close()
        try:
            current = SOCKET_PATH.lstat()
            if stat.S_ISSOCK(current.st_mode) and current.st_uid == 0:
                SOCKET_PATH.unlink()
        except FileNotFoundError:
            pass


if __name__ == "__main__":
    main()
