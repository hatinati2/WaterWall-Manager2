"""Safe local WaterWall Core configuration and lifecycle management.

Only approved Manager 2 Recipe packages are accepted. The API never accepts
arbitrary Core JSON, file paths, executable paths, or shell commands.
"""
from __future__ import annotations

import json
import os
import socket
import tempfile
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from waterwall_manager2.recipes.tcp_encrypted_forward import (
    RECIPE_ID,
    RECIPE_VERSION,
    build_tcp_encrypted_forward,
)

CORE_SERVICE_NAME = "waterwall-manager2-core.service"
CORE_CONTROL_SOCKET = "/run/waterwall-manager2/core-control.sock"
CORE_RUNTIME_DEFAULT = Path("/var/lib/waterwall-manager2/core-runtime")
_ALLOWED_ROLES = frozenset({"client", "server"})
_ALLOWED_PACKAGE_KEYS = frozenset({"schema_version", "recipe", "target_role", "configs"})


class CoreRuntimeError(RuntimeError):
    """A safe, user-facing Core operation failure with a registered code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def make_peer_package(configs: Mapping[str, Any], *, target_role: str) -> dict[str, Any]:
    """Build the allowlisted package to be imported on the other endpoint."""
    if not isinstance(target_role, str) or target_role not in _ALLOWED_ROLES:
        raise CoreRuntimeError("invalid_core_package")
    return {
        "schema_version": 1,
        "recipe": {"id": RECIPE_ID, "version": RECIPE_VERSION},
        "target_role": target_role,
        "configs": {
            "client": configs["client"],
            "server": configs["server"],
        },
    }


def validate_peer_package(package: Any) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Validate a package by regenerating its exact pair through the audited Recipe."""
    if not isinstance(package, dict) or set(package) != _ALLOWED_PACKAGE_KEYS:
        raise CoreRuntimeError("invalid_core_package")
    if type(package.get("schema_version")) is not int or package.get("schema_version") != 1:
        raise CoreRuntimeError("invalid_core_package")
    if package.get("recipe") != {"id": RECIPE_ID, "version": RECIPE_VERSION}:
        raise CoreRuntimeError("invalid_core_package")

    target_role = package.get("target_role")
    if not isinstance(target_role, str) or target_role not in _ALLOWED_ROLES:
        raise CoreRuntimeError("invalid_core_package")

    configs = package.get("configs")
    if not isinstance(configs, dict) or set(configs) != {"client", "server"}:
        raise CoreRuntimeError("invalid_core_package")
    client = configs.get("client")
    server = configs.get("server")
    if not isinstance(client, dict) or not isinstance(server, dict):
        raise CoreRuntimeError("invalid_core_package")

    try:
        client_nodes = client["nodes"]
        server_nodes = server["nodes"]
        if not isinstance(client_nodes, list) or not isinstance(server_nodes, list):
            raise ValueError
        client_settings = client_nodes[1]["settings"]
        server_settings = server_nodes[1]["settings"]
        local_listener = client_nodes[0]["settings"]
        server_listener = server_nodes[0]["settings"]
        remote_connector = client_nodes[2]["settings"]
        destination_connector = server_nodes[2]["settings"]
        password = client_settings["password"]
        salt = client_settings["salt"]
        request = {
            "local_port": local_listener["port"],
            "client_listen_address": local_listener["address"],
            "server_listen_address": server_listener["address"],
            "server_address": remote_connector["address"],
            "server_port": remote_connector["port"],
            "destination_address": destination_connector["address"],
            "destination_port": destination_connector["port"],
        }
    except (KeyError, IndexError, TypeError):
        raise CoreRuntimeError("invalid_core_package") from None

    generated = build_tcp_encrypted_forward(
        request,
        password_factory=lambda _size: password,
        salt_factory=lambda _size: salt,
    )
    if not generated.get("ok"):
        raise CoreRuntimeError("invalid_core_package")

    canonical = {
        side: generated["configs"][side]["config"]
        for side in ("client", "server")
    }
    if canonical["client"] != client or canonical["server"] != server:
        raise CoreRuntimeError("invalid_core_package")

    return target_role, canonical, canonical["server" if target_role == "client" else "client"]


def _core_settings(role: str) -> dict[str, Any]:
    return {
        "log": {
            "path": "logs/",
            "core": {"loglevel": "INFO", "file": "core.log", "console": True},
            "network": {"loglevel": "INFO", "file": "network.log", "console": True},
            "dns": {"loglevel": "INFO", "file": "dns.log", "console": True},
            "internal": {"loglevel": "INFO", "file": "internal.log", "console": True},
        },
        "misc": {
            "ram-profile": "server" if role == "server" else "client",
            "splice": False,
            "tcp-tune": False,
            "try-enabling-bbr": False,
            "libs-path": "libs/",
        },
        "dns": {"domain-strategy": "prefer-ipv4"},
        "configs": ["tunnel.json"],
    }


