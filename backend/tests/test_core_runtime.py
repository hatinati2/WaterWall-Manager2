from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path

from waterwall_manager2.core_runtime import (
    CoreRuntime,
    CoreRuntimeError,
    make_peer_package,
    validate_peer_package,
)
from waterwall_manager2.recipes.tcp_encrypted_forward import build_tcp_encrypted_forward


class FakeControl:
    def __init__(self) -> None:
        self.active_state = "inactive"
        self.unit_state = "disabled"
        self.actions: list[str] = []
        self.fail_next: str | None = None

    def __call__(self, action: str):
        self.actions.append(action)
        if action == "status":
            return {
                "active_state": self.active_state,
                "unit_state": self.unit_state,
            }
        if action == self.fail_next:
            self.fail_next = None
            raise CoreRuntimeError(
                {
                    "start": "core_start_failed",
                    "stop": "core_stop_failed",
                    "restart": "core_restart_failed",
                }[action]
            )
        if action == "start":
            self.active_state = "active"
            self.unit_state = "enabled"
        elif action == "stop":
            self.active_state = "inactive"
            self.unit_state = "disabled"
        elif action == "restart":
            self.active_state = "active"
            self.unit_state = "enabled"
        else:
            raise AssertionError(f"Unexpected control action: {action}")
        return None


def build_pair():
    result = build_tcp_encrypted_forward(
        {
            "local_port": 25001,
            "client_listen_address": "0.0.0.0",
            "server_listen_address": "0.0.0.0",
            "server_address": "203.0.113.44",
            "server_port": 25002,
            "destination_address": "127.0.0.1",
            "destination_port": 22,
        },
        password_factory=lambda _size: "A" * 32,
        salt_factory=lambda _size: "b" * 32,
    )
    assert result["ok"] is True
    return {
        side: result["configs"][side]["config"]
        for side in ("client", "server")
    }


class CoreRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.control = FakeControl()
        self.runtime = CoreRuntime(
            runtime_dir=Path(self.temporary.name) / "core-runtime",
            control_runner=self.control,
            wait_timeout=0.1,
            poll_interval=0.001,
        )
        self.pair = build_pair()

    def test_control_socket_uses_real_newline_delimited_json(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            socket_path = str(Path(directory) / "control.sock")
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(socket_path)
            server.listen(1)
            received: list[bytes] = []
            server_errors: list[BaseException] = []

            def serve_once() -> None:
                try:
                    connection, _ = server.accept()
                    with connection:
                        data = connection.recv(1024)
                        received.append(data)
                        request = json.loads(data.split(b"\n", 1)[0])
                        assert request == {"action": "status"}
                        connection.sendall(
                            b'{"ok":true,"active_state":"active","unit_state":"enabled"}\n'
                        )
                except BaseException as exc:
                    server_errors.append(exc)
                finally:
                    server.close()

            worker = threading.Thread(target=serve_once, daemon=True)
            worker.start()
            with patch.dict(os.environ, {"WATERWALL_MANAGER2_CORE_CONTROL_SOCKET": socket_path}):
                result = CoreRuntime._run_control("status")
            worker.join(timeout=3)
            self.assertFalse(worker.is_alive())
            self.assertEqual(server_errors, [])
            self.assertEqual(result, {"active_state": "active", "unit_state": "enabled"})
            self.assertEqual(received, [b'{"action": "status"}\n'])

    def test_apply_persists_only_the_selected_side_and_starts_core(self) -> None:
        result = self.runtime.apply_pair(self.pair, local_role="client")
        runtime_dir = self.runtime.runtime_dir
        local = json.loads((runtime_dir / "tunnel.json").read_text(encoding="utf-8"))
        core = json.loads((runtime_dir / "core.json").read_text(encoding="utf-8"))
        peer = json.loads((runtime_dir / "peer.json").read_text(encoding="utf-8"))
        state = json.loads((runtime_dir / "runtime-state.json").read_text(encoding="utf-8"))

        self.assertEqual(local, self.pair["client"])
        self.assertEqual(peer["target_role"], "server")
        self.assertEqual(peer["configs"]["server"], self.pair["server"])
        self.assertEqual(state["local_role"], "client")
        self.assertEqual(core["configs"], ["tunnel.json"])
        self.assertEqual(core["misc"]["ram-profile"], "client")
        self.assertFalse(core["misc"]["splice"])
        self.assertFalse(core["misc"]["tcp-tune"])
        self.assertFalse(core["misc"]["try-enabling-bbr"])
        self.assertEqual(result["status"]["runtime_state"], "active")
        self.assertEqual(result["status"]["role"], "client")
        self.assertEqual(self.control.actions, ["status", "start", "status", "status"])
        for filename in ("tunnel.json", "core.json", "peer.json", "runtime-state.json"):
            self.assertEqual((runtime_dir / filename).stat().st_mode & 0o777, 0o600)

    def test_server_role_uses_server_profile_and_exports_client_package(self) -> None:
        result = self.runtime.apply_pair(self.pair, local_role="server")
        core = json.loads((self.runtime.runtime_dir / "core.json").read_text(encoding="utf-8"))
        peer = json.loads((self.runtime.runtime_dir / "peer.json").read_text(encoding="utf-8"))
        self.assertEqual(core["misc"]["ram-profile"], "server")
        self.assertEqual(peer["target_role"], "client")
        self.assertEqual(result["peer_package"]["target_role"], "client")
        self.assertEqual(result["status"]["role"], "server")

    def test_peer_package_regenerates_to_the_exact_allowlisted_pair(self) -> None:
        package = make_peer_package(self.pair, target_role="server")
        role, configs, peer = validate_peer_package(package)
        self.assertEqual(role, "server")
        self.assertEqual(configs, self.pair)
        self.assertEqual(peer, self.pair["client"])

    def test_peer_package_rejects_topology_changes_and_unknown_fields(self) -> None:
        package = make_peer_package(self.pair, target_role="server")
        tampered = json.loads(json.dumps(package))
        tampered["configs"]["server"]["nodes"][0]["settings"]["port"] += 1
        with self.assertRaises(CoreRuntimeError):
            validate_peer_package(tampered)
        extra = dict(package, shell_command="id")
        with self.assertRaises(CoreRuntimeError):
            validate_peer_package(extra)

    def test_unhashable_role_or_action_is_rejected_without_control(self) -> None:
        with self.assertRaises(CoreRuntimeError):
            self.runtime.apply_pair(self.pair, local_role=[])
        with self.assertRaises(CoreRuntimeError):
            validate_peer_package({
                "schema_version": 1,
                "recipe": {"id": "tcp.encrypted-forward", "version": "1.1.0"},
                "target_role": [],
                "configs": self.pair,
            })
        with self.assertRaises(CoreRuntimeError):
            self.runtime.perform_action([])
        self.assertEqual(self.control.actions, [])

    def test_import_package_applies_target_role_and_creates_reverse_package(self) -> None:
        package = make_peer_package(self.pair, target_role="server")
        result = self.runtime.import_package(package)
        self.assertEqual(result["local_role"], "server")
        self.assertEqual(result["peer_package"]["target_role"], "client")
        saved = json.loads((self.runtime.runtime_dir / "tunnel.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, self.pair["server"])

    def test_managed_tunnel_returns_editable_fields_without_secrets_or_raw_config(self) -> None:
        self.runtime.apply_pair(self.pair, local_role="client")
        managed = self.runtime.read_managed_tunnel()
        self.assertIsNotNone(managed)
        assert managed is not None
        self.assertEqual(managed["recipe_id"], "tcp.encrypted-forward")
        self.assertEqual(managed["local_role"], "client")
        self.assertEqual(managed["client_listen_address"], "0.0.0.0")
        self.assertEqual(managed["local_port"], 25001)
        self.assertEqual(managed["server_listen_address"], "0.0.0.0")
        self.assertEqual(managed["server_address"], "203.0.113.44")
        self.assertEqual(managed["server_port"], 25002)
        self.assertEqual(managed["destination_address"], "127.0.0.1")
        self.assertEqual(managed["destination_port"], 22)
        serialized = json.dumps(managed)
        self.assertNotIn("password", serialized)
        self.assertNotIn("salt", serialized)
        self.assertNotIn("nodes", serialized)

    def test_delete_stops_core_and_removes_only_managed_tunnel_files(self) -> None:
        self.runtime.apply_pair(self.pair, local_role="client")
        runtime_dir = self.runtime.runtime_dir
        logs = runtime_dir / "logs"
        libs = runtime_dir / "libs"
        logs.mkdir()
        libs.mkdir()
        (logs / "core.log").write_text("keep diagnostics", encoding="utf-8")
        (libs / "module.bin").write_bytes(b"keep core support data")

        removed = self.runtime.delete_configuration()

        self.assertTrue(removed["deleted"])
        self.assertEqual(removed["tunnel"]["recipe_id"], "tcp.encrypted-forward")
        self.assertFalse(removed["status"]["configured"])
        self.assertEqual(removed["status"]["runtime_state"], "not_configured")
        self.assertEqual(self.control.active_state, "inactive")
        for filename in ("tunnel.json", "core.json", "peer.json", "runtime-state.json"):
            self.assertFalse((runtime_dir / filename).exists())
        self.assertEqual((logs / "core.log").read_text(encoding="utf-8"), "keep diagnostics")
        self.assertEqual((libs / "module.bin").read_bytes(), b"keep core support data")
        self.assertIn("stop", self.control.actions)

    def test_delete_also_removes_a_configured_but_already_stopped_tunnel(self) -> None:
        self.runtime.apply_pair(self.pair, local_role="client")
        self.runtime.perform_action("stop")
        self.assertEqual(self.runtime.status()["runtime_state"], "stopped")

        removed = self.runtime.delete_configuration()

        self.assertTrue(removed["deleted"])
        self.assertFalse(removed["status"]["configured"])
        self.assertEqual(removed["status"]["runtime_state"], "not_configured")
        self.assertEqual(self.control.active_state, "inactive")
        for filename in ("tunnel.json", "core.json", "peer.json", "runtime-state.json"):
            self.assertFalse((self.runtime.runtime_dir / filename).exists())

    def test_delete_failure_keeps_configuration_and_restores_active_service(self) -> None:
        self.runtime.apply_pair(self.pair, local_role="server")
        runtime_dir = self.runtime.runtime_dir
        before = {
            filename: (runtime_dir / filename).read_bytes()
            for filename in ("tunnel.json", "core.json", "peer.json", "runtime-state.json")
        }
        self.control.fail_next = "stop"

        with self.assertRaises(CoreRuntimeError) as error:
            self.runtime.delete_configuration()

        self.assertEqual(error.exception.code, "core_stop_failed")
        self.assertEqual(self.control.active_state, "active")
        for filename, expected in before.items():
            self.assertEqual((runtime_dir / filename).read_bytes(), expected)

    def test_delete_rejects_an_unmanaged_directory_without_stopping_core(self) -> None:
        with self.assertRaises(CoreRuntimeError) as error:
            self.runtime.delete_configuration()
        self.assertEqual(error.exception.code, "core_not_configured")
        self.assertEqual(self.control.actions, [])

    def test_start_requires_a_configured_recipe(self) -> None:
        with self.assertRaises(CoreRuntimeError) as error:
            self.runtime.perform_action("start")
        self.assertEqual(error.exception.code, "core_not_configured")
        self.assertEqual(self.control.actions, ["status"])

    def test_stop_and_restart_use_only_fixed_service_actions(self) -> None:
        self.runtime.apply_pair(self.pair, local_role="server")
        stopped = self.runtime.perform_action("stop")
        self.assertEqual(stopped["runtime_state"], "stopped")
        restarted = self.runtime.perform_action("restart")
        self.assertEqual(restarted["runtime_state"], "active")
        self.assertIn("stop", self.control.actions)
        self.assertIn("restart", self.control.actions)
        self.assertLess(self.control.actions.index("stop"), self.control.actions.index("restart"))
        self.assertEqual(self.control.actions.count("start"), 1)

    def test_failed_restart_restores_the_previous_configuration(self) -> None:
        self.runtime.apply_pair(self.pair, local_role="client")
        original = (self.runtime.runtime_dir / "tunnel.json").read_bytes()
        new_pair = build_tcp_encrypted_forward(
            {
                "local_port": 25011,
                "client_listen_address": "192.0.2.10",
                "server_listen_address": "192.0.2.20",
                "server_address": "203.0.113.45",
                "server_port": 25012,
                "destination_address": "127.0.0.1",
                "destination_port": 22,
            },
            password_factory=lambda _size: "C" * 32,
            salt_factory=lambda _size: "d" * 32,
        )
        configs = {
            side: new_pair["configs"][side]["config"]
            for side in ("client", "server")
        }
        self.control.fail_next = "restart"
        with self.assertRaises(CoreRuntimeError):
            self.runtime.apply_pair(configs, local_role="client")
        self.assertEqual((self.runtime.runtime_dir / "tunnel.json").read_bytes(), original)
        self.assertEqual(self.runtime.status()["runtime_state"], "active")

    def test_status_does_not_expose_package_secrets(self) -> None:
        self.runtime.apply_pair(self.pair, local_role="client")
        status = json.dumps(self.runtime.status())
        self.assertNotIn("A" * 32, status)
        self.assertNotIn("b" * 32, status)


if __name__ == "__main__":
    unittest.main()
