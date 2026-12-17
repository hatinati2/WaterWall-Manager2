from __future__ import annotations

import unittest

from waterwall_manager2.modules.registry import (
    ModuleCompositionError,
    compose_module_stack,
    linearize_nodes,
    list_modules,
)


class ModuleEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.encryption_settings = {
            "algorithm": "chacha20-poly1305",
            "password": "A" * 32,
            "salt": "b" * 32,
            "kdf-iterations": 20_000,
            "max-frame-size": 16_356,
        }

    def test_composes_client_layers_and_reverses_server_layers(self) -> None:
        client, server, manifest = compose_module_stack(
            ["multiplexing.mux", "security.encryption"],
            {
                "multiplexing.mux": {},
                "security.encryption": self.encryption_settings,
            },
        )
        self.assertEqual(
            [node["type"] for node in client],
            ["MuxClient", "EncryptionClient"],
        )
        self.assertEqual(
            [node["type"] for node in server],
            ["EncryptionServer", "MuxServer"],
        )
        self.assertEqual(
            [item["module_id"] for item in manifest],
            ["multiplexing.mux", "security.encryption"],
        )
        self.assertEqual(client[0]["settings"]["flow-control"], "reactive")
        self.assertEqual(server[1]["settings"]["flow-control"], "reactive")
        self.assertEqual(client[1]["settings"], server[0]["settings"])

    def test_linearize_nodes_builds_only_forward_references(self) -> None:
        nodes = linearize_nodes([
            {"name": "entry", "type": "TcpListener", "settings": {}},
            {"name": "mux", "type": "MuxClient", "settings": {}},
            {"name": "exit", "type": "TcpConnector", "settings": {}},
        ])
        self.assertEqual([node.get("next") for node in nodes], ["mux", "exit", None])

    def test_module_catalog_distinguishes_ready_from_pending(self) -> None:
        catalog = {item["id"]: item for item in list_modules()}
        self.assertEqual(catalog["security.encryption"]["status"], "ready")
        self.assertEqual(catalog["multiplexing.mux"]["status"], "ready")
        self.assertEqual(catalog["security.tls"]["status"], "integration_pending")
        self.assertEqual(catalog["flow.half-duplex"]["status"], "integration_pending")
        self.assertIn("private-key", catalog["security.tls"]["integration_note"])

    def test_pending_core_module_cannot_be_composed(self) -> None:
        with self.assertRaises(ModuleCompositionError):
            compose_module_stack(
                ["security.tls"],
                {"security.tls": {}},
            )
        with self.assertRaises(ModuleCompositionError):
            compose_module_stack(
                ["flow.half-duplex"],
                {"flow.half-duplex": {}},
            )

    def test_unknown_duplicate_and_unmatched_modules_are_rejected(self) -> None:
        with self.assertRaises(ModuleCompositionError):
            compose_module_stack(["arbitrary.node"], {"arbitrary.node": {}})
        with self.assertRaises(ModuleCompositionError):
            compose_module_stack(
                ["security.encryption", "security.encryption"],
                {"security.encryption": self.encryption_settings},
            )
        with self.assertRaises(ModuleCompositionError):
            compose_module_stack(
                ["security.encryption"],
                {"multiplexing.mux": {}},
            )

    def test_encryption_module_rejects_extra_settings(self) -> None:
        settings = dict(self.encryption_settings, arbitrary="not-allowed")
        with self.assertRaises(ModuleCompositionError):
            compose_module_stack(
                ["security.encryption"],
                {"security.encryption": settings},
            )


if __name__ == "__main__":
    unittest.main()
