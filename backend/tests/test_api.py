from __future__ import annotations

import json
import unittest

from fastapi.testclient import TestClient

from waterwall_manager2.api import app, diagnostics


class LocalApiTests(unittest.TestCase):
    def setUp(self) -> None:
        diagnostics.clear()
        self.client = TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            client=("127.0.0.1", 43123),
        )

    def request_body(self) -> dict:
        return {
            "local_port": 1080,
            "server_address": "203.0.113.10",
            "server_port": 9443,
            "destination_address": "127.0.0.1",
            "destination_port": 22,
        }

    def test_health_is_local_and_no_store(self) -> None:
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_build_returns_paired_configs_and_request_id(self) -> None:
        response = self.client.post(
            "/api/recipes/tcp.encrypted-forward/build",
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
            "/api/recipes/tcp.encrypted-forward/build",
            json=self.request_body(),
        ).json()
        secret = payload["configs"]["client"]["config"]["nodes"][1]["settings"]["password"]
        logs = self.client.get("/api/logs").json()
        serialized = json.dumps(logs)
        self.assertNotIn(secret, serialized)
        self.assertNotIn("203.0.113.10", serialized)
        self.assertNotIn("127.0.0.1", serialized)

    def test_invalid_input_is_reported_in_english_and_logged(self) -> None:
        request_body = self.request_body()
        request_body["server_port"] = 70000
        response = self.client.post(
            "/api/recipes/tcp.encrypted-forward/build",
            json=request_body,
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertFalse(payload["ok"])
        self.assertIn("Port must be an integer", payload["errors"][0]["message"])
        events = self.client.get("/api/logs").json()["events"]
        self.assertEqual(events[0]["event_code"], "RECIPE_BUILD_REJECTED")
        self.assertEqual(events[0]["error_code"], "invalid_port")

    def test_export_contains_diagnostics_but_not_raw_configs(self) -> None:
        self.client.post(
            "/api/recipes/tcp.encrypted-forward/build",
            json=self.request_body(),
        )
        response = self.client.get("/api/logs/export")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        serialized = json.dumps(payload)
        self.assertTrue(payload["privacy"]["includes_raw_configuration"] is False)
        self.assertNotIn('"nodes"', serialized)
        self.assertNotIn('"password"', serialized)
        self.assertNotIn("203.0.113.10", serialized)

    def test_non_loopback_host_is_rejected(self) -> None:
        response = self.client.get("/api/logs", headers={"Host": "example.com"})
        self.assertEqual(response.status_code, 403)

    def test_non_loopback_client_is_rejected(self) -> None:
        remote_client = TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            client=("203.0.113.9", 43123),
        )
        response = remote_client.get("/api/logs")
        self.assertEqual(response.status_code, 403)

    def test_untrusted_browser_origin_is_rejected(self) -> None:
        response = self.client.get(
            "/api/logs",
            headers={"Origin": "https://attacker.example"},
        )
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
