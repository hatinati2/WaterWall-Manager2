"""Encrypted UDP service forwarding using the pinned official WaterWall Core.

This Recipe intentionally supports one static UDP destination on each endpoint.
It uses UdpListener/UdpConnector pairs and the normal-line datagram mode of
EncryptionClient/EncryptionServer. It does not expose packet-mode or arbitrary
WaterWall node composition to the panel.
"""
from __future__ import annotations

import secrets
from collections.abc import Callable, Mapping
from typing import Any

from .tcp_encrypted_forward import (
    CORE_SOURCE_VERSION,
    _encryption_settings,
    _issue,
    _make_config,
    _normalise_host,
    _normalise_listener_address,
    _port,
)

RECIPE_ID = "udp.encrypted-forward"
RECIPE_VERSION = "1.0.0"
GOAL_ID = "service.forward.udp"

# Exact official WaterWall Core v1.6.4 tag commit used by the installer.
CORE_SOURCE_COMMIT = "4f9b32653b1aaa7630e86bcb542a2c06dc71e4a4"
DOCS_SOURCE_COMMIT = "719f346e7f0a695ff6e9236fe20bd5d5a3216ea6"

MAX_SECRET_BYTES = 32
_ALLOWED_INPUTS = frozenset(
    {
        "local_port",
        "client_listen_address",
        "server_listen_address",
        "server_address",
        "server_port",
        "destination_address",
        "destination_port",
    }
)


def _recipe_descriptor() -> dict[str, Any]:
    return {
        "id": RECIPE_ID,
        "version": RECIPE_VERSION,
        "goal_id": GOAL_ID,
        "title": "Encrypted UDP Service Forwarding",
        "modules": ["security.encryption"],
    }


def _config_nodes(config: Mapping[str, Any]) -> list[Mapping[str, Any]] | None:
    nodes = config.get("nodes")
    if not isinstance(nodes, list) or any(not isinstance(node, Mapping) for node in nodes):
        return None
    return nodes


def _has_reviewed_udp_topology(configs: Mapping[str, Any]) -> bool:
    """Check only the builder's emitted graph shape without regenerating it."""
    client = configs.get("client")
    server = configs.get("server")
    if not isinstance(client, Mapping) or not isinstance(server, Mapping):
        return False
    client_nodes = _config_nodes(client)
    server_nodes = _config_nodes(server)
    if (
        client_nodes is None
        or server_nodes is None
        or [node.get("type") for node in client_nodes]
        != ["UdpListener", "EncryptionClient", "UdpConnector"]
        or [node.get("type") for node in server_nodes]
        != ["UdpListener", "EncryptionServer", "UdpConnector"]
    ):
        return False
    try:
        if (
            [node.get("name") for node in client_nodes]
            != ["local-entry", "encrypt-out", "remote-transport"]
            or [node.get("name") for node in server_nodes]
            != ["remote-entry", "decrypt-in", "local-service"]
            or [node.get("next") for node in client_nodes]
            != ["encrypt-out", "remote-transport", None]
            or [node.get("next") for node in server_nodes]
            != ["decrypt-in", "local-service", None]
            or dict(client_nodes[1]["settings"]) != dict(server_nodes[1]["settings"])
        ):
            return False
        for node in (client_nodes[0], client_nodes[2], server_nodes[0], server_nodes[2]):
            if not isinstance(node.get("settings"), Mapping):
                return False
        return True
    except (KeyError, TypeError):
        return False


