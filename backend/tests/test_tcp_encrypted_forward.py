from __future__ import annotations

import unittest

from waterwall_manager2.recipes.registry import build_recipe, resolve_goal
from waterwall_manager2.recipes.tcp_encrypted_forward import (
    GOAL_ID,
    RECIPE_ID,
    build_tcp_encrypted_forward,
    redact_config,
)


class TcpEncryptedForwardRecipeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.request = {
            "local_port": 25001,
            "client_listen_address": "0.0.0.0",
            "server_listen_address": "0.0.0.0",
            "server_address": "203.0.113.44",
            "server_port": 25002,
            "destination_address": "127.0.0.1",
            "destination_port": 25001,
        }

    @staticmethod
    def password_factory(_: int) -> str:
        return "A" * 32

    @staticmethod
    def salt_factory(_: int) -> str:
        return "b" * 32

    def build(self, request=None):
        return build_tcp_encrypted_forward(
            self.request if request is None else request,
            password_factory=self.password_factory,
            salt_factory=self.salt_factory,
        )

    def test_builds_two_three_node_chains_with_matching_encryption(self) -> None:
        result = self.build()

        self.assertTrue(result["ok"])
        self.assertEqual(result["recipe"]["id"], RECIPE_ID)
        client = result["configs"]["client"]["config"]
        server = result["configs"]["server"]["config"]
        self.assertEqual(
            [node["type"] for node in client["nodes"]],
            ["TcpListener", "EncryptionClient", "TcpConnector"],
        )
        self.assertEqual(
            [node["type"] for node in server["nodes"]],
            ["TcpListener", "EncryptionServer", "TcpConnector"],
        )
        self.assertEqual(
            client["nodes"][1]["settings"],
            server["nodes"][1]["settings"],
        )
        self.assertEqual(client["nodes"][2]["settings"]["address"], "203.0.113.44")
        self.assertEqual(server["nodes"][2]["settings"]["address"], "127.0.0.1")
        self.assertEqual(client["nodes"][0]["settings"]["port"], 25001)
        self.assertEqual(server["nodes"][2]["settings"]["port"], 25001)
        self.assertEqual(client["nodes"][2]["settings"]["port"], 25002)
        self.assertEqual(server["nodes"][0]["settings"]["port"], 25002)

    def test_both_endpoint_listener_addresses_are_user_selected(self) -> None:
        result = self.build()
        client = result["configs"]["client"]["config"]
        server = result["configs"]["server"]["config"]
        self.assertEqual(client["nodes"][0]["settings"]["address"], "0.0.0.0")
        self.assertEqual(server["nodes"][0]["settings"]["address"], "0.0.0.0")

        request = dict(self.request)
        request["client_listen_address"] = "192.0.2.10"
        request["server_listen_address"] = "192.0.2.20"
        custom = self.build(request)
        self.assertTrue(custom["ok"])
        self.assertEqual(custom["configs"]["client"]["config"]["nodes"][0]["settings"]["address"], "192.0.2.10")
        self.assertEqual(custom["configs"]["server"]["config"]["nodes"][0]["settings"]["address"], "192.0.2.20")

    def test_listener_addresses_accept_ipv6_and_reject_hostnames(self) -> None:
        request = dict(self.request, client_listen_address="::", server_listen_address="2001:db8::10")
        result = self.build(request)
        self.assertTrue(result["ok"])
        request["client_listen_address"] = "listener.example"
        rejected = self.build(request)
        self.assertFalse(rejected["ok"])
        self.assertIn("invalid_listener_address", {issue["code"] for issue in rejected["errors"]})

    def test_server_connector_port_matches_server_listener_port(self) -> None:
        result = self.build()
        client = result["configs"]["client"]["config"]
        server = result["configs"]["server"]["config"]
        self.assertEqual(client["nodes"][2]["settings"]["port"], server["nodes"][0]["settings"]["port"])

    def test_secret_generation_respects_core_layer_four_limit(self) -> None:
        result = self.build()
        settings = result["configs"]["client"]["config"]["nodes"][1]["settings"]
        self.assertEqual(len(settings["password"].encode("utf-8")), 32)
        self.assertEqual(len(settings["salt"].encode("utf-8")), 32)
        self.assertEqual(settings["algorithm"], "chacha20-poly1305")
        self.assertEqual(settings["kdf-iterations"], 20_000)
        self.assertEqual(settings["max-frame-size"], 16_356)

    def test_invalid_input_never_returns_partial_configs(self) -> None:
        for field, value in (
            ("local_port", 0),
            ("local_port", 65536),
            ("local_port", True),
            ("server_port", "443"),
            ("destination_port", 22.0),
        ):
            with self.subTest(field=field, value=value):
                request = dict(self.request)
                request[field] = value
                result = self.build(request)
                self.assertFalse(result["ok"])
                self.assertIsNone(result["configs"])
                self.assertTrue(result["errors"])

    def test_rejects_listener_ports_that_need_root_privileges(self) -> None:
        for field in ("local_port", "server_port"):
            with self.subTest(field=field):
                request = dict(self.request)
                request[field] = 443
                result = self.build(request)
                self.assertFalse(result["ok"])
                self.assertIsNone(result["configs"])
                self.assertIn("invalid_port", {issue["code"] for issue in result["errors"]})

    def test_rejects_wildcard_connector_destinations(self) -> None:
        for field, value in (
            ("server_address", "0.0.0.0"),
            ("server_address", "::"),
            ("destination_address", "0.0.0.0"),
            ("destination_address", "::"),
            ("server_address", "::ffff:0.0.0.0"),
        ):
            with self.subTest(field=field, value=value):
                request = dict(self.request)
                request[field] = value
                result = self.build(request)
                self.assertFalse(result["ok"])
                self.assertIsNone(result["configs"])
                self.assertIn("wildcard_destination", {issue["code"] for issue in result["errors"]})

    def test_rejects_url_syntax_and_paths_in_host_fields(self) -> None:
        for value in (
            "https://example.com",
            "example.com:443",
            "example.com/path",
            "user@example.com",
            "bad host.example",
        ):
            with self.subTest(value=value):
                request = dict(self.request)
                request["server_address"] = value
                result = self.build(request)
                self.assertFalse(result["ok"])
                self.assertIsNone(result["configs"])

    def test_normalizes_idn_hostname_and_ipv6_literal(self) -> None:
        request = dict(self.request)
        request["server_address"] = "مثال.ایران"
        request["destination_address"] = "2001:db8::1"
        result = self.build(request)
        self.assertTrue(result["ok"])
        self.assertEqual(
            result["configs"]["client"]["config"]["nodes"][2]["settings"]["address"],
            "xn--mgbh0fb.xn--mgba3a4f16a",
        )
        self.assertEqual(
            result["configs"]["server"]["config"]["nodes"][2]["settings"]["address"],
            "2001:db8::1",
        )

    def test_rejects_unknown_recipe_fields(self) -> None:
        request = dict(self.request, arbitrary_node="TcpListener")
        result = self.build(request)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["configs"])
        self.assertIn("unknown_field", {issue["code"] for issue in result["errors"]})

    def test_rejects_bad_secret_factory_output(self) -> None:
        result = build_tcp_encrypted_forward(
            self.request,
            password_factory=lambda _: "x" * 33,
            salt_factory=lambda _: "s" * 16,
        )
        self.assertFalse(result["ok"])
        self.assertIsNone(result["configs"])
        self.assertEqual(result["errors"][0]["code"], "secret_generation_failed")

    def test_secret_factory_exception_fails_closed(self) -> None:
        result = build_tcp_encrypted_forward(
            self.request,
            password_factory=lambda _: (_ for _ in ()).throw(OSError("entropy unavailable")),
            salt_factory=self.salt_factory,
        )
        self.assertFalse(result["ok"])
        self.assertIsNone(result["configs"])
        self.assertEqual(result["errors"][0]["code"], "secret_generation_failed")

    def test_redaction_removes_password_without_mutating_original(self) -> None:
        result = self.build()
        client = result["configs"]["client"]["config"]
        redacted = redact_config(client)
        self.assertEqual(redacted["nodes"][1]["settings"]["password"], "[REDACTED]")
        self.assertEqual(client["nodes"][1]["settings"]["password"], "A" * 32)

    def test_recursive_redaction_removes_nested_credentials_and_salt(self) -> None:
        source = {
            "nodes": [{
                "type": "WireGuardClient",
                "settings": {
                    "private-key": "private-key-marker",
                    "preshared_key": "psk-marker",
                    "api_token": "api-token-marker",
                    "salt": "salt-marker",
                    "port": 443,
                },
            }],
        }
        redacted = redact_config(source)
        serialized = str(redacted)
        for marker in ("private-key-marker", "psk-marker", "api-token-marker", "salt-marker"):
            self.assertNotIn(marker, serialized)
        self.assertIn("443", serialized)
        self.assertEqual(source["nodes"][0]["settings"]["private-key"], "private-key-marker")

    def test_registry_is_static_and_maps_goal_to_only_approved_recipe(self) -> None:
        self.assertEqual(resolve_goal(GOAL_ID), (RECIPE_ID, "tcp.mux-encrypted-forward"))
        self.assertEqual(resolve_goal("arbitrary.goal"), ())
        unsupported = build_recipe("../../arbitrary", self.request)
        self.assertFalse(unsupported["ok"])
        self.assertIsNone(unsupported["configs"])
        built = build_recipe(RECIPE_ID, self.request)
        self.assertTrue(built["ok"])

    def test_input_validation_rejects_non_mapping(self) -> None:
        result = build_tcp_encrypted_forward(None)  # type: ignore[arg-type]
        self.assertFalse(result["ok"])
        self.assertIsNone(result["configs"])


if __name__ == "__main__":
    unittest.main()
