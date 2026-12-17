from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from waterwall_manager2.api import app
from waterwall_manager2.pairing import (
    PairingFoundationError,
    create_pairing_invitation,
    decode_pairing_invitation_code,
    forget_pairing_peer,
    _canonical_json,
    get_pairing_peers,
    load_pending_pairing_credentials,
    get_pairing_identity,
    register_pairing_peer,
)
from waterwall_manager2.pairing_transport import (
    NOISE_PREFACE,
    NOISE_SUBPROTOCOL,
    PairingTransportError,
    _build_noise_connection,
    _create_signed_request,
    _decode_json,
    _verify_signed_response,
    serve_pairing_session,
)


BASE_PATH = "/" + "P" * 40


class PairingNoiseExchangeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.inviter_state = self.root / "inviter"
        self.joiner_state = self.root / "joiner"
        self.inviter_state.mkdir(mode=0o700)
        self.joiner_state.mkdir(mode=0o700)
        self.inviter_state.chmod(0o700)
        self.joiner_state.chmod(0o700)
        self.invitation = create_pairing_invitation(
            self.inviter_state,
            advertised_host="panel.example.test",
            panel_port=19443,
            panel_base_path=BASE_PATH,
            remote_role="server",
        )
        self.decoded = decode_pairing_invitation_code(self.invitation.code)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def exchange(self, *, wrong_psk: bool = False, tamper_request: bool = False):
        async def run_exchange():
            incoming: asyncio.Queue[bytes] = asyncio.Queue()
            outgoing: asyncio.Queue[bytes] = asyncio.Queue()

            async def server_receive() -> bytes:
                return await incoming.get()

            async def server_send(data: bytes) -> None:
                await outgoing.put(data)

            server_task = asyncio.create_task(
                serve_pairing_session(
                    self.inviter_state,
                    self.decoded.invitation_id_raw,
                    receive_frame=server_receive,
                    send_frame=server_send,
                )
            )
            psk = (b"\xA5" * 32) if wrong_psk else self.decoded.psk
            noise = _build_noise_connection(
                initiator=True,
                psk=psk,
                inviter_manager_id=self.invitation.manager_id,
                invitation_id=self.decoded.invitation_id_raw,
            )
            await incoming.put(bytes(noise.write_message()))
            if wrong_psk:
                with self.assertRaises(PairingTransportError):
                    await asyncio.wait_for(server_task, timeout=3)
                return None

            second_message = await asyncio.wait_for(outgoing.get(), timeout=3)
            noise.read_message(second_message)
            self.assertTrue(noise.handshake_finished)

            request = _create_signed_request(
                self.joiner_state,
                self.decoded.invitation,
            )
            if tamper_request:
                request["request"]["assigned_role"] = "client"
            await incoming.put(noise.encrypt(_canonical_json(request)))
            if tamper_request:
                with self.assertRaises(PairingTransportError):
                    await asyncio.wait_for(server_task, timeout=3)
                return None

            encrypted_response = await asyncio.wait_for(outgoing.get(), timeout=3)
            response = _decode_json(noise.decrypt(encrypted_response))
            peer_result = await asyncio.wait_for(server_task, timeout=3)
            verified = _verify_signed_response(
                response,
                decoded=self.decoded,
                request=request["request"],
            )
            client_peer = register_pairing_peer(
                self.joiner_state,
                manager_id=verified["manager_id"],
                public_key=verified["public_key"],
                fingerprint=verified["fingerprint"],
                local_role=verified["peer_role"],
                peer_role=verified["local_role"],
                invitation_id=verified["invitation_id"],
                paired_at=verified["accepted_at"],
            )
            return peer_result, client_peer, verified

        return asyncio.run(run_exchange())

    def test_noise_exchange_registers_the_opposite_verified_peer_on_both_managers(self) -> None:
        server_peer, client_peer, response = self.exchange()
        inviter_identity = get_pairing_identity(self.inviter_state)
        joiner_identity = get_pairing_identity(self.joiner_state)
        # Each local database stores the other installation's identity.
        self.assertEqual(server_peer.manager_id, joiner_identity.manager_id)
        self.assertEqual(server_peer.public_key, joiner_identity.public_key)
        self.assertEqual(server_peer.fingerprint, joiner_identity.fingerprint)
        self.assertEqual(client_peer.manager_id, inviter_identity.manager_id)
        self.assertEqual(client_peer.public_key, inviter_identity.public_key)
        self.assertEqual(client_peer.fingerprint, inviter_identity.fingerprint)
        self.assertEqual(inviter_identity.manager_id, self.decoded.invitation["manager_id"])
        self.assertEqual(server_peer.local_role, "client")
        self.assertEqual(server_peer.peer_role, "server")
        self.assertEqual(client_peer.local_role, "server")
        self.assertEqual(client_peer.peer_role, "client")
        self.assertEqual(response["fingerprint"], self.invitation.fingerprint)
        self.assertEqual(len(get_pairing_peers(self.inviter_state)), 1)
        self.assertEqual(len(get_pairing_peers(self.joiner_state)), 1)
        with self.assertRaises(PairingFoundationError):
            load_pending_pairing_credentials(
                self.inviter_state, self.invitation.invitation_id
            )

    def test_wrong_psk_does_not_consume_invitation_or_register_peer(self) -> None:
        self.exchange(wrong_psk=True)
        self.assertEqual(len(get_pairing_peers(self.inviter_state)), 0)
        load_pending_pairing_credentials(
            self.inviter_state, self.invitation.invitation_id
        )

    def test_tampered_signed_request_does_not_consume_invitation(self) -> None:
        self.exchange(tamper_request=True)
        self.assertEqual(len(get_pairing_peers(self.inviter_state)), 0)
        load_pending_pairing_credentials(
            self.inviter_state, self.invitation.invitation_id
        )


class PairingWebSocketApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.state = Path(self.temp.name) / "state"
        self.state.mkdir(mode=0o700)
        self.state.chmod(0o700)
        self.env = patch.dict(
            os.environ,
            {
                "WATERWALL_MANAGER2_DEV_MODE": "1",
                "WATERWALL_MANAGER2_BASE_PATH": BASE_PATH,
                "WATERWALL_MANAGER2_STATE_DIR": str(self.state),
                "WATERWALL_MANAGER2_PORT": "19443",
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.temp.cleanup)
        self.client = TestClient(
            app,
            base_url="http://127.0.0.1:19443",
            client=("127.0.0.1", 43123),
        )

    def test_websocket_route_only_accepts_the_exact_private_pairing_path(self) -> None:
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(
                BASE_PATH + "/api/not-pairing",
                subprotocols=[NOISE_SUBPROTOCOL],
            ):
                self.fail("An unrelated WebSocket path must not be accepted.")

    def test_websocket_route_requires_the_pairing_subprotocol(self) -> None:
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(
                BASE_PATH + "/api/pairing/transport",
                subprotocols=[],
            ):
                self.fail("The pairing route must reject a missing subprotocol.")

    def test_websocket_route_completes_one_noise_exchange(self) -> None:
        invitation = create_pairing_invitation(
            self.state,
            advertised_host="127.0.0.1",
            panel_port=19443,
            panel_base_path=BASE_PATH,
            remote_role="server",
        )
        decoded = decode_pairing_invitation_code(invitation.code)
        joiner_temp = tempfile.TemporaryDirectory()
        self.addCleanup(joiner_temp.cleanup)
        joiner_state = Path(joiner_temp.name) / "state"
        joiner_state.mkdir(mode=0o700)
        joiner_state.chmod(0o700)
        request = _create_signed_request(joiner_state, decoded.invitation)
        noise = _build_noise_connection(
            initiator=True,
            psk=decoded.psk,
            inviter_manager_id=invitation.manager_id,
            invitation_id=decoded.invitation_id_raw,
        )

        with self.client.websocket_connect(
            BASE_PATH + "/api/pairing/transport",
            subprotocols=[NOISE_SUBPROTOCOL],
        ) as websocket:
            websocket.send_bytes(NOISE_PREFACE + decoded.invitation_id_raw)
            websocket.send_bytes(bytes(noise.write_message()))
            second_message = websocket.receive_bytes()
            noise.read_message(second_message)
            self.assertTrue(noise.handshake_finished)
            websocket.send_bytes(noise.encrypt(_canonical_json(request)))
            encrypted_response = websocket.receive_bytes()
            response = _decode_json(noise.decrypt(encrypted_response))

        verified = _verify_signed_response(
            response,
            decoded=decoded,
            request=request["request"],
        )
        self.assertEqual(verified["manager_id"], invitation.manager_id)
        self.assertEqual(len(get_pairing_peers(self.state)), 1)




class PairingHttpApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.state = Path(self.temp.name) / "state"
        self.state.mkdir(mode=0o700)
        self.state.chmod(0o700)
        self.env = patch.dict(
            os.environ,
            {
                "WATERWALL_MANAGER2_DEV_MODE": "1",
                "WATERWALL_MANAGER2_BASE_PATH": BASE_PATH,
                "WATERWALL_MANAGER2_STATE_DIR": str(self.state),
                "WATERWALL_MANAGER2_PORT": "19443",
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.temp.cleanup)
        self.client = TestClient(
            app,
            base_url="http://127.0.0.1:19443",
            client=("127.0.0.1", 43123),
        )

    def create_invite(self) -> dict:
        response = self.client.post(
            BASE_PATH + "/api/pairing/invitations",
            json={"advertised_host": "127.0.0.1", "remote_role": "server"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["ok"])
        return response.json()

    def test_create_invitation_uses_selected_panel_port_and_public_metadata(self) -> None:
        payload = self.create_invite()
        self.assertTrue(payload["code"].startswith("WWM2."))
        self.assertEqual(payload["endpoint"]["host"], "127.0.0.1")
        self.assertEqual(payload["endpoint"]["port"], 19443)
        self.assertEqual(payload["remote_role"], "server")
        self.assertTrue(payload["fingerprint"].startswith("sha256:"))
        self.assertNotIn("private_key", payload)
        self.assertNotIn("psk", payload)

    def test_preview_validates_signature_and_does_not_return_code_or_secret(self) -> None:
        invite = self.create_invite()
        response = self.client.post(
            BASE_PATH + "/api/pairing/preview",
            json={"code": invite["code"]},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["fingerprint"], invite["fingerprint"])
        self.assertEqual(payload["manager_id"], invite["manager_id"])
        self.assertNotIn("code", payload)
        self.assertNotIn("token", response.text)
        self.assertNotIn("psk", response.text)

    def test_bad_address_and_role_are_rejected(self) -> None:
        bad_host = self.client.post(
            BASE_PATH + "/api/pairing/invitations",
            json={"advertised_host": "0.0.0.0", "remote_role": "server"},
        )
        self.assertEqual(bad_host.status_code, 400)
        bad_role = self.client.post(
            BASE_PATH + "/api/pairing/invitations",
            json={"advertised_host": "127.0.0.1", "remote_role": "root"},
        )
        self.assertEqual(bad_role.status_code, 400)

    def test_wrong_fingerprint_confirmation_does_not_start_network_exchange(self) -> None:
        invite = self.create_invite()
        response = self.client.post(
            BASE_PATH + "/api/pairing/connect",
            json={
                "code": invite["code"],
                "expected_fingerprint": "sha256:" + "0" * 64,
            },
        )
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("peer", response.json())

    def test_forget_endpoint_removes_only_the_local_peer_record(self) -> None:
        invitation = create_pairing_invitation(
            self.state,
            advertised_host="127.0.0.1",
            panel_port=19443,
            panel_base_path=BASE_PATH,
            remote_role="client",
        )
        decoded = decode_pairing_invitation_code(invitation.code)
        remote_state = Path(self.temp.name) / "remote-state"
        remote_state.mkdir(mode=0o700)
        remote_state.chmod(0o700)
        remote_identity = get_pairing_identity(remote_state)
        local_identity = get_pairing_identity(self.state)
        register_pairing_peer(
            self.state,
            manager_id=remote_identity.manager_id,
            public_key=remote_identity.public_key,
            fingerprint=remote_identity.fingerprint,
            local_role="server",
            peer_role="client",
            invitation_id=invitation.invitation_id,
        )
        register_pairing_peer(
            remote_state,
            manager_id=local_identity.manager_id,
            public_key=local_identity.public_key,
            fingerprint=local_identity.fingerprint,
            local_role="client",
            peer_role="server",
            invitation_id=invitation.invitation_id,
        )

        response = self.client.delete(
            BASE_PATH + f"/api/pairing/peers/{remote_identity.manager_id}"
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(self.client.get(BASE_PATH + "/api/pairing/peers").json(), {"peers": []})
        self.assertEqual(len(get_pairing_peers(remote_state)), 1)
        repeated = self.client.delete(
            BASE_PATH + f"/api/pairing/peers/{remote_identity.manager_id}"
        )
        self.assertEqual(repeated.status_code, 404)

    def test_forget_rejects_noncanonical_manager_identity(self) -> None:
        with self.assertRaises(PairingFoundationError):
            forget_pairing_peer(self.state, "../outside")

    def test_pairing_peer_list_exposes_only_public_identities(self) -> None:
        response = self.client.get(BASE_PATH + "/api/pairing/peers")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"peers": []})


if __name__ == "__main__":
    unittest.main()
