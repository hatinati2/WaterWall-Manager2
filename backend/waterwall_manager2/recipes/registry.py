"""Static, versioned registry for reviewed paired tunnel recipes."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Callable

from .tcp_encrypted_forward import (
    GOAL_ID,
    RECIPE_ID as TCP_RECIPE_ID,
    RECIPE_VERSION as TCP_RECIPE_VERSION,
    build_tcp_encrypted_forward,
)
from .tcp_mux_encrypted_forward import (
    RECIPE_ID as MUX_RECIPE_ID,
    RECIPE_VERSION as MUX_RECIPE_VERSION,
    build_tcp_mux_encrypted_forward,
    validate_tcp_mux_encrypted_pair,
)
from .udp_encrypted_forward import (
    GOAL_ID as UDP_GOAL_ID,
    RECIPE_ID as UDP_RECIPE_ID,
    RECIPE_VERSION as UDP_RECIPE_VERSION,
    build_udp_encrypted_forward,
    validate_udp_encrypted_forward_pair,
)

DEFAULT_RECIPE_ID = TCP_RECIPE_ID


def _validate_tcp_encrypted_pair(configs: Any) -> bool:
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
            "TcpListener", "EncryptionClient", "TcpConnector"
        ]:
            return False
        if [node.get("type") for node in server_nodes] != [
            "TcpListener", "EncryptionServer", "TcpConnector"
        ]:
            return False
        client_crypto = client_nodes[1]["settings"]
        server_crypto = server_nodes[1]["settings"]
        if not isinstance(client_crypto, Mapping) or dict(client_crypto) != dict(server_crypto):
            return False
        password = client_crypto.get("password")
        salt = client_crypto.get("salt")
        if not isinstance(password, str) or not isinstance(salt, str):
            return False
        request = {
            "local_port": client_nodes[0]["settings"]["port"],
            "client_listen_address": client_nodes[0]["settings"]["address"],
            "server_listen_address": server_nodes[0]["settings"]["address"],
            "server_address": client_nodes[2]["settings"]["address"],
            "server_port": client_nodes[2]["settings"]["port"],
            "destination_address": server_nodes[2]["settings"]["address"],
            "destination_port": server_nodes[2]["settings"]["port"],
        }
    except (KeyError, IndexError, TypeError, AttributeError):
        return False

    generated = build_tcp_encrypted_forward(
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


_RECIPE_BUILDERS: dict[str, Callable[[Mapping[str, Any]], dict[str, Any]]] = {
    TCP_RECIPE_ID: build_tcp_encrypted_forward,
    MUX_RECIPE_ID: build_tcp_mux_encrypted_forward,
    UDP_RECIPE_ID: build_udp_encrypted_forward,
}
_RECIPE_VALIDATORS: dict[str, Callable[[Any], bool]] = {
    TCP_RECIPE_ID: _validate_tcp_encrypted_pair,
    MUX_RECIPE_ID: validate_tcp_mux_encrypted_pair,
    UDP_RECIPE_ID: validate_udp_encrypted_forward_pair,
}
_RECIPE_INFO = MappingProxyType({
    TCP_RECIPE_ID: MappingProxyType({
        "id": TCP_RECIPE_ID,
        "version": TCP_RECIPE_VERSION,
        "title": "Encrypted TCP Service Forwarding",
        "goal_id": GOAL_ID,
        "modules": ["security.encryption"],
    }),
    MUX_RECIPE_ID: MappingProxyType({
        "id": MUX_RECIPE_ID,
        "version": MUX_RECIPE_VERSION,
        "title": "Multiplexed Encrypted TCP Forwarding",
        "goal_id": GOAL_ID,
        "modules": ["multiplexing.mux", "security.encryption"],
        "transport": "tcp",
    }),
    UDP_RECIPE_ID: MappingProxyType({
        "id": UDP_RECIPE_ID,
        "version": UDP_RECIPE_VERSION,
        "title": "Encrypted UDP Service Forwarding",
        "goal_id": UDP_GOAL_ID,
        "modules": ["security.encryption"],
        "transport": "udp",
    }),
})
GOAL_RECIPES = MappingProxyType({
    GOAL_ID: (TCP_RECIPE_ID, MUX_RECIPE_ID),
    UDP_GOAL_ID: (UDP_RECIPE_ID,),
})


def resolve_goal(goal_id: str) -> tuple[str, ...]:
    """Return only the reviewed recipes for a known user goal."""
    return GOAL_RECIPES.get(goal_id, ())


def get_recipe_info(recipe_id: str) -> dict[str, Any] | None:
    """Return a shallow, caller-owned view of an allowlisted recipe descriptor."""
    if not isinstance(recipe_id, str):
        return None
    info = _RECIPE_INFO.get(recipe_id)
    return dict(info) if info is not None else None


def list_recipes() -> list[dict[str, Any]]:
    return [get_recipe_info(recipe_id) for recipe_id in _RECIPE_BUILDERS]


def build_recipe(recipe_id: str, request: Mapping[str, Any] | dict) -> dict[str, Any]:
    """Build only a recipe already present in the static registry."""
    builder = _RECIPE_BUILDERS.get(recipe_id) if isinstance(recipe_id, str) else None
    if builder is None:
        return {
            "ok": False,
            "recipe": {"id": recipe_id if isinstance(recipe_id, str) else "unknown", "version": None},
            "configs": None,
            "errors": [{
                "field": "recipe_id",
                "code": "unsupported_recipe",
                "message": "This recipe is not supported in the current release.",
            }],
            "warnings": [],
        }
    return builder(request)


def validate_recipe_pair(recipe_id: str, configs: Any) -> bool:
    """Validate a package by regenerating its exact pair through its recipe."""
    validator = _RECIPE_VALIDATORS.get(recipe_id) if isinstance(recipe_id, str) else None
    return bool(validator and validator(configs))
