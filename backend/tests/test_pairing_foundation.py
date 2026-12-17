from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import stat
import tempfile
import threading
import unittest
from pathlib import Path

from waterwall_manager2.pairing import (
    DEFAULT_INVITATION_TTL_SECONDS,
    PairingFoundationError,
    consume_pairing_invitation,
    create_pairing_invitation,
    decode_pairing_invitation_code,
    load_pending_pairing_credentials,
)

BASE_PATH = "/" + "P" * 40
PANEL_PORT = 19443
NOW = 1_800_000_000


class PairingFoundationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.state = Path(self.temp.name) / "state"
        self.state.mkdir(mode=0o700)
        self.state.chmod(0o700)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def create_invite(self, **overrides):
        args = {
            "advertised_host": "panel.example.test",
            "panel_port": PANEL_PORT,
            "panel_base_path": BASE_PATH,
            "remote_role": "server",
            "ttl_seconds": DEFAULT_INVITATION_TTL_SECONDS,
            "now_epoch": NOW,
        }
        args.update(overrides)
        return create_pairing_invitation(self.state, **args)

    def test_signed_invitation_roundtrip_and_persistent_local_identity(self) -> None:
        invite = self.create_invite()
        decoded = decode_pairing_invitation_code(invite.code, now_epoch=NOW)
        self.assertEqual(decoded.invitation["manager_id"], invite.manager_id)
        self.assertEqual(decoded.invitation["remote_role"], "server")
        self.assertEqual(decoded.invitation["endpoint"]["host"], "panel.example.test")
        self.assertEqual(decoded.fingerprint, invite.fingerprint)
        self.assertEqual(
            decoded.psk,
            load_pending_pairing_credentials(
                self.state, invite.invitation_id, now_epoch=NOW
            ).psk,
        )

        second = self.create_invite()
        self.assertEqual(second.manager_id, invite.manager_id)
        identity_dir = self.state / "pairing"
        self.assertEqual(stat.S_IMODE(identity_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((identity_dir / "manager-id").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((identity_dir / "manager-identity.pem").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((identity_dir / "invitations.sqlite3").stat().st_mode), 0o600)

    def test_invitation_code_has_no_private_key_and_database_stores_only_token_hash(self) -> None:
        invite = self.create_invite()
        decoded = decode_pairing_invitation_code(invite.code, now_epoch=NOW)
        self.assertNotIn("PRIVATE KEY", invite.code)
        self.assertNotIn("-----BEGIN", invite.code)
        encoded = invite.code.split(".", 1)[1]
        code_document = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        token_text = code_document["invitation"]["token"]
        token = base64.urlsafe_b64decode(token_text + "=" * (-len(token_text) % 4))
        self.assertNotIn("token", decoded.invitation)
        self.assertNotIn(decoded.psk.hex(), repr(decoded))
        self.assertNotIn(invite.code, repr(invite))
        with sqlite3.connect(self.state / "pairing" / "invitations.sqlite3") as connection:
            row = connection.execute(
                "SELECT token_sha256, psk FROM pairing_invitations WHERE invitation_id = ?",
                (invite.invitation_id,),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], hashlib.sha256(token).hexdigest())
        self.assertNotIn(token, (self.state / "pairing" / "invitations.sqlite3").read_bytes())

    def test_invitation_is_bound_to_endpoint_role_and_identity_signature(self) -> None:
        invite = self.create_invite()
        prefix, encoded = invite.code.split(".", 1)
        raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        document = json.loads(raw)
        document["invitation"]["remote_role"] = "client"
        tampered = prefix + "." + base64.urlsafe_b64encode(
            json.dumps(document, separators=(",", ":")).encode("utf-8")
        ).decode("ascii").rstrip("=")
        with self.assertRaises(PairingFoundationError):
            decode_pairing_invitation_code(tampered, now_epoch=NOW)

        document = json.loads(raw)
        document["invitation"]["endpoint"]["host"] = "different.example.test"
        tampered_endpoint = prefix + "." + base64.urlsafe_b64encode(
            json.dumps(document, separators=(",", ":")).encode("utf-8")
        ).decode("ascii").rstrip("=")
        with self.assertRaises(PairingFoundationError):
            decode_pairing_invitation_code(tampered_endpoint, now_epoch=NOW)

    def test_expired_invitation_is_rejected(self) -> None:
        invite = self.create_invite(ttl_seconds=60)
        with self.assertRaisesRegex(PairingFoundationError, "expired"):
            decode_pairing_invitation_code(invite.code, now_epoch=NOW + 60)
        with self.assertRaises(PairingFoundationError):
            load_pending_pairing_credentials(self.state, invite.invitation_id, now_epoch=NOW + 60)

    def test_consumption_is_one_time_and_atomic(self) -> None:
        invite = self.create_invite()
        first = consume_pairing_invitation(self.state, invite.invitation_id, now_epoch=NOW + 1)
        self.assertEqual(first.remote_role, "server")
        with self.assertRaises(PairingFoundationError):
            load_pending_pairing_credentials(self.state, invite.invitation_id, now_epoch=NOW + 1)
        with self.assertRaises(PairingFoundationError):
            consume_pairing_invitation(self.state, invite.invitation_id, now_epoch=NOW + 1)

    def test_only_one_concurrent_consumer_can_consume_invitation(self) -> None:
        invite = self.create_invite()
        outcomes: list[str] = []
        barrier = threading.Barrier(2)

        def consume() -> None:
            barrier.wait(timeout=3)
            try:
                consume_pairing_invitation(self.state, invite.invitation_id, now_epoch=NOW + 1)
                outcomes.append("success")
            except PairingFoundationError:
                outcomes.append("rejected")

        threads = [threading.Thread(target=consume) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)
        self.assertCountEqual(outcomes, ["success", "rejected"])

    def test_invalid_endpoint_role_port_and_ttl_are_rejected(self) -> None:
        invalid_cases = [
            {"advertised_host": "0.0.0.0"},
            {"advertised_host": "::"},
            {"advertised_host": "host/path"},
            {"panel_port": 80},
            {"panel_port": 65536},
            {"remote_role": "root"},
            {"ttl_seconds": 29},
            {"ttl_seconds": 601},
        ]
        for case in invalid_cases:
            with self.subTest(case=case):
                with self.assertRaises(PairingFoundationError):
                    self.create_invite(**case)

    def test_code_rejects_bad_prefix_duplicate_json_and_unknown_fields(self) -> None:
        invite = self.create_invite()
        with self.assertRaises(PairingFoundationError):
            decode_pairing_invitation_code("not-a-code", now_epoch=NOW)

        duplicate = b'{"invitation":{},"invitation":{},"signature":"AA"}'
        malformed = "WWM2." + base64.urlsafe_b64encode(duplicate).decode("ascii").rstrip("=")
        with self.assertRaises(PairingFoundationError):
            decode_pairing_invitation_code(malformed, now_epoch=NOW)

        decoded = decode_pairing_invitation_code(invite.code, now_epoch=NOW)
        invitation = dict(decoded["invitation"])
        invitation["unexpected"] = True
        document = {"invitation": invitation, "signature": "A" * 86}
        raw = json.dumps(document, separators=(",", ":")).encode()
        unknown = "WWM2." + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        with self.assertRaises(PairingFoundationError):
            decode_pairing_invitation_code(unknown, now_epoch=NOW)

    def test_invalid_or_insecure_private_state_paths_fail_closed(self) -> None:
        bad_state = Path(self.temp.name) / "bad-state"
        bad_state.mkdir(mode=0o755)
        bad_state.chmod(0o755)
        with self.assertRaises(PairingFoundationError):
            create_pairing_invitation(
                bad_state,
                advertised_host="panel.example.test",
                panel_port=PANEL_PORT,
                panel_base_path=BASE_PATH,
                remote_role="client",
                now_epoch=NOW,
            )

        symlink_state = Path(self.temp.name) / "state-link"
        symlink_state.symlink_to(self.state, target_is_directory=True)
        with self.assertRaises(PairingFoundationError):
            create_pairing_invitation(
                symlink_state,
                advertised_host="panel.example.test",
                panel_port=PANEL_PORT,
                panel_base_path=BASE_PATH,
                remote_role="client",
                now_epoch=NOW,
            )


if __name__ == "__main__":
    unittest.main()
