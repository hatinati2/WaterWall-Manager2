"""First audited Manager 2 recipe: encrypted TCP service forwarding.

This module is deliberately pure: it validates user input and builds a matched
pair of WaterWall configs in memory. It does not write files, call the Core,
contact remote hosts, alter firewall/network state, or deploy anything.
"""
from __future__ import annotations

import ipaddress
import re
import secrets
from collections.abc import Callable, Mapping
from typing import Any

RECIPE_ID = "tcp.encrypted-forward"
RECIPE_VERSION = "1.1.0"
GOAL_ID = "service.forward.tcp"

CORE_SOURCE_COMMIT = "14113ad791bd6b8a0589b7df63029e9b7bf0bcc2"
CORE_SOURCE_VERSION = "1.6.4"
DOCS_SOURCE_COMMIT = "719f346e7f0a695ff6e9236fe20bd5d5a3216ea6"

ENCRYPTION_ALGORITHM = "chacha20-poly1305"
KDF_ITERATIONS = 20_000
MAX_FRAME_SIZE = 16_356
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
_HOST_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE)


def _issue(field: str, code: str, message: str) -> dict[str, str]:
    return {"field": field, "code": code, "message": message}


def _normalise_host(
    value: Any,
    field: str,
    errors: list[dict[str, str]],
) -> str:
    """Accept an IP literal or DNS hostname, never a URL/path/host:port."""
    if not isinstance(value, str) or not value.strip():
        errors.append(_issue(field, "required", "Enter an IP address or hostname."))
        return ""

    host = value.strip()
    if (
        len(host) > 253
        or any(character.isspace() or ord(character) < 33 for character in host)
        or any(character in host for character in ("/", "\\", "@", "?", "#", "%"))
        or "://" in host
    ):
        errors.append(
            _issue(
                field,
                "invalid_host",
                "Enter only an IP address or hostname. URLs, paths, and port numbers are not allowed in this field.",
            )
        )
        return ""

    try:
        parsed_ip = ipaddress.ip_address(host)
    except ValueError:
        parsed_ip = None

    if parsed_ip is not None:
        is_unspecified = parsed_ip.is_unspecified
        if parsed_ip.version == 6 and parsed_ip.ipv4_mapped is not None:
            is_unspecified = is_unspecified or parsed_ip.ipv4_mapped.is_unspecified
        if is_unspecified:
            errors.append(
                _issue(
                    field,
                    "wildcard_destination",
                    "Enter a concrete destination IP. 0.0.0.0 and :: are listener bind addresses, not connector destinations.",
                )
            )
            return ""
        return str(parsed_ip)

    # Convert internationalized domain names to their ASCII wire form.
    try:
        ascii_host = host.encode("idna").decode("ascii")
    except UnicodeError:
        errors.append(_issue(field, "invalid_host", "Enter a valid hostname."))
        return ""

    candidate = ascii_host[:-1] if ascii_host.endswith(".") else ascii_host
    labels = candidate.split(".")
    if (
        not candidate
        or len(candidate) > 253
        or any(not label or len(label) > 63 or not _HOST_LABEL.fullmatch(label) for label in labels)
    ):
        errors.append(_issue(field, "invalid_host", "Enter a valid hostname."))
        return ""

    return ascii_host.lower()


def _normalise_listener_address(
    value: Any,
    field: str,
    errors: list[dict[str, str]],
) -> str:
    """Accept an explicit IP bind address, including wildcard listener addresses."""
    if not isinstance(value, str) or not value.strip():
        errors.append(_issue(field, "invalid_listener_address", "Enter an IP address to bind the listener."))
        return ""
    candidate = value.strip()
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        errors.append(
            _issue(
                field,
                "invalid_listener_address",
                "Enter a bind IP address such as 0.0.0.0, ::, 127.0.0.1, or a local interface IP.",
            )
        )
        return ""


def _port(
    value: Any,
    field: str,
    errors: list[dict[str, str]],
    *,
    minimum: int = 1,
) -> int:
    # Listener sockets run under the restricted Manager 2 service account,
    # so they must not require privileged ports. Outbound destination ports
    # may still be any TCP port, including common ports below 1024.
    if type(value) is not int or not minimum <= value <= 65_535:
        errors.append(
            _issue(
                field,
                "invalid_port",
                f"Port must be an integer from {minimum} to 65535.",
            )
        )
        return 0
    return value


