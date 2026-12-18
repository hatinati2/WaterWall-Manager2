from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from waterwall_manager2.api import app, diagnostics
from waterwall_manager2.core_runtime import CoreRuntime, CoreRuntimeError
from waterwall_manager2.core_runtime import make_peer_package

BASE_PATH = "/manager2"


class LocalApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime_temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.runtime_temp.cleanup)
        self.env = patch.dict(
            os.environ,
            {
                "WATERWALL_MANAGER2_DEV_MODE": "1",
                "WATERWALL_MANAGER2_BASE_PATH": "",
                "WATERWALL_MANAGER2_CORE_RUNTIME_DIR": self.runtime_temp.name,
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        diagnostics.clear()
        self.client = TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            client=("127.0.0.1", 43123),
        )

    def request_body(self) -> dict:
        return {
            "local_port": 25001,
            "client_listen_address": "0.0.0.0",
            "server_listen_address": "0.0.0.0",
            "server_address": "203.0.113.10",
            "server_port": 25002,
            "destination_address": "127.0.0.1",
            "destination_port": 25001,
        }

    def test_panel_path_without_trailing_slash_redirects(self) -> None:
        response = self.client.get(BASE_PATH, follow_redirects=False)
        self.assertEqual(response.status_code, 307)
        self.assertEqual(response.headers["location"], BASE_PATH + "/")

    def test_health_is_served_under_panel_path_and_not_root(self) -> None:
        response = self.client.get(BASE_PATH + "/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/api/health").status_code, 404)

    def test_auth_status_uses_local_development_bypass(self) -> None:
        response = self.client.get(BASE_PATH + "/api/auth/status")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["authenticated"])
        self.assertTrue(response.json()["development_bypass"])

    def test_core_status_reports_checksum_verified_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = Path(directory) / "manifest.json"
            manifest_path.write_text(
                json.dumps({
                    "schema_version": 1,
                    "version": "1.6.4",
                    "release": "v1.6.4",
                    "architecture": "linux-x64",
                    "sha256": "a" * 64,
                    "checksum_verified": True,
                    "runtime_state": "not_configured",
                }),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"WATERWALL_MANAGER2_CORE_MANIFEST": str(manifest_path)}):
                response = self.client.get(BASE_PATH + "/api/core/status")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["installed"])
        self.assertEqual(response.json()["version"], "1.6.4")
        self.assertEqual(response.json()["architecture"], "linux-x64")
        self.assertTrue(response.json()["checksum_verified"])
        self.assertEqual(response.json()["runtime_state"], "not_configured")

    def test_core_status_does_not_expose_invalid_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = Path(directory) / "manifest.json"
            manifest_path.write_text('{"schema_version": 9, "secret": "never return"}', encoding="utf-8")
            with patch.dict(os.environ, {"WATERWALL_MANAGER2_CORE_MANIFEST": str(manifest_path)}):
                response = self.client.get(BASE_PATH + "/api/core/status")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["installed"])
        self.assertNotIn("secret", response.text)

    def test_module_catalog_reports_only_reviewed_manager_capabilities(self) -> None:
        response = self.client.get(BASE_PATH + "/api/modules")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        modules = {item["id"]: item for item in payload["modules"]}
        self.assertEqual(modules["security.encryption"]["status"], "ready")
        self.assertEqual(modules["multiplexing.mux"]["status"], "ready")
        self.assertEqual(modules["security.tls"]["status"], "integration_pending")
        self.assertEqual(modules["flow.half-duplex"]["status"], "integration_pending")
        recipes = {item["id"] for item in payload["recipes"]}
        self.assertIn("tcp.encrypted-forward", recipes)
        self.assertIn("tcp.mux-encrypted-forward", recipes)
        self.assertIn("udp.encrypted-forward", recipes)

    def test_mux_recipe_applies_and_imports_as_a_versioned_pair(self) -> None:
        def make_control():
            state = {"active": False, "enabled": False}

            def control(action: str):
                if action == "status":
                    return {
                        "active_state": "active" if state["active"] else "inactive",
                        "unit_state": "enabled" if state["enabled"] else "disabled",
                    }
                if action in {"start", "restart"}:
                    state.update(active=True, enabled=True)
                    return None
                if action == "stop":
                    state.update(active=False, enabled=False)
                    return None
                raise AssertionError(action)

            return control

        first_runtime = CoreRuntime(
            runtime_dir=Path(self.runtime_temp.name) / "mux-panel-a",
            control_runner=make_control(),
            wait_timeout=0.1,
            poll_interval=0.001,
        )
        with patch("waterwall_manager2.api.CoreRuntime", lambda: first_runtime):
            response = self.client.post(
                BASE_PATH + "/api/core/apply",
                json=dict(self.request_body(), local_role="client", recipe_id="tcp.mux-encrypted-forward"),
            )
        self.assertEqual(response.status_code, 200)
        applied = response.json()
        self.assertTrue(applied["ok"])
        self.assertEqual(applied["recipe"]["id"], "tcp.mux-encrypted-forward")
        self.assertEqual(applied["peer_package"]["recipe"], {
            "id": "tcp.mux-encrypted-forward",
            "version": "1.0.0",
        })
        client_nodes = applied["configs"]["client"]["config"]["nodes"]
        self.assertEqual(
            [node["type"] for node in client_nodes],
            ["TcpListener", "MuxClient", "EncryptionClient", "TcpConnector"],
        )

        second_runtime = CoreRuntime(
            runtime_dir=Path(self.runtime_temp.name) / "mux-panel-b",
            control_runner=make_control(),
            wait_timeout=0.1,
            poll_interval=0.001,
        )
        with patch("waterwall_manager2.api.CoreRuntime", lambda: second_runtime):
            imported = self.client.post(
                BASE_PATH + "/api/core/import",
                json={"package": applied["peer_package"]},
            )
        self.assertEqual(imported.status_code, 200)
        imported_payload = imported.json()
        self.assertTrue(imported_payload["ok"])
        self.assertEqual(imported_payload["local_role"], "server")
        self.assertEqual(imported_payload["core"]["recipe_id"], "tcp.mux-encrypted-forward")
        saved_server = json.loads(
            (second_runtime.runtime_dir / "tunnel.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            [node["type"] for node in saved_server["nodes"]],
            ["TcpListener", "EncryptionServer", "MuxServer", "TcpConnector"],
        )

    def test_udp_recipe_applies_imports_and_exposes_secret_free_managed_tunnel(self) -> None:
        def make_control():
            state = {"active": False, "enabled": False}

            def control(action: str):
                if action == "status":
                    return {
                        "active_state": "active" if state["active"] else "inactive",
                        "unit_state": "enabled" if state["enabled"] else "disabled",
                    }
                if action in {"start", "restart"}:
                    state.update(active=True, enabled=True)
                    return None
                if action == "stop":
                    state.update(active=False, enabled=False)
                    return None
                raise AssertionError(action)

            return control

        udp_request = dict(
            self.request_body(),
            destination_port=5353,
            local_role="client",
            recipe_id="udp.encrypted-forward",
        )
        first_runtime = CoreRuntime(
            runtime_dir=Path(self.runtime_temp.name) / "udp-panel-a",
            control_runner=make_control(),
            wait_timeout=0.1,
            poll_interval=0.001,
        )
        with patch("waterwall_manager2.api.CoreRuntime", lambda: first_runtime):
            applied = self.client.post(
                BASE_PATH + "/api/core/apply",
                json=udp_request,
            )
        self.assertEqual(applied.status_code, 200, applied.text)
        first_payload = applied.json()
        self.assertTrue(first_payload["ok"])
        self.assertEqual(first_payload["recipe"]["id"], "udp.encrypted-forward")
        self.assertEqual(
            first_payload["peer_package"]["recipe"],
            {"id": "udp.encrypted-forward", "version": "1.0.0"},
        )
        client_nodes = first_payload["configs"]["client"]["config"]["nodes"]
        self.assertEqual(
            [node["type"] for node in client_nodes],
            ["UdpListener", "EncryptionClient", "UdpConnector"],
        )
        self.assertEqual(first_payload["peer_package"]["target_role"], "server")

        second_runtime = CoreRuntime(
            runtime_dir=Path(self.runtime_temp.name) / "udp-panel-b",
            control_runner=make_control(),
            wait_timeout=0.1,
            poll_interval=0.001,
        )
        with patch("waterwall_manager2.api.CoreRuntime", lambda: second_runtime):
            imported = self.client.post(
                BASE_PATH + "/api/core/import",
                json={"package": first_payload["peer_package"]},
            )
            managed_response = self.client.get(BASE_PATH + "/api/core/managed-tunnel")

        self.assertEqual(imported.status_code, 200)
        imported_payload = imported.json()
        self.assertTrue(imported_payload["ok"])
        self.assertEqual(imported_payload["local_role"], "server")
        self.assertEqual(imported_payload["core"]["recipe_id"], "udp.encrypted-forward")
        saved_server = json.loads(
            (second_runtime.runtime_dir / "tunnel.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            [node["type"] for node in saved_server["nodes"]],
            ["UdpListener", "EncryptionServer", "UdpConnector"],
        )
        self.assertEqual(managed_response.status_code, 200)
        managed = managed_response.json()
        self.assertTrue(managed["configured"])
        self.assertEqual(managed["tunnel"]["recipe_id"], "udp.encrypted-forward")
        self.assertEqual(managed["tunnel"]["destination_port"], 5353)
        self.assertNotIn("password", managed_response.text)
        self.assertNotIn("salt", managed_response.text)
        self.assertNotIn("nodes", managed_response.text)

    def test_core_apply_generates_and_starts_the_selected_local_side(self) -> None:
        control_state = {"active": False, "enabled": False}

        def control(action: str):
            if action == "status":
                return {
                    "active_state": "active" if control_state["active"] else "inactive",
                    "unit_state": "enabled" if control_state["enabled"] else "disabled",
                }
            if action == "start":
                control_state.update(active=True, enabled=True)
                return None
            if action == "restart":
                control_state.update(active=True, enabled=True)
                return None
            if action == "stop":
                control_state.update(active=False, enabled=False)
                return None
            raise AssertionError(action)

        runtime = CoreRuntime(
            runtime_dir=self.runtime_temp.name,
            control_runner=control,
            wait_timeout=0.1,
            poll_interval=0.001,
        )
        with patch("waterwall_manager2.api.CoreRuntime", lambda: runtime):
            response = self.client.post(
                BASE_PATH + "/api/core/apply",
                json=dict(self.request_body(), local_role="server"),
            )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["local_role"], "server")
        self.assertEqual(payload["peer_package"]["target_role"], "client")
        self.assertEqual(payload["core"]["runtime_state"], "active")
        self.assertEqual(payload["validation"]["service_startup"], "systemd_active")
        self.assertEqual(payload["validation"]["exact_binary_config_acceptance"], "not_proven")
        self.assertTrue(payload["runtime_validation_required"])
        saved = json.loads((Path(self.runtime_temp.name) / "tunnel.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, payload["configs"]["server"]["config"])
        event_codes = {event["event_code"] for event in self.client.get(BASE_PATH + "/api/logs").json()["events"]}
        self.assertIn("CORE_CONFIGURATION_APPLIED", event_codes)

    def test_core_apply_rejects_invalid_or_unhashable_role(self) -> None:
        response = self.client.post(
            BASE_PATH + "/api/core/apply",
            json=dict(self.request_body(), local_role=[]),
        )
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json()["ok"])

    def test_core_import_rejects_modified_topology_before_control_action(self) -> None:
        generated = self.client.post(
            BASE_PATH + "/api/recipes/tcp.encrypted-forward/build",
            json=self.request_body(),
        ).json()
        package = make_peer_package(
            {
                "client": generated["configs"]["client"]["config"],
                "server": generated["configs"]["server"]["config"],
            },
            target_role="server",
        )
        package["configs"]["server"]["nodes"][0]["settings"]["port"] += 1
        response = self.client.post(BASE_PATH + "/api/core/import", json={"package": package})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])

    def test_partner_package_imports_through_second_manager_panel(self) -> None:
        def make_control():
            state = {"active": False, "enabled": False}

            def control(action: str):
                if action == "status":
                    return {
                        "active_state": "active" if state["active"] else "inactive",
                        "unit_state": "enabled" if state["enabled"] else "disabled",
                    }
                if action in {"start", "restart"}:
                    state.update(active=True, enabled=True)
                    return None
                if action == "stop":
                    state.update(active=False, enabled=False)
                    return None
                raise AssertionError(action)

            return control

        # Panel A applies its local Client side and exports the canonical Server package.
        first_runtime = CoreRuntime(
            runtime_dir=Path(self.runtime_temp.name) / "panel-a" / "core-runtime",
            control_runner=make_control(),
            wait_timeout=0.1,
            poll_interval=0.001,
        )
        with patch("waterwall_manager2.api.CoreRuntime", lambda: first_runtime):
            applied = self.client.post(
                BASE_PATH + "/api/core/apply",
                json=dict(self.request_body(), local_role="client"),
            )
        self.assertEqual(applied.status_code, 200)
        first_payload = applied.json()
        self.assertTrue(first_payload["ok"])
        self.assertEqual(first_payload["peer_package"]["target_role"], "server")
        self.assertEqual(first_payload["core"]["runtime_state"], "active")

        # Reuse the exact pair generated by Apply; rebuilding a Recipe would rotate its secrets.
        pair = first_payload["peer_package"]["configs"]

        # Panel B has an independent runtime directory and imports through the public API.
        second_runtime = CoreRuntime(
            runtime_dir=Path(self.runtime_temp.name) / "panel-b" / "core-runtime",
            control_runner=make_control(),
            wait_timeout=0.1,
            poll_interval=0.001,
        )
        with patch("waterwall_manager2.api.CoreRuntime", lambda: second_runtime):
            imported = self.client.post(
                BASE_PATH + "/api/core/import",
                json={"package": first_payload["peer_package"]},
            )
        self.assertEqual(imported.status_code, 200)
        second_payload = imported.json()
        self.assertTrue(second_payload["ok"])
        self.assertEqual(second_payload["local_role"], "server")
        self.assertEqual(second_payload["peer_package"]["target_role"], "client")
        self.assertEqual(second_payload["core"]["runtime_state"], "active")

        saved_server = json.loads(
            (second_runtime.runtime_dir / "tunnel.json").read_text(encoding="utf-8")
        )
        self.assertEqual(saved_server, pair["server"])
        self.assertNotEqual(first_runtime.runtime_dir, second_runtime.runtime_dir)
        self.assertEqual(first_runtime.status()["role"], "client")
        self.assertEqual(second_runtime.status()["role"], "server")

    def test_managed_tunnel_endpoint_returns_safe_editable_fields(self) -> None:
        control_state = {"active": False, "enabled": False}

        def control(action: str):
            if action == "status":
                return {
                    "active_state": "active" if control_state["active"] else "inactive",
                    "unit_state": "enabled" if control_state["enabled"] else "disabled",
                }
            if action in {"start", "restart"}:
                control_state.update(active=True, enabled=True)
                return None
            if action == "stop":
                control_state.update(active=False, enabled=False)
                return None
            raise AssertionError(action)

        runtime = CoreRuntime(
            runtime_dir=self.runtime_temp.name,
            control_runner=control,
            wait_timeout=0.1,
            poll_interval=0.001,
        )
        with patch("waterwall_manager2.api.CoreRuntime", lambda: runtime):
            applied = self.client.post(
                BASE_PATH + "/api/core/apply",
                json=dict(self.request_body(), local_role="client", recipe_id="tcp.mux-encrypted-forward"),
            )
            self.assertEqual(applied.status_code, 200)
            response = self.client.get(BASE_PATH + "/api/core/managed-tunnel")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["configured"])
        self.assertEqual(payload["tunnel"]["recipe_id"], "tcp.mux-encrypted-forward")
        self.assertEqual(payload["tunnel"]["local_role"], "client")
        self.assertEqual(payload["tunnel"]["server_address"], "203.0.113.10")
        self.assertEqual(payload["tunnel"]["destination_port"], 25001)
        self.assertNotIn("password", response.text)
        self.assertNotIn("salt", response.text)
        self.assertNotIn("nodes", response.text)

    def test_core_delete_api_stops_core_and_removes_only_managed_files(self) -> None:
        control_state = {"active": False, "enabled": False}
        actions: list[str] = []

        def control(action: str):
            actions.append(action)
            if action == "status":
                return {
                    "active_state": "active" if control_state["active"] else "inactive",
                    "unit_state": "enabled" if control_state["enabled"] else "disabled",
                }
            if action in {"start", "restart"}:
                control_state.update(active=True, enabled=True)
                return None
            if action == "stop":
                control_state.update(active=False, enabled=False)
                return None
            raise AssertionError(action)

        runtime = CoreRuntime(
            runtime_dir=self.runtime_temp.name,
            control_runner=control,
            wait_timeout=0.1,
            poll_interval=0.001,
        )
        with patch("waterwall_manager2.api.CoreRuntime", lambda: runtime):
            applied = self.client.post(
                BASE_PATH + "/api/core/apply",
                json=dict(self.request_body(), local_role="server"),
            )
            self.assertEqual(applied.status_code, 200)
            logs_dir = Path(self.runtime_temp.name) / "logs"
            logs_dir.mkdir()
            (logs_dir / "core.log").write_text("keep", encoding="utf-8")
            removed = self.client.post(BASE_PATH + "/api/core/delete", json={})
            managed = self.client.get(BASE_PATH + "/api/core/managed-tunnel")

        self.assertEqual(removed.status_code, 200)
        self.assertTrue(removed.json()["deleted"])
        self.assertFalse(removed.json()["core"]["configured"])
        self.assertEqual(managed.json(), {"configured": False, "tunnel": None})
        for filename in ("tunnel.json", "core.json", "peer.json", "runtime-state.json"):
            self.assertFalse((Path(self.runtime_temp.name) / filename).exists())
        self.assertEqual((logs_dir / "core.log").read_text(encoding="utf-8"), "keep")
        self.assertIn("stop", actions)
        event_codes = {event["event_code"] for event in self.client.get(BASE_PATH + "/api/logs").json()["events"]}
        self.assertIn("CORE_CONFIGURATION_DELETED", event_codes)

    def test_core_delete_api_keeps_tunnel_when_core_cannot_stop(self) -> None:
        control_state = {"active": False, "enabled": False}
        fail_next: str | None = None

        def control(action: str):
            nonlocal fail_next
            if action == "status":
                return {
                    "active_state": "active" if control_state["active"] else "inactive",
                    "unit_state": "enabled" if control_state["enabled"] else "disabled",
                }
            if action == fail_next:
                fail_next = None
                raise CoreRuntimeError("core_stop_failed")
            if action in {"start", "restart"}:
                control_state.update(active=True, enabled=True)
                return None
            if action == "stop":
                control_state.update(active=False, enabled=False)
                return None
            raise AssertionError(action)

        runtime = CoreRuntime(
            runtime_dir=self.runtime_temp.name,
            control_runner=control,
            wait_timeout=0.1,
            poll_interval=0.001,
        )
        with patch("waterwall_manager2.api.CoreRuntime", lambda: runtime):
            applied = self.client.post(
                BASE_PATH + "/api/core/apply",
                json=dict(self.request_body(), local_role="client"),
            )
            self.assertEqual(applied.status_code, 200)
            before = (Path(self.runtime_temp.name) / "tunnel.json").read_bytes()
            fail_next = "stop"
            removed = self.client.post(BASE_PATH + "/api/core/delete", json={})
            status = self.client.get(BASE_PATH + "/api/core/status")

        self.assertEqual(removed.status_code, 503)
        self.assertFalse(removed.json()["ok"])
        self.assertEqual(status.json()["runtime_state"], "active")
        self.assertEqual((Path(self.runtime_temp.name) / "tunnel.json").read_bytes(), before)

    def test_core_action_cannot_start_without_an_applied_recipe(self) -> None:
        response = self.client.post(BASE_PATH + "/api/core/action", json={"action": "start"})
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json()["ok"])
        self.assertEqual(response.json()["errors"][0]["code"], "core_not_configured")

    def test_core_peer_package_requires_an_applied_pair(self) -> None:
        response = self.client.get(BASE_PATH + "/api/core/peer-package")
        self.assertEqual(response.status_code, 404)

    def test_build_returns_paired_configs_and_request_id(self) -> None:
        response = self.client.post(
            BASE_PATH + "/api/recipes/tcp.encrypted-forward/build",
            json=self.request_body(),
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertRegex(payload["request_id"], r"^[a-f0-9]{16}$")
        client_settings = payload["configs"]["client"]["config"]["nodes"][1]["settings"]
        server_settings = payload["configs"]["server"]["config"]["nodes"][1]["settings"]
        self.assertEqual(client_settings, server_settings)

    def test_logs_do_not_contain_secret_or_server_address(self) -> None:
        payload = self.client.post(
            BASE_PATH + "/api/recipes/tcp.encrypted-forward/build",
            json=self.request_body(),
        ).json()
        secret = payload["configs"]["client"]["config"]["nodes"][1]["settings"]["password"]
        logs = self.client.get(BASE_PATH + "/api/logs").json()
        serialized = json.dumps(logs)
        self.assertNotIn(secret, serialized)
        self.assertNotIn("203.0.113.10", serialized)
        self.assertNotIn("127.0.0.1", serialized)

    def test_invalid_input_is_reported_in_english_and_logged(self) -> None:
        request_body = self.request_body()
        request_body["server_port"] = 70000
        response = self.client.post(
            BASE_PATH + "/api/recipes/tcp.encrypted-forward/build",
            json=request_body,
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertFalse(payload["ok"])
        self.assertIn("Port must be an integer", payload["errors"][0]["message"])
        events = self.client.get(BASE_PATH + "/api/logs").json()["events"]
        self.assertEqual(events[0]["event_code"], "RECIPE_BUILD_REJECTED")
        self.assertEqual(events[0]["error_code"], "invalid_port")

    def test_export_contains_diagnostics_but_not_raw_configs(self) -> None:
        self.client.post(
            BASE_PATH + "/api/recipes/tcp.encrypted-forward/build",
            json=self.request_body(),
        )
        response = self.client.get(BASE_PATH + "/api/logs/export")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        serialized = json.dumps(payload)
        self.assertFalse(payload["privacy"]["includes_raw_configuration"])
        self.assertNotIn('"nodes"', serialized)
        self.assertNotIn('"password"', serialized)
        self.assertNotIn("203.0.113.10", serialized)

    def test_development_mode_rejects_non_loopback_clients(self) -> None:
        remote_client = TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            client=("203.0.113.9", 43123),
        )
        response = remote_client.get(BASE_PATH + "/api/logs")
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
