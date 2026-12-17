"""Invitation-bound Noise transport for pairing two Manager 2 installations.

The WebSocket channel is deliberately limited to one signed identity exchange.
It has no Core, shell, filesystem-path, firewall, or service-control operations.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from noise.connection import NoiseConnection
from noise.exceptions import (
    NoiseHandshakeError,
    NoiseInvalidMessage,
    NoiseMaxNonceError,
    NoisePSKError,
    NoiseValidationError,
    NoiseValueError,
)
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from waterwall_manager2.pairing import (
    DecodedPairingInvitation,
    PairingFoundationError,
    PairingPeer,
    PairingRegistry,
    _canonical_json,
    _decode_json,
    _decode_urlsafe,
    _encode_urlsafe,
    _ensure_identity,
    _validate_role,
    get_pairing_identity,
    load_pending_pairing_credentials,
    register_pairing_peer,
)

NOISE_PREFACE = b"WWM2"
NOISE_SUBPROTOCOL = "wwm-noise-v1"
NOISE_PROTOCOL = b"Noise_NNpsk0_25519_ChaChaPoly_BLAKE2s"
NOISE_PROLOGUE = b"WaterWall Manager 2 Pairing Noise v1\x00"
INVITATION_ID_BYTES = 32
MAX_NOISE_MESSAGE_BYTES = 64 * 1024
MAX_NOISE_PAYLOAD_BYTES = 48 * 1024
PAIRING_TIMEOUT_SECONDS = 12.0
_REQUEST_FORMAT = "waterwall-manager2-pairing-request"
_RESPONSE_FORMAT = "waterwall-manager2-pairing-response"
_REQUEST_DOMAIN = b"WaterWall Manager 2 pairing request v1\x00"
_RESPONSE_DOMAIN = b"WaterWall Manager 2 pairing response v1\x00"

ReceiveFrame = Callable[[], Awaitable[bytes]]
SendFrame = Callable[[bytes], Awaitable[None]]


class PairingTransportError(ValueError):
    """Safe error raised by the invitation-bound pairing transport."""


def _build_noise_connection(
    *,
    initiator: bool,
    psk: bytes,
    inviter_manager_id: str,
    invitation_id: bytes,
) -> NoiseConnection:
    if len(psk) != 32 or len(invitation_id) != INVITATION_ID_BYTES:
        raise PairingTransportError("The invitation proof material is invalid.")
    connection = NoiseConnection.from_name(NOISE_PROTOCOL)
    connection.set_psks(psk=psk)
    connection.set_prologue(
        NOISE_PROLOGUE
        + inviter_manager_id.encode("ascii")
        + b"\x00"
        + invitation_id
    )
    if initiator:
        connection.set_as_initiator()
    else:
        connection.set_as_responder()
    connection.start_handshake()
    return connection


def _opposite_role(role: str) -> str:
    if role == "client":
        return "server"
    if role == "server":
        return "client"
    raise PairingTransportError("The invited endpoint role is invalid.")


def _create_signed_request(
    state_directory: str | Path,
    invitation: dict[str, Any],
) -> dict[str, Any]:
    identity, private_key, _directory = _ensure_identity(state_directory)
    invitation_id = invitation.get("invitation_id")
    inviter_manager_id = invitation.get("manager_id")
    joiner_role = _validate_role(invitation.get("remote_role"))
    if not isinstance(invitation_id, str) or not isinstance(inviter_manager_id, str):
        raise PairingTransportError("The invitation identity metadata is invalid.")
    if identity.manager_id == inviter_manager_id:
        raise PairingTransportError("A Manager cannot pair with itself.")

    request = {
        "format": _REQUEST_FORMAT,
        "version": 1,
        "invitation_id": invitation_id,
        "inviter_manager_id": inviter_manager_id,
        "manager_id": identity.manager_id,
        "public_key": identity.public_key,
        "fingerprint": identity.fingerprint,
        "assigned_role": joiner_role,
        "exchange_id": str(uuid.uuid4()),
        "issued_at": int(time.time()),
    }
    signature = _encode_urlsafe(
        private_key.sign(_REQUEST_DOMAIN + _canonical_json(request))
    )
    return {"request": request, "signature": signature}


def _verify_signed_request(
    value: object,
    *,
    local_manager_id: str,
    invitation_id: str,
    remote_role: str,
    now_epoch: int | None = None,
) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"request", "signature"}:
        raise PairingTransportError("The encrypted pairing request has an invalid structure.")
    request = value.get("request")
    if not isinstance(request, dict):
        raise PairingTransportError("The encrypted pairing request is invalid.")
    expected_fields = {
        "format",
        "version",
        "invitation_id",
        "inviter_manager_id",
        "manager_id",
        "public_key",
        "fingerprint",
        "assigned_role",
        "exchange_id",
        "issued_at",
    }
    if set(request) != expected_fields:
        raise PairingTransportError("The encrypted pairing request has unsupported fields.")
    if request.get("format") != _REQUEST_FORMAT or type(request.get("version")) is not int or request.get("version") != 1:
        raise PairingTransportError("The encrypted pairing request version is unsupported.")
    if request.get("invitation_id") != invitation_id:
        raise PairingTransportError("The pairing request belongs to another invitation.")
    if request.get("inviter_manager_id") != local_manager_id:
        raise PairingTransportError("The pairing request targets another Manager identity.")
    manager_id = request.get("manager_id")
    if not isinstance(manager_id, str) or manager_id == local_manager_id:
        raise PairingTransportError("The remote Manager identity is invalid.")
    try:
        if str(uuid.UUID(manager_id)) != manager_id:
            raise ValueError
        exchange_id = request.get("exchange_id")
        if not isinstance(exchange_id, str) or str(uuid.UUID(exchange_id)) != exchange_id:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise PairingTransportError("The pairing request identity metadata is invalid.") from None
    assigned_role = _validate_role(request.get("assigned_role"))
    if assigned_role != remote_role:
        raise PairingTransportError("The pairing request has the wrong endpoint role.")
    issued_at = request.get("issued_at")
    now = int(time.time()) if now_epoch is None else now_epoch
    if (
        isinstance(issued_at, bool)
        or not isinstance(issued_at, int)
        or issued_at < now - 120
        or issued_at > now + 30
    ):
        raise PairingTransportError("The pairing request timestamp is outside the allowed window.")

    public_key = request.get("public_key")
    public_raw = _decode_urlsafe(
        public_key, expected_bytes=32, field="remote Manager public key"
    )
    fingerprint = "sha256:" + hashlib.sha256(public_raw).hexdigest()
    supplied_fingerprint = request.get("fingerprint")
    if not isinstance(supplied_fingerprint, str) or not hmac.compare_digest(
        fingerprint, supplied_fingerprint
    ):
        raise PairingTransportError("The remote Manager fingerprint is invalid.")
    signature = _decode_urlsafe(
        value.get("signature"), expected_bytes=64, field="pairing request signature"
    )
    try:
        Ed25519PublicKey.from_public_bytes(public_raw).verify(
            signature,
            _REQUEST_DOMAIN + _canonical_json(request),
        )
    except (InvalidSignature, ValueError):
        raise PairingTransportError("The remote Manager identity proof was rejected.") from None
    return {
        "manager_id": manager_id,
        "public_key": _encode_urlsafe(public_raw),
        "fingerprint": fingerprint,
        "assigned_role": assigned_role,
        "exchange_id": exchange_id,
        "issued_at": issued_at,
    }


def _create_signed_response(
    state_directory: str | Path,
    *,
    invitation_id: str,
    exchange_id: str,
    peer_manager_id: str,
    peer_fingerprint: str,
    peer_role: str,
    now_epoch: int | None = None,
) -> dict[str, Any]:
    identity, private_key, _directory = _ensure_identity(state_directory)
    now = int(time.time()) if now_epoch is None else now_epoch
    local_role = _opposite_role(peer_role)
    response = {
        "format": _RESPONSE_FORMAT,
        "version": 1,
        "invitation_id": invitation_id,
        "exchange_id": exchange_id,
        "manager_id": identity.manager_id,
        "public_key": identity.public_key,
        "fingerprint": identity.fingerprint,
        "peer_manager_id": peer_manager_id,
        "peer_fingerprint": peer_fingerprint,
        "local_role": local_role,
        "peer_role": peer_role,
        "accepted_at": now,
    }
    signature = _encode_urlsafe(
        private_key.sign(_RESPONSE_DOMAIN + _canonical_json(response))
    )
    return {"response": response, "signature": signature}


def _verify_signed_response(
    value: object,
    *,
    decoded: DecodedPairingInvitation,
    request: dict[str, Any],
    now_epoch: int | None = None,
) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"response", "signature"}:
        raise PairingTransportError("The remote Manager returned an invalid pairing response.")
    response = value.get("response")
    if not isinstance(response, dict):
        raise PairingTransportError("The remote Manager returned an invalid pairing response.")
    expected_fields = {
        "format",
        "version",
        "invitation_id",
        "exchange_id",
        "manager_id",
        "public_key",
        "fingerprint",
        "peer_manager_id",
        "peer_fingerprint",
        "local_role",
        "peer_role",
        "accepted_at",
    }
    if set(response) != expected_fields:
        raise PairingTransportError("The remote Manager response has unsupported fields.")
    invitation = decoded.invitation
    if response.get("format") != _RESPONSE_FORMAT or type(response.get("version")) is not int or response.get("version") != 1:
        raise PairingTransportError("The remote Manager response version is unsupported.")
    if (
        response.get("invitation_id") != invitation.get("invitation_id")
        or response.get("exchange_id") != request.get("exchange_id")
        or response.get("manager_id") != invitation.get("manager_id")
        or response.get("peer_manager_id") != request.get("manager_id")
        or response.get("peer_fingerprint") != request.get("fingerprint")
        or response.get("peer_role") != invitation.get("remote_role")
        or response.get("local_role") != _opposite_role(str(invitation.get("remote_role")))
    ):
        raise PairingTransportError("The remote Manager response does not match this invitation.")
    public_raw = _decode_urlsafe(
        invitation.get("manager_public_key"),
        expected_bytes=32,
        field="inviter public key",
    )
    response_public_raw = _decode_urlsafe(
        response.get("public_key"), expected_bytes=32, field="response public key"
    )
    if not hmac.compare_digest(public_raw, response_public_raw):
        raise PairingTransportError("The remote Manager returned a different signing identity.")
    fingerprint = "sha256:" + hashlib.sha256(response_public_raw).hexdigest()
    if (
        not isinstance(response.get("fingerprint"), str)
        or not hmac.compare_digest(fingerprint, response["fingerprint"])
        or not hmac.compare_digest(fingerprint, decoded.fingerprint)
    ):
        raise PairingTransportError("The remote Manager response fingerprint does not match.")
    accepted_at = response.get("accepted_at")
    now = int(time.time()) if now_epoch is None else now_epoch
    if (
        isinstance(accepted_at, bool)
        or not isinstance(accepted_at, int)
        or accepted_at < now - 120
        or accepted_at > now + 30
    ):
        raise PairingTransportError("The remote Manager response timestamp is invalid.")
    signature = _decode_urlsafe(
        value.get("signature"), expected_bytes=64, field="pairing response signature"
    )
    try:
        Ed25519PublicKey.from_public_bytes(public_raw).verify(
            signature,
            _RESPONSE_DOMAIN + _canonical_json(response),
        )
    except (InvalidSignature, ValueError):
        raise PairingTransportError("The remote Manager response signature is invalid.") from None
    return response


async def serve_pairing_session(
    state_directory: str | Path,
    invitation_id: bytes,
    *,
    receive_frame: ReceiveFrame,
    send_frame: SendFrame,
) -> PairingPeer:
    """Authenticate one remote Manager and atomically consume its invitation."""
    if len(invitation_id) != INVITATION_ID_BYTES:
        raise PairingTransportError("The pairing invitation identifier is invalid.")
    invitation_id_text = _encode_urlsafe(invitation_id)
    credentials = load_pending_pairing_credentials(
        state_directory,
        invitation_id_text,
    )
    if credentials.expires_at <= int(time.time()):
        raise PairingTransportError("The pairing invitation has expired.")
    identity = get_pairing_identity(state_directory)
    noise = _build_noise_connection(
        initiator=False,
        psk=credentials.psk,
        inviter_manager_id=credentials.manager_id,
        invitation_id=invitation_id,
    )
    first_message = await asyncio.wait_for(receive_frame(), timeout=PAIRING_TIMEOUT_SECONDS)
    if not first_message or len(first_message) > MAX_NOISE_MESSAGE_BYTES:
        raise PairingTransportError("The Noise handshake message is invalid.")
    try:
        handshake_payload = noise.read_message(first_message)
    except (NoiseHandshakeError, NoiseInvalidMessage, NoiseMaxNonceError, NoiseValueError, ValueError):
        raise PairingTransportError("The invitation proof was rejected.") from None
    if bytes(handshake_payload):
        raise PairingTransportError("The Noise handshake payload is not supported.")
    if not noise.handshake_finished:
        second_message = bytes(noise.write_message())
        if not second_message or len(second_message) > MAX_NOISE_MESSAGE_BYTES:
            raise PairingTransportError("The Noise handshake response is invalid.")
        await send_frame(second_message)
    if not noise.handshake_finished:
        raise PairingTransportError("The Noise handshake did not finish.")

    encrypted_request = await asyncio.wait_for(receive_frame(), timeout=PAIRING_TIMEOUT_SECONDS)
    if not encrypted_request or len(encrypted_request) > MAX_NOISE_MESSAGE_BYTES:
        raise PairingTransportError("The encrypted pairing request is invalid.")
    try:
        request_raw = noise.decrypt(encrypted_request)
    except (NoiseInvalidMessage, NoiseMaxNonceError, NoiseHandshakeError, NoisePSKError, ValueError):
        raise PairingTransportError("The encrypted pairing request could not be authenticated.") from None
    if not request_raw or len(request_raw) > MAX_NOISE_PAYLOAD_BYTES:
        raise PairingTransportError("The pairing request exceeds its size limit.")
    request_document = _decode_json(bytes(request_raw))
    verified_request = _verify_signed_request(
        request_document,
        local_manager_id=identity.manager_id,
        invitation_id=invitation_id_text,
        remote_role=credentials.remote_role,
    )
    local_role = _opposite_role(verified_request["assigned_role"])
    response_document = _create_signed_response(
        state_directory,
        invitation_id=invitation_id_text,
        exchange_id=verified_request["exchange_id"],
        peer_manager_id=verified_request["manager_id"],
        peer_fingerprint=verified_request["fingerprint"],
        peer_role=verified_request["assigned_role"],
    )
    PairingRegistry(state_directory).complete_invitation_and_register_peer(
        invitation_id_text,
        inviter_manager_id=credentials.manager_id,
        peer_manager_id=verified_request["manager_id"],
        public_key=verified_request["public_key"],
        fingerprint=verified_request["fingerprint"],
        local_role=local_role,
        peer_role=verified_request["assigned_role"],
        paired_at=int(time.time()),
    )
    response_raw = _canonical_json(response_document)
    if not response_raw or len(response_raw) > MAX_NOISE_PAYLOAD_BYTES:
        raise PairingTransportError("The pairing response exceeds its size limit.")
    await send_frame(noise.encrypt(response_raw))
    return PairingPeer(
        manager_id=verified_request["manager_id"],
        public_key=verified_request["public_key"],
        fingerprint=verified_request["fingerprint"],
        local_role=local_role,
        peer_role=verified_request["assigned_role"],
        paired_at=int(time.time()),
        invitation_id=invitation_id_text,
    )


def connect_pairing_invitation(
    state_directory: str | Path,
    decoded: DecodedPairingInvitation,
    *,
    expected_fingerprint: str,
) -> PairingPeer:
    """Connect to the invited panel over WebSocket and authenticate one Noise exchange."""
    if (
        not isinstance(expected_fingerprint, str)
        or not hmac.compare_digest(expected_fingerprint, decoded.fingerprint)
    ):
        raise PairingTransportError(
            "The inviter fingerprint does not match the fingerprint confirmed by the operator."
        )
    invitation = decoded.invitation
    endpoint = invitation.get("endpoint")
    if not isinstance(endpoint, dict):
        raise PairingTransportError("The invitation endpoint is invalid.")
    host = endpoint.get("host")
    port = endpoint.get("port")
    path = endpoint.get("path")
    if (
        not isinstance(host, str)
        or isinstance(port, bool)
        or not isinstance(port, int)
        or not 1024 <= port <= 65535
        or not isinstance(path, str)
        or not path.startswith("/")
        or "?" in path
        or "#" in path
    ):
        raise PairingTransportError("The invitation endpoint is invalid.")
    try:
        parsed = ipaddress.ip_address(host)
        host_display = f"[{parsed.compressed}]" if parsed.version == 6 else parsed.compressed
    except ValueError:
        host_display = host
    websocket_url = f"ws://{host_display}:{port}{path}"
    request_document = _create_signed_request(state_directory, invitation)
    identity, _private_key, _directory = _ensure_identity(state_directory)
    invitation_id = decoded.invitation_id_raw
    noise = _build_noise_connection(
        initiator=True,
        psk=decoded.psk,
        inviter_manager_id=str(invitation["manager_id"]),
        invitation_id=invitation_id,
    )

    try:
        with connect(
            websocket_url,
            subprotocols=[NOISE_SUBPROTOCOL],
            open_timeout=PAIRING_TIMEOUT_SECONDS,
            close_timeout=2,
            max_size=MAX_NOISE_MESSAGE_BYTES,
            ping_interval=20,
            ping_timeout=PAIRING_TIMEOUT_SECONDS,
        ) as websocket:
            websocket.send(NOISE_PREFACE + invitation_id)
            first_message = bytes(noise.write_message())
            if not first_message or len(first_message) > MAX_NOISE_MESSAGE_BYTES:
                raise PairingTransportError("The Noise handshake message is invalid.")
            websocket.send(first_message)
            second_message = websocket.recv(timeout=PAIRING_TIMEOUT_SECONDS)
            if not isinstance(second_message, bytes) or not second_message or len(second_message) > MAX_NOISE_MESSAGE_BYTES:
                raise PairingTransportError("The remote Manager returned an invalid Noise handshake.")
            try:
                payload = noise.read_message(second_message)
            except (NoiseHandshakeError, NoiseInvalidMessage, NoiseMaxNonceError, NoiseValueError, ValueError):
                raise PairingTransportError("The remote Manager rejected the invitation proof.") from None
            if bytes(payload) or not noise.handshake_finished:
                raise PairingTransportError("The Noise handshake did not finish.")

            encrypted_request = noise.encrypt(_canonical_json(request_document))
            websocket.send(encrypted_request)
            encrypted_response = websocket.recv(timeout=PAIRING_TIMEOUT_SECONDS)
            if not isinstance(encrypted_response, bytes) or not encrypted_response or len(encrypted_response) > MAX_NOISE_MESSAGE_BYTES:
                raise PairingTransportError("The remote Manager returned an invalid pairing response.")
            try:
                response_raw = noise.decrypt(encrypted_response)
            except (NoiseInvalidMessage, NoiseMaxNonceError, NoiseHandshakeError, NoisePSKError, ValueError):
                raise PairingTransportError("The remote Manager response could not be authenticated.") from None
            if not response_raw or len(response_raw) > MAX_NOISE_PAYLOAD_BYTES:
                raise PairingTransportError("The remote Manager response exceeds its size limit.")
            response_document = _decode_json(bytes(response_raw))
    except PairingTransportError:
        raise
    except (OSError, TimeoutError, WebSocketException, NoiseHandshakeError, NoiseInvalidMessage, NoiseMaxNonceError, NoisePSKError, NoiseValueError, NoiseValidationError, ValueError):
        raise PairingTransportError(
            "The remote Manager could not complete the secure pairing exchange. Check the endpoint and try a new invitation."
        ) from None
    except Exception:
        raise PairingTransportError(
            "The remote Manager could not complete the secure pairing exchange. Check the endpoint and try a new invitation."
        ) from None

    verified_response = _verify_signed_response(
        response_document,
        decoded=decoded,
        request=request_document["request"],
    )
    peer = register_pairing_peer(
        state_directory,
        manager_id=verified_response["manager_id"],
        public_key=verified_response["public_key"],
        fingerprint=verified_response["fingerprint"],
        local_role=verified_response["peer_role"],
        peer_role=verified_response["local_role"],
        invitation_id=str(invitation["invitation_id"]),
        paired_at=verified_response["accepted_at"],
    )
    if peer.manager_id == identity.manager_id:
        raise PairingTransportError("A Manager cannot register itself as a remote peer.")
    return peer
