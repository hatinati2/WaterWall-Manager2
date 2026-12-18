from __future__ import annotations

import copy
import tempfile
import unittest

from waterwall_manager2.core_runtime import CoreRuntime

from waterwall_manager2.recipes.registry import (
    build_recipe,
    resolve_goal,
    validate_recipe_pair,
)
from waterwall_manager2.recipes.udp_encrypted_forward import (
    CORE_SOURCE_COMMIT,
    CORE_SOURCE_VERSION,
    GOAL_ID,
    RECIPE_ID,
    RECIPE_VERSION,
    build_udp_encrypted_forward,
    validate_udp_encrypted_forward_pair,
)


class UdpEncryptedForwardRecipeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.request = {
            "local_port": 25001,
            "client_listen_address": "0.0.0.0",
            "server_listen_address": "0.0.0.0",
            "server_address": "203.0.113.44",
            "server_port": 25002,
            "destination_address": "127.0.0.1",
            "destination_port": 5353,
        }

    @staticmethod
    def password_factory(_: int) -> str:
        return "A" * 32

    @staticmethod
    def salt_factory(_: int) -> str:
        return "b" * 32

    def build(self, request=None):
        return build_udp_encrypted_forward(
            self.request if request is None else request,
            password_factory=self.password_factory,
            salt_factory=self.salt_factory,
        )

    def test_builds_paired_udp_datagram_chains(self) -> None:
        result = self.build()

        self.assertTrue(result["ok"])
        self.assertEqual(result["recipe"]["id"], RECIPE_ID)
        self.assertEqual(result["recipe"]["version"], RECIPE_VERSION)
        client = result["configs"]["client"]["config"]
        server = result["configs"]["server"]["config"]
        self.assertEqual(
            [node["type"] for node in client["nodes"]],
            ["UdpListener", "EncryptionClient", "UdpConnector"],
        )
        self.assertEqual(
            [node["type"] for node in server["nodes"]],
            ["UdpListener", "EncryptionServer", "UdpConnector"],
        )
        self.assertEqual(
            client["nodes"][1]["settings"],
            server["nodes"][1]["settings"],
        )
        self.assertEqual(client["nodes"][0]["settings"]["port"], 25001)
        self.assertEqual(client["nodes"][2]["settings"]["port"], 25002)
        self.assertEqual(server["nodes"][0]["settings"]["port"], 25002)
        self.assertEqual(server["nodes"][2]["settings"]["port"], 5353)
        self.assertNotIn("packet-mode", client["nodes"][1]["settings"])
        self.assertNotIn("packet-mode", server["nodes"][1]["settings"])
        self.assertEqual(client["nodes"][1]["settings"]["algorithm"], "chacha20-poly1305")
        self.assertEqual(client["nodes"][1]["settings"]["max-frame-size"], 16356)
        self.assertTrue(result["runtime_validation_required"])

    def test_both_udp_listener_bind_addresses_are_explicit_and_preserved(self) -> None:
        request = dict(
            self.request,
            client_listen_address="192.0.2.10",
            server_listen_address="192.0.2.20",
        )
        result = self.build(request)
        self.assertTrue(result["ok"])
        client = result["configs"]["client"]["config"]
        server = result["configs"]["server"]["config"]
        self.assertEqual(client["nodes"][0]["settings"]["address"], "192.0.2.10")
        self.assertEqual(server["nodes"][0]["settings"]["address"], "192.0.2.20")

    def test_ipv6_listener_bind_addresses_are_supported(self) -> None:
        request = dict(
            self.request,
            client_listen_address="::",
            server_listen_address="2001:db8::20",
            server_address="2001:db8::30",
            destination_address="2001:db8::40",
        )
        result = self.build(request)
        self.assertTrue(result["ok"])
        self.assertEqual(
            result["configs"]["client"]["config"]["nodes"][0]["settings"]["address"],
            "::",
        )

    def test_listener_ports_are_unprivileged_and_destination_port_is_not(self) -> None:
        for field in ("local_port", "server_port"):
            with self.subTest(field=field):
                request = dict(self.request)
                request[field] = 443
                result = self.build(request)
                self.assertFalse(result["ok"])
                self.assertIsNone(result["configs"])
                self.assertIn("invalid_port", {item["code"] for item in result["errors"]})

        request = dict(self.request, destination_port=53)
        self.assertTrue(self.build(request)["ok"])

    def test_rejects_wildcard_connector_destinations(self) -> None:
        for field in ("server_address", "destination_address"):
            for value in ("0.0.0.0", "::", "::ffff:0.0.0.0"):
                with self.subTest(field=field, value=value):
                    result = self.build(dict(self.request, **{field: value}))
                    self.assertFalse(result["ok"])
                    self.assertIsNone(result["configs"])
                    self.assertIn(
                        "wildcard_destination",
                        {item["code"] for item in result["errors"]},
                    )

    def test_rejects_invalid_addresses_ports_and_unknown_fields_without_partial_pair(self) -> None:
        cases = (
            ("client_listen_address", "listener.example"),
            ("server_listen_address", "0.0.0.0/0"),
            ("server_address", "udp://example.test"),
            ("destination_address", "host name"),
            ("local_port", 0),
            ("local_port", True),
            ("server_port", 65536),
            ("destination_port", 65536),
            ("extra_node", "UdpListener"),
        )
        for field, value in cases:
            with self.subTest(field=field, value=value):
                result = self.build(dict(self.request, **{field: value}))
                self.assertFalse(result["ok"])
                self.assertIsNone(result["configs"])
                self.assertTrue(result["errors"])

    def test_secret_generation_is_bounded_and_fail_closed(self) -> None:
        result = self.build()
        settings = result["configs"]["client"]["config"]["nodes"][1]["settings"]
        self.assertEqual(len(settings["password"].encode("utf-8")), 32)
        self.assertEqual(len(settings["salt"].encode("utf-8")), 32)

        too_long = build_udp_encrypted_forward(
            self.request,
            password_factory=lambda _: "x" * 33,
            salt_factory=self.salt_factory,
        )
        self.assertFalse(too_long["ok"])
        self.assertIsNone(too_long["configs"])
        self.assertEqual(too_long["errors"][0]["code"], "secret_generation_failed")

        failed = build_udp_encrypted_forward(
            self.request,
            password_factory=lambda _: (_ for _ in ()).throw(OSError("entropy unavailable")),
            salt_factory=self.salt_factory,
        )
        self.assertFalse(failed["ok"])
        self.assertIsNone(failed["configs"])
        self.assertEqual(failed["errors"][0]["code"], "secret_generation_failed")

    def test_pair_validator_accepts_only_the_exact_canonical_pair(self) -> None:
        built = self.build()
        pair = {
            "client": built["configs"]["client"]["config"],
            "server": built["configs"]["server"]["config"],
        }
        self.assertTrue(validate_udp_encrypted_forward_pair(pair))
        self.assertTrue(validate_recipe_pair(RECIPE_ID, pair))

        changed = copy.deepcopy(pair)
        changed["server"]["nodes"][0]["settings"]["port"] += 1
        self.assertFalse(validate_udp_encrypted_forward_pair(changed))
        self.assertFalse(validate_recipe_pair(RECIPE_ID, changed))

        changed = copy.deepcopy(pair)
        changed["client"]["nodes"][1]["settings"]["packet-mode"] = True
        self.assertFalse(validate_udp_encrypted_forward_pair(changed))

        changed = copy.deepcopy(pair)
        changed["server"]["nodes"][0]["type"] = "TcpListener"
        self.assertFalse(validate_udp_encrypted_forward_pair(changed))

    def test_core_runtime_applies_the_canonical_udp_pair(self) -> None:
        built = self.build()
        configs = {
            side: built["configs"][side]["config"]
            for side in ("client", "server")
        }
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

        with tempfile.TemporaryDirectory() as directory:
            runtime = CoreRuntime(
                runtime_dir=directory,
                control_runner=control,
                wait_timeout=0.1,
                poll_interval=0.001,
            )
            applied = runtime.apply_pair(
                configs,
                local_role="client",
                recipe_id=RECIPE_ID,
            )
            self.assertEqual(applied["local_role"], "client")
            self.assertEqual(applied["peer_package"]["recipe"], {
                "id": RECIPE_ID,
                "version": RECIPE_VERSION,
            })
            self.assertTrue(applied["status"]["configured"])
            self.assertEqual(applied["status"]["runtime_state"], "active")

    def test_recipe_is_allowlisted_for_the_udp_goal_and_pinned_core(self) -> None:
        self.assertEqual(resolve_goal(GOAL_ID), (RECIPE_ID,))
        result = build_recipe(RECIPE_ID, self.request)
        self.assertTrue(result["ok"])
        self.assertEqual(
            result["validation"]["official_source_review"]["core_version"],
            CORE_SOURCE_VERSION,
        )
        self.assertEqual(
            result["validation"]["official_source_review"]["core_commit"],
            CORE_SOURCE_COMMIT,
        )
        self.assertEqual(CORE_SOURCE_VERSION, "1.6.4")
        self.assertEqual(len(CORE_SOURCE_COMMIT), 40)


if __name__ == "__main__":
    unittest.main()