def _make_config(name: str, nodes: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "name": name,
        "author": "WaterWall Manager 2",
        "config-version": 1,
        "core-minimum-version": 0,
        "nodes": nodes,
    }


def _encryption_settings(password: str, salt: str) -> dict[str, Any]:
    return {
        "algorithm": ENCRYPTION_ALGORITHM,
        "password": password,
        "salt": salt,
        "kdf-iterations": KDF_ITERATIONS,
        "max-frame-size": MAX_FRAME_SIZE,
    }


def _validate_generated_pair(
    client_config: Mapping[str, Any],
    server_config: Mapping[str, Any],
    *,
    expected_local_port: int,
    expected_client_listen_address: str,
    expected_server_listen_address: str,
    expected_server_address: str,
    expected_server_port: int,
    expected_destination_address: str,
    expected_destination_port: int,
) -> list[dict[str, str]]:
    """Validate the exact fixed topology and cross-endpoint contract we emit."""
    errors: list[dict[str, str]] = []

    expected_types = {
        "client": ["TcpListener", "EncryptionClient", "TcpConnector"],
        "server": ["TcpListener", "EncryptionServer", "TcpConnector"],
    }
    configs = {"client": client_config, "server": server_config}
    node_maps: dict[str, dict[str, Mapping[str, Any]]] = {}

    for side, config in configs.items():
        nodes = config.get("nodes")
        if not isinstance(nodes, list) or [node.get("type") for node in nodes if isinstance(node, dict)] != expected_types[side]:
            errors.append(_issue(f"{side}.nodes", "invalid_generated_graph", "The generated graph does not match the approved recipe topology."))
            continue

        by_name: dict[str, Mapping[str, Any]] = {}
        for node in nodes:
            if not isinstance(node, dict) or not isinstance(node.get("name"), str):
                errors.append(_issue(f"{side}.nodes", "invalid_generated_graph", "A generated node name is invalid."))
                continue
            if node["name"] in by_name:
                errors.append(_issue(f"{side}.nodes", "duplicate_node", "A generated node name is duplicated."))
            by_name[node["name"]] = node

        for index, node in enumerate(nodes):
            expected_next = nodes[index + 1]["name"] if index + 1 < len(nodes) else None
            actual_next = node.get("next")
            if expected_next is None and actual_next is not None:
                errors.append(_issue(f"{side}.nodes.{node['name']}.next", "invalid_chain_end", "The final node must not define a next reference."))
            elif expected_next is not None and actual_next != expected_next:
                errors.append(_issue(f"{side}.nodes.{node['name']}.next", "broken_chain", "The generated node chain is invalid."))
        node_maps[side] = by_name

    if errors or set(node_maps) != {"client", "server"}:
        return errors

    client = node_maps["client"]
    server = node_maps["server"]
    client_listener = client["local-entry"].get("settings", {})
    client_transport = client["remote-transport"].get("settings", {})
    server_listener = server["remote-entry"].get("settings", {})
    server_service = server["local-service"].get("settings", {})
    client_crypto = client["encrypt-out"].get("settings", {})
    server_crypto = server["decrypt-in"].get("settings", {})

    checks = (
        (client_listener.get("address") == expected_client_listen_address, "client.listener.address"),
        (client_listener.get("port") == expected_local_port, "client.listener.port"),
        (client_transport.get("address") == expected_server_address, "client.connector.address"),
        (client_transport.get("port") == expected_server_port, "client.connector.port"),
        (server_listener.get("address") == expected_server_listen_address, "server.listener.address"),
        (server_listener.get("port") == expected_server_port, "server.listener.port"),
        (server_service.get("address") == expected_destination_address, "server.service.address"),
        (server_service.get("port") == expected_destination_port, "server.service.port"),
        (dict(client_crypto) == dict(server_crypto), "encryption.settings"),
    )
    for passed, field in checks:
        if not passed:
            errors.append(_issue(field, "pair_mismatch", "Client and Server settings do not match."))

    return errors