class CoreRuntime:
    """Atomic configuration store and fixed-scope service lifecycle client."""

    def __init__(
        self,
        *,
        runtime_dir: str | Path | None = None,
        control_runner: Callable[[str], Any] | None = None,
        wait_timeout: float = 4.0,
        poll_interval: float = 0.1,
    ) -> None:
        configured_dir = runtime_dir or os.environ.get(
            "WATERWALL_MANAGER2_CORE_RUNTIME_DIR",
            str(CORE_RUNTIME_DEFAULT),
        )
        self.runtime_dir = Path(configured_dir)
        self._control_runner = control_runner or self._run_control
        self.wait_timeout = max(0.0, wait_timeout)
        self.poll_interval = max(0.01, poll_interval)

    @staticmethod
    def _run_control(action: str) -> dict[str, str] | None:
        if not isinstance(action, str) or action not in {"status", "start", "stop", "restart"}:
            raise CoreRuntimeError("core_control_unavailable")
        socket_path = os.environ.get(
            "WATERWALL_MANAGER2_CORE_CONTROL_SOCKET",
            CORE_CONTROL_SOCKET,
        )
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(45)
                connection.connect(socket_path)
                connection.sendall(json.dumps({"action": action}).encode("ascii") + b"\n")
                response = bytearray()
                while len(response) <= 4096 and b"\n" not in response:
                    chunk = connection.recv(512)
                    if not chunk:
                        break
                    response.extend(chunk)
        except (OSError, TimeoutError):
            raise CoreRuntimeError("core_control_unavailable") from None

        if len(response) > 4096 or b"\n" not in response:
            raise CoreRuntimeError("core_control_unavailable")
        try:
            payload = json.loads(bytes(response).split(b"\n", 1)[0])
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise CoreRuntimeError("core_control_unavailable") from None
        if not isinstance(payload, dict) or type(payload.get("ok")) is not bool:
            raise CoreRuntimeError("core_control_unavailable")

        if action == "status":
            if payload["ok"] is not True:
                return {"active_state": "unavailable", "unit_state": "unknown"}
            active = payload.get("active_state")
            enabled = payload.get("unit_state")
            if not isinstance(active, str) or not isinstance(enabled, str):
                raise CoreRuntimeError("core_control_unavailable")
            return {"active_state": active, "unit_state": enabled}

        if payload["ok"] is not True:
            codes = {
                "start": "core_start_failed",
                "stop": "core_stop_failed",
                "restart": "core_restart_failed",
            }
            raise CoreRuntimeError(codes[action])
        return None

    def _control(self, action: str) -> dict[str, str] | None:
        try:
            return self._control_runner(action)
        except CoreRuntimeError:
            raise
        except Exception:
            raise CoreRuntimeError("core_control_unavailable") from None

    def _read_json(self, filename: str) -> dict[str, Any] | None:
        path = self.runtime_dir / filename
        if path.is_symlink() or not path.is_file():
            return None
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return value if isinstance(value, dict) else None

    def status(self) -> dict[str, Any]:
        state = self._read_json("runtime-state.json")
        try:
            control = self._control("status") or {}
        except CoreRuntimeError:
            control = {"active_state": "unavailable", "unit_state": "unknown"}

        configured = (
            isinstance(state, dict)
            and state.get("schema_version") == 1
            and state.get("recipe_id") == RECIPE_ID
            and state.get("local_role") in _ALLOWED_ROLES
        )
        active_state = control.get("active_state", "unavailable")
        runtime_state = active_state if configured else "not_configured"
        if configured and active_state == "inactive":
            runtime_state = "stopped"
        return {
            "configured": bool(configured),
            "runtime_state": runtime_state,
            "service_enabled": control.get("unit_state") == "enabled",
            "service_state": active_state,
            "role": state.get("local_role") if configured else None,
            "recipe_id": state.get("recipe_id") if configured else None,
            "recipe_version": state.get("recipe_version") if configured else None,
            "applied_at": state.get("applied_at") if configured else None,
            "peer_config_available": (self.runtime_dir / "peer.json").is_file()
            and not (self.runtime_dir / "peer.json").is_symlink(),
        }

    def read_peer_package(self) -> dict[str, Any] | None:
        package = self._read_json("peer.json")
        if package is None:
            return None
        try:
            validate_peer_package(package)
        except CoreRuntimeError:
            return None
        return package

    def _atomic_write(self, filename: str, content: bytes) -> None:
        if self.runtime_dir.is_symlink():
            raise CoreRuntimeError("core_apply_failed")
        try:
            self.runtime_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
        except OSError:
            raise CoreRuntimeError("core_apply_failed") from None
        if not self.runtime_dir.is_dir():
            raise CoreRuntimeError("core_apply_failed")
        os.chmod(self.runtime_dir, 0o700)

        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{filename}.",
            suffix=".tmp",
            dir=self.runtime_dir,
        )
        try:
            with os.fdopen(fd, "wb") as target:
                target.write(content)
                target.flush()
                os.fsync(target.fileno())
            os.chmod(temporary_name, 0o600)
            os.replace(temporary_name, self.runtime_dir / filename)
        except OSError:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
            raise CoreRuntimeError("core_apply_failed") from None

    def _snapshot(self, filenames: tuple[str, ...]) -> dict[str, bytes | None]:
        snapshot: dict[str, bytes | None] = {}
        for filename in filenames:
            path = self.runtime_dir / filename
            if path.is_symlink():
                raise CoreRuntimeError("core_apply_failed")
            try:
                snapshot[filename] = path.read_bytes() if path.is_file() else None
            except OSError:
                raise CoreRuntimeError("core_apply_failed") from None
        return snapshot

    def _restore(self, snapshot: Mapping[str, bytes | None]) -> None:
        for filename, content in snapshot.items():
            path = self.runtime_dir / filename
            if content is None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            else:
                try:
                    self._atomic_write(filename, content)
                except CoreRuntimeError:
                    pass

    def _wait_until_active(self) -> None:
        deadline = time.monotonic() + self.wait_timeout
        while True:
            status = self._control("status") or {}
            active_state = status.get("active_state")
            if active_state == "active":
                return
            if active_state in {"failed", "not-found", "unavailable"}:
                raise CoreRuntimeError("core_start_failed")
            if time.monotonic() >= deadline:
                raise CoreRuntimeError("core_start_failed")
            time.sleep(self.poll_interval)

    def apply_pair(self, configs: Mapping[str, Any], *, local_role: str) -> dict[str, Any]:
        if not isinstance(local_role, str) or local_role not in _ALLOWED_ROLES or not isinstance(configs, Mapping):
            raise CoreRuntimeError("invalid_core_package")
        normalized_configs = {
            side: configs.get(side)
            for side in ("client", "server")
        }
        peer_role = "server" if local_role == "client" else "client"
        package = make_peer_package(normalized_configs, target_role=peer_role)
        validated_role, pair, _peer = validate_peer_package(package)
        if validated_role != peer_role:
            raise CoreRuntimeError("invalid_core_package")
        return self._apply(pair, local_role=local_role)

    def import_package(self, package: Any) -> dict[str, Any]:
        local_role, configs, _peer = validate_peer_package(package)
        return self._apply(configs, local_role=local_role)

    def _apply(self, configs: Mapping[str, Any], *, local_role: str) -> dict[str, Any]:
        peer_role = "server" if local_role == "client" else "client"
        peer_package = make_peer_package(configs, target_role=peer_role)
        metadata = {
            "schema_version": 1,
            "recipe_id": RECIPE_ID,
            "recipe_version": RECIPE_VERSION,
            "local_role": local_role,
            "peer_role": peer_role,
            "applied_at": datetime.now(timezone.utc).isoformat(),
        }
        files = {
            "tunnel.json": json.dumps(configs[local_role], ensure_ascii=True, indent=2).encode("utf-8") + b"\n",
            "core.json": json.dumps(_core_settings(local_role), ensure_ascii=True, indent=2).encode("utf-8") + b"\n",
            "peer.json": json.dumps(peer_package, ensure_ascii=True, indent=2).encode("utf-8") + b"\n",
            "runtime-state.json": json.dumps(metadata, ensure_ascii=True, indent=2).encode("utf-8") + b"\n",
        }
        filenames = tuple(files)
        snapshot = self._snapshot(filenames)
        previous_status = self.status()
        previous_active = previous_status.get("service_state") == "active"
        previous_enabled = previous_status.get("service_enabled") is True
        try:
            for filename, content in files.items():
                self._atomic_write(filename, content)
            self._control("restart" if previous_active else "start")
            self._wait_until_active()
        except CoreRuntimeError:
            self._restore(snapshot)
            try:
                if previous_active:
                    self._control("restart")
                    self._wait_until_active()
                elif previous_enabled:
                    self._control("start")
                    self._wait_until_active()
                else:
                    self._control("stop")
            except CoreRuntimeError:
                pass
            raise

        return {
            "local_role": local_role,
            "peer_package": peer_package,
            "status": self.status(),
        }

    def perform_action(self, action: str) -> dict[str, Any]:
        if not isinstance(action, str) or action not in {"start", "stop", "restart"}:
            raise CoreRuntimeError("core_control_unavailable")
        state = self.status()
        if action in {"start", "restart"} and not state["configured"]:
            raise CoreRuntimeError("core_not_configured")
        self._control(action)
        if action in {"start", "restart"}:
            self._wait_until_active()
        return self.status()
