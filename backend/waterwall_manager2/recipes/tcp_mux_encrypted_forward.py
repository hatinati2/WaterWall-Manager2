"""Multiplexed encrypted TCP forwarding built from reviewed modules."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from waterwall_manager2.modules.registry import (
    ModuleCompositionError,
    MODULE_ENGINE_VERSION,
    compose_module_stack,
    linearize_nodes,
)
from .tcp_encrypted_forward import (
    CORE_SOURCE_VERSION,
    DOCS_SOURCE_COMMIT,
    GOAL_ID,
    build_tcp_encrypted_forward,
)

RECIPE_ID = "tcp.mux-encrypted-forward"
RECIPE_VERSION = "1.0.0"
# Exact official v1.6.4 tag commit used by the Manager 2 installer.
CORE_SOURCE_COMMIT = "4f9b32653b1aaa7630e86bcb542a2c06dc71e4a4"
MODULE_STACK = ("multiplexing.mux", "security.encryption")


def _make_config(name: str, nodes: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "name": name,
        "author": "WaterWall Manager 2",
        "config-version": 1,
        "core-minimum-version": 0,
        "nodes": nodes,
    }


def _error_result(result: dict[str, Any]) -> dict[str, Any]:
    result["recipe"] = {
        "id": RECIPE_ID,
        "version": RECIPE_VERSION,
        "goal_id": GOAL_ID,
        "title": "Multiplexed Encrypted TCP Forwarding",
        "modules": list(MODULE_STACK),
    }
    return result


def build_tcp_mux_encrypted_forward(
    request: Mapping[str, Any],
    *,
    password_factory=None,
    salt_factory=None,
) -> dict[str, Any]:
    """Build matching Client/Server configs with Mux outside AEAD encryption.

    The Client chain is entry -> MuxClient -> EncryptionClient -> transport.
    The Server chain is listener -> EncryptionServer -> MuxServer -> service.
    """
    kwargs: dict[str, Any] = {}
    if password_factory is not None:
        kwargs["password_factory"] = password_factory
    if salt_factory is not None:
        kwargs["salt_factory"] = salt_factory

    base = build_tcp_encrypted_forward(request, **kwargs)
    if not base.get("ok"):
        return _error_result(base)

    base_client = base["configs"]["client"]["config"]
    base_server = base["configs"]["server"]["config"]
    client_base_nodes = base_client["nodes"]
    server_base_nodes = base_server["nodes"]
    encryption_settings = dict(client_base_nodes[1]["settings"])

    try:
        client_layers, server_layers, pair_manifest = compose_module_stack(
            MODULE_STACK,
            {
                "multiplexing.mux": {},
                "security.encryption": encryption_settings,
            },
        )
        client_nodes = linearize_nodes(
            [client_base_nodes[0], *client_layers, client_base_nodes[2]]
        )
        server_nodes = linearize_nodes(
            [server_base_nodes[0], *server_layers, server_base_nodes[2]]
        )
    except ModuleCompositionError:
        return {
            "ok": False,
            "recipe": {
                "id": RECIPE_ID,
                "version": RECIPE_VERSION,
                "goal_id": GOAL_ID,
                "title": "Multiplexed Encrypted TCP Forwarding",
                "modules": list(MODULE_STACK),
            },
            "configs": None,
            "errors": [{
                "field": "module_stack",
                "code": "invalid_module_stack",
                "message": "The selected module stack could not be composed safely.",
            }],
            "warnings": [],
        }

    client_config = _make_config("manager2-mux-encrypted-tcp-client", client_nodes)
    server_config = _make_config("manager2-mux-encrypted-tcp-server", server_nodes)

    expected_client_types = ["TcpListener", "MuxClient", "EncryptionClient", "TcpConnector"]
    expected_server_types = ["TcpListener", "EncryptionServer", "MuxServer", "TcpConnector"]
    for side, config, expected in (
        ("client", client_config, expected_client_types),
        ("server", server_config, expected_server_types),
    ):
        nodes = config["nodes"]
        if [node["type"] for node in nodes] != expected:
            return {
                "ok": False,
                "recipe": {
                    "id": RECIPE_ID,
                    "version": RECIPE_VERSION,
                    "goal_id": GOAL_ID,
                    "title": "Multiplexed Encrypted TCP Forwarding",
                    "modules": list(MODULE_STACK),
                },
                "configs": None,
                "errors": [{
                    "field": f"{side}.nodes",
                    "code": "invalid_generated_graph",
                    "message": "The generated module graph does not match the reviewed topology.",
                }],
                "warnings": [],
            }

    # Verify both directions of the generated module stack before returning it.
    if (
        client_nodes[1]["settings"] != {
            "mode": "timer",
            "connection-duration-ms": 30_000,
            "flow-control": "reactive",
        }
        or server_nodes[2]["settings"] != {"flow-control": "reactive"}
        or client_nodes[2]["settings"] != server_nodes[1]["settings"]
        or [node.get("next") for node in client_nodes]
        != ["mux-out", "encrypt-out", "remote-transport", None]
        or [node.get("next") for node in server_nodes]
        != ["decrypt-in", "mux-in", "local-service", None]
    ):
        return {
            "ok": False,
            "recipe": {
                "id": RECIPE_ID,
                "version": RECIPE_VERSION,
                "goal_id": GOAL_ID,
                "title": "Multiplexed Encrypted TCP Forwarding",
                "modules": list(MODULE_STACK),
            },
            "configs": None,
            "errors": [{
                "field": "module_stack",
                "code": "pair_mismatch",
                "message": "The generated Client and Server module layers do not match.",
            }],
            "warnings": [],
        }

    warnings = list(base.get("warnings") or [])
    warnings.append(
        "Mux shares multiple logical TCP streams over parent transport connections. Both endpoints must use this matching Mux recipe and compatible Core versions."
    )
    warnings.append(
        "The first Manager 2 Mux module uses reviewed timer-based parent selection and Reactive flow control. Advanced Mux tuning is not exposed until its resource and traffic behavior has dedicated validation."
    )

    base_validation = dict(base.get("validation") or {})
    base_validation.update({
        "module_engine": "passed",
        "module_stack": "passed",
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
    })

    return {
        "ok": True,
        "recipe": {
            "id": RECIPE_ID,
            "version": RECIPE_VERSION,
            "goal_id": GOAL_ID,
            "title": "Multiplexed Encrypted TCP Forwarding",
            "modules": list(MODULE_STACK),
        },
        "configs": {
            "client": {"file_name": "waterwall-client.json", "config": client_config},
            "server": {"file_name": "waterwall-server.json", "config": server_config},
        },
        "module_engine": {
            "version": MODULE_ENGINE_VERSION,
            "stack": list(MODULE_STACK),
        },
        "pair_manifest": pair_manifest,
        "validation": base_validation,
        "warnings": warnings,
        "runtime_validation_required": True,
    }


def validate_tcp_mux_encrypted_pair(configs: Any) -> bool:
    """Regenerate the exact allowlisted Mux+Encryption pair from package data."""
    if not isinstance(configs, Mapping) or set(configs) != {"client", "server"}:
        return False
    client = configs.get("client")
    server = configs.get("server")
    if not isinstance(client, Mapping) or not isinstance(server, Mapping):
        return False

    try:
        client_nodes = client["nodes"]
        server_nodes = server["nodes"]
        if not isinstance(client_nodes, list) or not isinstance(server_nodes, list):
            return False
        if [node.get("type") for node in client_nodes] != [
            "TcpListener", "MuxClient", "EncryptionClient", "TcpConnector"
        ]:
            return False
        if [node.get("type") for node in server_nodes] != [
            "TcpListener", "EncryptionServer", "MuxServer", "TcpConnector"
        ]:
            return False

        client_encryption = client_nodes[2]["settings"]
        server_encryption = server_nodes[1]["settings"]
        if not isinstance(client_encryption, Mapping) or dict(client_encryption) != dict(server_encryption):
            return False
        password = client_encryption.get("password")
        salt = client_encryption.get("salt")
        if not isinstance(password, str) or not isinstance(salt, str):
            return False

        request = {
            "local_port": client_nodes[0]["settings"]["port"],
            "client_listen_address": client_nodes[0]["settings"]["address"],
            "server_listen_address": server_nodes[0]["settings"]["address"],
            "server_address": client_nodes[3]["settings"]["address"],
            "server_port": client_nodes[3]["settings"]["port"],
            "destination_address": server_nodes[3]["settings"]["address"],
            "destination_port": server_nodes[3]["settings"]["port"],
        }
    except (KeyError, IndexError, TypeError, AttributeError):
        return False

    generated = build_tcp_mux_encrypted_forward(
        request,
        password_factory=lambda _size: password,
        salt_factory=lambda _size: salt,
    )
    if generated.get("ok") is not True:
        return False
    canonical = {
        side: generated["configs"][side]["config"]
        for side in ("client", "server")
    }
    return canonical["client"] == client and canonical["server"] == server