def build_tcp_encrypted_forward(
    request: Mapping[str, Any],
    *,
    password_factory: Callable[[int], str] = secrets.token_urlsafe,
    salt_factory: Callable[[int], str] = secrets.token_hex,
) -> dict[str, Any]:
    """Build an encrypted TCP forwarding pair from seven user-entered endpoint values.

    Required request fields:
      - local_port: public-facing TCP port on the source Client server
      - client_listen_address: local IP address to bind on the Client server
      - server_address: reachable public IP/hostname of the destination machine
      - server_listen_address: local IP address to bind on the destination WaterWall listener
      - server_port: TCP transport port exposed by the destination WaterWall listener
      - destination_address: concrete service IP/hostname reachable from the destination machine
      - destination_port: final TCP service port (may equal local_port)

    Both endpoint listener bind addresses are explicit user inputs. Use a
    wildcard address to listen on all interfaces or a specific local IP to
    bind one interface. No arbitrary nodes or settings are accepted.
    """
    if not isinstance(request, Mapping):
        return {
            "ok": False,
            "recipe": {"id": RECIPE_ID, "version": RECIPE_VERSION},
            "configs": None,
            "errors": [_issue("request", "invalid_request", "The request must be a valid object.")],
            "warnings": [],
        }

    errors: list[dict[str, str]] = []
    unknown_fields = sorted(
        (str(key) for key in request.keys() if not isinstance(key, str) or key not in _ALLOWED_INPUTS)
    )
    for unknown in unknown_fields:
        errors.append(_issue(unknown, "unknown_field", "This field is not supported by the selected recipe."))

    local_port = _port(request.get("local_port"), "local_port", errors, minimum=1024)
    client_listen_address = _normalise_listener_address(
        request.get("client_listen_address"), "client_listen_address", errors
    )
    server_listen_address = _normalise_listener_address(
        request.get("server_listen_address"), "server_listen_address", errors
    )
    server_address = _normalise_host(request.get("server_address"), "server_address", errors)
    server_port = _port(request.get("server_port"), "server_port", errors, minimum=1024)
    destination_address = _normalise_host(request.get("destination_address"), "destination_address", errors)
    destination_port = _port(request.get("destination_port"), "destination_port", errors)

    if errors:
        return {
            "ok": False,
            "recipe": {"id": RECIPE_ID, "version": RECIPE_VERSION},
            "configs": None,
            "errors": errors,
            "warnings": [],
        }

    # token_urlsafe(24) returns 32 URL-safe ASCII characters (24 random bytes),
    # which fits the Core's 32-byte Layer-4 password limit.
    try:
        password = password_factory(24)
        salt = salt_factory(16)
    except Exception:
        return {
            "ok": False,
            "recipe": {"id": RECIPE_ID, "version": RECIPE_VERSION},
            "configs": None,
            "errors": [_issue("secret", "secret_generation_failed", "Secure tunnel secret generation failed.")],
            "warnings": [],
        }

    if not isinstance(password, str) or not password or len(password.encode("utf-8")) > MAX_SECRET_BYTES:
        return {
            "ok": False,
            "recipe": {"id": RECIPE_ID, "version": RECIPE_VERSION},
            "configs": None,
            "errors": [_issue("secret", "secret_generation_failed", "Secure tunnel secret generation failed.")],
            "warnings": [],
        }
    if not isinstance(salt, str) or not salt or len(salt.encode("utf-8")) > MAX_SECRET_BYTES:
        return {
            "ok": False,
            "recipe": {"id": RECIPE_ID, "version": RECIPE_VERSION},
            "configs": None,
            "errors": [_issue("secret", "salt_generation_failed", "Secure salt generation failed.")],
            "warnings": [],
        }

    shared_encryption = _encryption_settings(password, salt)
    client_config = _make_config(
        "manager2-encrypted-tcp-client",
        [
            {
                "name": "local-entry",
                "type": "TcpListener",
                "settings": {"address": client_listen_address, "port": local_port, "nodelay": True},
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
                "type": "TcpConnector",
                "settings": {"address": server_address, "port": server_port, "nodelay": True},
            },
        ],
    )
    server_config = _make_config(
        "manager2-encrypted-tcp-server",
        [
            {
                "name": "remote-entry",
                "type": "TcpListener",
                "settings": {"address": server_listen_address, "port": server_port, "nodelay": True},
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
                "type": "TcpConnector",
                "settings": {"address": destination_address, "port": destination_port, "nodelay": True},
            },
        ],
    )

    pair_errors = _validate_generated_pair(
        client_config,
        server_config,
        expected_local_port=local_port,
        expected_client_listen_address=client_listen_address,
        expected_server_listen_address=server_listen_address,
        expected_server_address=server_address,
        expected_server_port=server_port,
        expected_destination_address=destination_address,
        expected_destination_port=destination_port,
    )
    if pair_errors:
        # Never return a partial or internally inconsistent pair.
        return {
            "ok": False,
            "recipe": {"id": RECIPE_ID, "version": RECIPE_VERSION},
            "configs": None,
            "errors": pair_errors,
            "warnings": [],
        }

    warnings = [
        "This recipe uses WaterWall AEAD record encryption. It is not TLS and does not provide a TLS certificate handshake or make the connection appear as HTTPS.",
        "The destination listener port must be reachable from the source server. This recipe does not change firewall, NAT, routes, sysctl, or network interfaces.",
        "Both generated config files contain the same shared secret. Keep them private and never publish them or send them through an untrusted channel.",
        "The official Core documentation states that TCP stream mode does not independently detect replay of a previously valid record. Account for this limitation when the application requires freshness or replay rejection.",
    ]
    if client_listen_address in {"0.0.0.0", "::"}:
        warnings.append(
            "The Client listener binds to all network interfaces. Anyone who can reach this port may connect; configure host and provider firewalls deliberately."
        )
    if server_listen_address in {"0.0.0.0", "::"}:
        warnings.append(
            "The Server WaterWall listener binds to all network interfaces. Restrict its transport port to the Client server address in host and provider firewalls."
        )

    return {
        "ok": True,
        "recipe": {
            "id": RECIPE_ID,
            "version": RECIPE_VERSION,
            "goal_id": GOAL_ID,
            "title": "Encrypted TCP Service Forwarding",
        },
        "configs": {
            "client": {"file_name": "waterwall-client.json", "config": client_config},
            "server": {"file_name": "waterwall-server.json", "config": server_config},
        },
        "pair_manifest": [
            {
                "client_node": "encrypt-out",
                "server_node": "decrypt-in",
                "client_type": "EncryptionClient",
                "server_type": "EncryptionServer",
            }
        ],
        "validation": {
            "input": "passed",
            "recipe": "passed",
            "generated_graphs": "passed",
            "client_server_pair": "passed",
            "official_source_review": {
                "status": "reviewed",
                "core_version": CORE_SOURCE_VERSION,
                "core_commit": CORE_SOURCE_COMMIT,
                "docs_commit": DOCS_SOURCE_COMMIT,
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


def redact_config(config: Mapping[str, Any]) -> dict[str, Any]:
    """Return a deep copy with secret-bearing fields redacted recursively."""
    import copy

    sensitive_names = {
        "password",
        "passwd",
        "secret",
        "token",
        "accesstoken",
        "refreshtoken",
        "apikey",
        "privatekey",
        "psk",
        "presharedkey",
        "authorization",
        "credential",
        "credentials",
        "salt",
        "invite",
        "pairingcode",
        "sessionkey",
        "cookie",
    }

    def redact(value: Any) -> Any:
        if isinstance(value, dict):
            result: dict[str, Any] = {}
            for key, child in value.items():
                normalized = re.sub(r"[^a-z0-9]", "", str(key).casefold())
                is_sensitive = (
                    normalized in sensitive_names
                    or normalized.endswith(("password", "passwd", "secret", "token", "privatekey", "presharedkey"))
                )
                result[key] = "[REDACTED]" if is_sensitive else redact(child)
            return result
        if isinstance(value, list):
            return [redact(child) for child in value]
        if isinstance(value, tuple):
            return [redact(child) for child in value]
        return copy.deepcopy(value)

    return redact(dict(config))
