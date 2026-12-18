from __future__ import annotations

import json
import unittest

from waterwall_manager2.diagnostics import DiagnosticStore, EVENTS


class DiagnosticStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = DiagnosticStore(max_events=5)

    def test_only_registered_event_codes_are_accepted(self) -> None:
        with self.assertRaises(ValueError):
            self.store.record("USER_SUPPLIED_EVENT")

    def test_event_uses_static_message_and_does_not_store_exception_text(self) -> None:
        secret_marker = "TOP-SECRET-DO-NOT-LOG"
        event = self.store.record(
            "RECIPE_BUILD_FAILED",
            recipe_id="tcp.encrypted-forward",
            stage="generate-pair",
            error_code="secret_generation_failed",
            exception=RuntimeError(secret_marker),
        )
        self.assertEqual(event["message"], EVENTS["RECIPE_BUILD_FAILED"][2])
        self.assertEqual(event["exception_type"], "RuntimeError")
        self.assertNotIn(secret_marker, json.dumps(event))
        self.assertNotIn("exception_message", event)

    def test_udp_recipe_id_is_allowed_in_diagnostic_metadata(self) -> None:
        event = self.store.record(
            "RECIPE_BUILD_SUCCEEDED",
            recipe_id="udp.encrypted-forward",
            stage="generate-pair",
        )
        self.assertEqual(event["recipe_id"], "udp.encrypted-forward")

    def test_dynamic_identifiers_are_bounded_and_validated(self) -> None:
        with self.assertRaises(ValueError):
            self.store.record("RECIPE_BUILD_FAILED", recipe_id="../../secrets")
        with self.assertRaises(ValueError):
            self.store.record("RECIPE_BUILD_FAILED", request_id="Bearer abc123")
        with self.assertRaises(ValueError):
            self.store.record("RECIPE_BUILD_FAILED", stage="password=hunter2")
        with self.assertRaises(ValueError):
            self.store.record("RECIPE_BUILD_FAILED", recipe_id="192.0.2.10")
        with self.assertRaises(ValueError):
            self.store.record("RECIPE_BUILD_FAILED", error_code="203.0.113.7")

    def test_level_filter_and_newest_first_order(self) -> None:
        self.store.record("APP_STARTED")
        self.store.record("RECIPE_BUILD_REJECTED", recipe_id="tcp.encrypted-forward")
        self.store.record("RECIPE_BUILD_FAILED", recipe_id="tcp.encrypted-forward")
        errors = self.store.list_events(level="ERROR")
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["event_code"], "RECIPE_BUILD_FAILED")
        newest = self.store.list_events(limit=3)
        self.assertEqual(
            [event["event_code"] for event in newest],
            ["RECIPE_BUILD_FAILED", "RECIPE_BUILD_REJECTED", "APP_STARTED"],
        )

    def test_store_is_bounded_and_limit_is_respected(self) -> None:
        store = DiagnosticStore(max_events=2)
        store.record("APP_STARTED")
        store.record("RECIPE_BUILD_STARTED")
        store.record("RECIPE_BUILD_SUCCEEDED")
        self.assertEqual(len(store.list_events(limit=2)), 2)
        self.assertEqual(store.list_events(limit=2)[-1]["event_code"], "RECIPE_BUILD_STARTED")
        with self.assertRaises(ValueError):
            store.list_events(limit=501)

    def test_export_explicitly_excludes_raw_sensitive_payloads(self) -> None:
        self.store.record("RECIPE_BUILD_FAILED", exception=RuntimeError("private-key=abc"))
        bundle = self.store.export_bundle()
        serialized = json.dumps(bundle)
        self.assertEqual(bundle["application"], "WaterWall Manager 2")
        self.assertFalse(bundle["privacy"]["includes_raw_configuration"])
        self.assertFalse(bundle["privacy"]["includes_credentials_or_private_keys"])
        self.assertFalse(bundle["privacy"]["includes_server_addresses"])
        self.assertNotIn("private-key=abc", serialized)
        event = bundle["events"][0]
        self.assertNotIn("exception_message", event)
        self.assertNotIn("exception message text", serialized)

    def test_clear_removes_all_in_memory_events(self) -> None:
        self.store.record("APP_STARTED")
        self.store.record("UNEXPECTED_ERROR", exception=RuntimeError("do not expose this"))
        self.assertEqual(self.store.clear(), 2)
        self.assertEqual(self.store.list_events(), [])


if __name__ == "__main__":
    unittest.main()