def build_udp_encrypted_forward(
    request: Mapping[str, Any],
    *,
    password_factory: Callable[[int], str] = secrets.token_urlsafe,
    salt_factory: Callable[[int], str] = secrets.token_hex,
) -> dict[str, Any]:
    """Build matching Client/Server configs from explicit UDP endpoint inputs.

    Required request fields use the same neutral names as the TCP Recipes:
      - local_port: UDP port exposed by the Client-side UdpListener
      - client_listen_address: local bind IP on the Client server
      - server_address: reachable IP/hostname of the destination server
      - server_listen_address: local bind IP on the Server-side UdpListener
      - server_port: UDP transport port on the destination server
      - destination_address: UDP service address reachable from the destination server
      - destination_port: final UDP service port

    Both listener addresses and all ports are operator-selected. Listener ports
    must be unprivileged because the Core service runs as a restricted account.
    """
    if not isinstance(request, Mapping):
        return {
            "ok": False,
            "recipe": _recipe_descriptor(),
            "configs": None,
            "errors": [_issue("request", "invalid_request", "The request must be a valid object.")],
            "warnings": [],
        }

    errors: list[dict[str, str]] = []
    unknown_fields = sorted(
        str(key)
        for key in request.keys()
        if not isinstance(key, str) or key not in _ALLOWED_INPUTS
    )
    for unknown in unknown_fields:
        errors.append(
            _issue(unknown, "unknown_field", "This field is not supported by the selected recipe.")
        )

    local_port = _port(request.get("local_port"), "local_port", errors, minimum=1024)
    client_listen_address = _normalise_listener_address(
        request.get("client_listen_address"), "client_listen_address", errors
    )
    server_listen_address = _normalise_listener_address(
        request.get("server_listen_address"), "server_listen_address", errors
    )
    server_address = _normalise_host(request.get("server_address"), "server_address", errors)
    server_port = _port(request.get("server_port"), "server_port", errors, minimum=1024)
    destination_address = _normalise_host(
        request.get("destination_address"), "destination_address", errors
    )
    destination_port = _port(request.get("destination_port"), "destination_port", errors)

    if errors:
        return {
            "ok": False,
            "recipe": _recipe_descriptor(),
            "configs": None,
            "errors": errors,
            "warnings": [],
        }

    try:
        # Keep the generated Layer-4 secret within the pinned Core's documented
        # 32-byte password bound when KDF iterations are greater than one.
        password = password_factory(24)
        salt = salt_factory(16)
    except Exception:
        return {
            "ok": False,
            "recipe": _recipe_descriptor(),
            "configs": None,
            "errors": [
                _issue("secret", "secret_generation_failed", "Secure tunnel secret generation failed.")
            ],
            "warnings": [],
        }

    if (
        not isinstance(password, str)
        or not password
        or len(password.encode("utf-8")) > MAX_SECRET_BYTES
    ):
        return {
            "ok": False,
            "recipe": _recipe_descriptor(),
            "configs": None,
            "errors": [
                _issue("secret", "secret_generation_failed", "Secure tunnel secret generation failed.")
            ],
            "warnings": [],
        }
    if not isinstance(salt, str) or not salt or len(salt.encode("utf-8")) > MAX_SECRET_BYTES:
        return {
            "ok": False,
            "recipe": _recipe_descriptor(),
            "configs": None,
            "errors": [_issue("secret", "salt_generation_failed", "Secure salt generation failed.")],
            "warnings": [],
        }

    shared_encryption = _encryption_settings(password, salt)
    client_config = _make_config(
        "manager2-encrypted-udp-client",
        [
            {
                "name": "local-entry",
                "type": "UdpListener",
                "settings": {"address": client_listen_address, "port": local_port},
                "next": "encrypt-out",
            },
            {
                "name": "encrypt-out",
                "type": "EncryptionClient",
                "settings": dict(shared_encryption),
                "next": "remote-transport",
            },
            {
                "name": "remote-transport",
                "type": "UdpConnector",
                "settings": {"address": server_address, "port": server_port},
            },
        ],
    )
    server_config = _make_config(
        "manager2-encrypted-udp-server",
        [
            {
                "name": "remote-entry",
                "type": "UdpListener",
                "settings": {"address": server_listen_address, "port": server_port},
                "next": "decrypt-in",
            },
            {
                "name": "decrypt-in",
                "type": "EncryptionServer",
                "settings": dict(shared_encryption),
                "next": "local-service",
            },
            {
                "name": "local-service",
                "type": "UdpConnector",
                "settings": {"address": destination_address, "port": destination_port},
            },
        ],
    )

    if not _has_reviewed_udp_topology({"client": client_config, "server": server_config}):
        return {
            "ok": False,
            "recipe": _recipe_descriptor(),
            "configs": None,
            "errors": [
                _issue(
                    "generated_pair",
                    "pair_mismatch",
                    "The generated Client and Server UDP configurations do not match.",
                )
            ],
            "warnings": [],
        }

    warnings = [
        "UDP is datagram-based. Packets may be lost, duplicated, or arrive out of order; this Recipe does not add retransmission or ordering.",
        "WaterWall AEAD datagram encryption is not TLS and does not provide a TLS certificate handshake.",
        "Each plaintext datagram is limited by the reviewed Encryption max-frame-size setting. Oversized datagrams are dropped whole rather than split by this Recipe.",
        "The destination UDP service must be reachable from Server B. This Recipe does not change firewall, NAT, routes, sysctl, or network interfaces.",
        "Both generated config files contain the same shared secret. Keep them private and transfer the partner package only through a trusted channel.",
    ]
    if client_listen_address in {"0.0.0.0", "::"}:
        warnings.append(
            "The Client UDP listener binds to all network interfaces. Anyone who can reach this port may send datagrams; configure host and provider firewalls deliberately."
        )
    if server_listen_address in {"0.0.0.0", "::"}:
        warnings.append(
            "The Server UDP listener binds to all network interfaces. Restrict its transport port to the Client server address in host and provider firewalls."
        )

    return {
        "ok": True,
        "recipe": _recipe_descriptor(),
        "configs": {
            "client": {"file_name": "waterwall-client.json", "config": client_config},
            "server": {"file_name": "waterwall-server.json", "config": server_config},
        },
        "validation": {
            "input": "passed",
            "fixed_topology": "passed",
            "client_server_pair": "passed",
            "official_source_review": {
                "status": "reviewed",
                "core_version": CORE_SOURCE_VERSION,
                "core_commit": CORE_SOURCE_COMMIT,
                "docs_commit": DOCS_SOURCE_COMMIT,
                "nodes": [
                    "UdpListener",
                    "UdpConnector",
                    "EncryptionClient",
                    "EncryptionServer",
                ],
            },
            "installed_core_capability": "not_checked",
            "exact_binary_config_acceptance": "not_checked",
            "service_startup": "not_checked",
            "protocol_handshake": "not_checked",
            "application_traffic": "not_checked",
        },
        "warnings": warnings,
        "runtime_validation_required": True,
    }


