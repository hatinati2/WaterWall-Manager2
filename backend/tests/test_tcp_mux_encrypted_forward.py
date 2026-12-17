from __future__ import annotations

import copy
import unittest

from waterwall_manager2.recipes.registry import (
    build_recipe,
    validate_recipe_pair,
)
from waterwall_manager2.recipes.tcp_mux_encrypted_forward import (
    MODULE_STACK,
    RECIPE_ID,
    RECIPE_VERSION,
    build_tcp_mux_encrypted_forward,
    validate_tcp_mux_encrypted_pair,
)


class TcpMuxEncryptedForwardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.request = {
            "local_port": 25011,
            "client_listen_address": "192.0.2.11",
            "server_listen_address": "198.51.100.22",
            "server_address": "203.0.113.44",
            "server_port": 25012,
            "destination_address": "127.0.0.1",
            "destination_port": 25011,
        }

    @staticmethod
    def password_factory(_: int) -> str:
        return "A" * 32

    @staticmethod
    def salt_factory(_: int) -> str:
        return "b" * 32

    def build(self, request=None):
        return build_tcp_mux_encrypted_forward(
            self.request if request is None else request,
            password_factory=self.password_factory,
            salt_factory=self.salt_factory,
        )

    def test_builds_paired_mux_and_encryption_layers(self) -> None:
        result = self.build()
        self.assertTrue(result["ok"])
        self.assertEqual(result["recipe"]["id"], RECIPE_ID)
        self.assertEqual(result["recipe"]["version"], RECIPE_VERSION)
        self.assertEqual(result["recipe"]["modules"], list(MODULE_STACK))

        client = result["configs"]["client"]["config"]
        server = result["configs"]["server"]["config"]
        self.assertEqual(
            [node["type"] for node in client["nodes"]],
            ["TcpListener", "MuxClient", "EncryptionClient", "TcpConnector"],
        )
        self.assertEqual(
            [node["type"] for node in server["nodes"]],
            ["TcpListener", "EncryptionServer", "MuxServer", "TcpConnector"],
        )
        self.assertEqual(
            [node.get("next") for node in client["nodes"]],
            ["mux-out", "encrypt-out", "remote-transport", None],
        )
        self.assertEqual(
            [node.get("next") for node in server["nodes"]],
            ["decrypt-in", "mux-in", "local-service", None],
        )
        self.assertEqual(
            client["nodes"][2]["settings"],
            server["nodes"][1]["settings"],
        )
        self.assertEqual(client["nodes"][1]["settings"]["flow-control"], "reactive")
        self.assertEqual(server["nodes"][2]["settings"]["flow-control"], "reactive")
        self.assertEqual(client["nodes"][0]["settings"]["address"], "192.0.2.11")
        self.assertEqual(server["nodes"][0]["settings"]["address"], "198.51.100.22")
        self.assertEqual(client["nodes"][3]["settings"]["port"], 25012)
        self.assertEqual(server["nodes"][3]["settings"]["port"], 25011)
        self.assertTrue(result["validation"]["module_engine"] == "passed")
        self.assertTrue(validate_tcp_mux_encrypted_pair({
            "client": client,
            "server": server,
        }))

    def test_registry_builds_mux_recipe(self) -> None:
        result = build_recipe(RECIPE_ID, self.request)
        self.assertTrue(result["ok"])
        self.assertEqual(result["module_engine"]["stack"], list(MODULE_STACK))

    def test_pair_validation_rejects_module_or_endpoint_tampering(self) -> None:
        result = self.build()
        pair = {
            "client": result["configs"]["client"]["config"],
            "server": result["configs"]["server"]["config"],
        }
        self.assertTrue(validate_recipe_pair(RECIPE_ID, pair))

        changed_mux = copy.deepcopy(pair)
        changed_mux["server"]["nodes"][2]["settings"]["flow-control"] = "credit"
        self.assertFalse(validate_tcp_mux_encrypted_pair(changed_mux))

        changed_endpoint = copy.deepcopy(pair)
        changed_endpoint["client"]["nodes"][3]["settings"]["port"] += 1
        self.assertFalse(validate_recipe_pair(RECIPE_ID, changed_endpoint))

    def test_custom_addresses_and_ports_are_preserved(self) -> None:
        request = dict(self.request)
        request.update({
            "local_port": 31234,
            "client_listen_address": "::",
            "server_listen_address": "2001:db8::10",
            "server_address": "mux-peer.example.test",
            "server_port": 41234,
            "destination_address": "192.0.2.99",
            "destination_port": 7589,
        })
        result = self.build(request)
        self.assertTrue(result["ok"])
        client = result["configs"]["client"]["config"]
        server = result["configs"]["server"]["config"]
        self.assertEqual(client["nodes"][0]["settings"], {
            "address": "::", "port": 31234, "nodelay": True,
        })
        self.assertEqual(server["nodes"][0]["settings"], {
            "address": "2001:db8::10", "port": 41234, "nodelay": True,
        })
        self.assertEqual(client["nodes"][3]["settings"]["address"], "mux-peer.example.test")
        self.assertEqual(server["nodes"][3]["settings"]["address"], "192.0.2.99")
        self.assertEqual(server["nodes"][3]["settings"]["port"], 7589)

    def test_invalid_input_returns_no_partial_config(self) -> None:
        request = dict(self.request)
        request["server_port"] = 70000
        result = self.build(request)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["configs"])
        self.assertIn("invalid_port", {issue["code"] for issue in result["errors"]})

    def test_unknown_recipe_fields_are_rejected(self) -> None:
        request = dict(self.request, arbitrary_module="ShellNode")
        result = self.build(request)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["configs"])
        self.assertIn("unknown_field", {issue["code"] for issue in result["errors"]})


if __name__ == "__main__":
    unittest.main()