def validate_udp_encrypted_forward_pair(configs: Any) -> bool:
    """Regenerate and compare the exact allowlisted UDP endpoint pair."""
    if not isinstance(configs, Mapping) or set(configs) != {"client", "server"}:
        return False
    client = configs.get("client")
    server = configs.get("server")
    if not isinstance(client, Mapping) or not isinstance(server, Mapping):
        return False

    client_nodes = _config_nodes(client)
    server_nodes = _config_nodes(server)
    expected_client_types = ["UdpListener", "EncryptionClient", "UdpConnector"]
    expected_server_types = ["UdpListener", "EncryptionServer", "UdpConnector"]
    if (
        client_nodes is None
        or server_nodes is None
        or [node.get("type") for node in client_nodes] != expected_client_types
        or [node.get("type") for node in server_nodes] != expected_server_types
    ):
        return False

    try:
        client_entry, client_crypto, client_transport = client_nodes
        server_entry, server_crypto, server_service = server_nodes
        if (
            client_entry.get("name") != "local-entry"
            or client_crypto.get("name") != "encrypt-out"
            or client_transport.get("name") != "remote-transport"
            or server_entry.get("name") != "remote-entry"
            or server_crypto.get("name") != "decrypt-in"
            or server_service.get("name") != "local-service"
            or client_entry.get("next") != "encrypt-out"
            or client_crypto.get("next") != "remote-transport"
            or client_transport.get("next") is not None
            or server_entry.get("next") != "decrypt-in"
            or server_crypto.get("next") != "local-service"
            or server_service.get("next") is not None
        ):
            return False

        client_entry_settings = client_entry.get("settings")
        client_crypto_settings = client_crypto.get("settings")
        client_transport_settings = client_transport.get("settings")
        server_entry_settings = server_entry.get("settings")
        server_crypto_settings = server_crypto.get("settings")
        server_service_settings = server_service.get("settings")
        settings = (
            client_entry_settings,
            client_crypto_settings,
            client_transport_settings,
            server_entry_settings,
            server_crypto_settings,
            server_service_settings,
        )
        if any(not isinstance(item, Mapping) for item in settings):
            return False
        if dict(client_crypto_settings) != dict(server_crypto_settings):
            return False

        request = {
            "local_port": client_entry_settings["port"],
            "client_listen_address": client_entry_settings["address"],
            "server_listen_address": server_entry_settings["address"],
            "server_address": client_transport_settings["address"],
            "server_port": client_transport_settings["port"],
            "destination_address": server_service_settings["address"],
            "destination_port": server_service_settings["port"],
        }
        password = client_crypto_settings.get("password")
        salt = client_crypto_settings.get("salt")
        if not isinstance(password, str) or not isinstance(salt, str):
            return False

        generated = build_udp_encrypted_forward(
            request,
            password_factory=lambda _size: password,
            salt_factory=lambda _size: salt,
        )
    except (KeyError, TypeError, ValueError):
        return False

    if generated.get("ok") is not True:
        return False
    canonical = {
        side: generated["configs"][side]["config"]
        for side in ("client", "server")
    }
    return canonical["client"] == client and canonical["server"] == server
