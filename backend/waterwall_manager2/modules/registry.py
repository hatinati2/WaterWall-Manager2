"""Static module catalog and safe paired-chain composition.

The module engine deliberately exposes reviewed building blocks rather than
accepting arbitrary WaterWall node names, settings, or graph edges from users.
Server-side layers are emitted in reverse order so a Client pipeline and its
Server counterpart form the same end-to-end stack.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

MODULE_ENGINE_VERSION = "1.0.0"


class ModuleCompositionError(ValueError):
    """A requested module stack is not part of the reviewed allowlist."""


@dataclass(frozen=True)
class ModuleDefinition:
    module_id: str
    title: str
    category: str
    status: str
    summary: str
    client_node_type: str | None
    server_node_type: str | None
    integration_note: str | None = None


_MODULES = (
    ModuleDefinition(
        module_id="security.encryption",
        title="WaterWall Encryption",
        category="security",
        status="ready",
        summary="Pairs EncryptionClient and EncryptionServer with one generated shared secret.",
        client_node_type="EncryptionClient",
        server_node_type="EncryptionServer",
    ),
    ModuleDefinition(
        module_id="multiplexing.mux",
        title="Multiplexing (Mux)",
        category="multiplexing",
        status="ready",
        summary="Pairs MuxClient and MuxServer so concurrent logical streams can share parent transport connections.",
        client_node_type="MuxClient",
        server_node_type="MuxServer",
    ),
    ModuleDefinition(
        module_id="security.tls",
        title="TLS",
        category="security",
        status="integration_pending",
        summary="Core provides TlsClient and TlsServer nodes for a real TLS handshake.",
        client_node_type="TlsClient",
        server_node_type="TlsServer",
        integration_note=(
            "Manager 2 must first add secure certificate and private-key provisioning, storage, backup, and partner-package handling. "
            "TLS verification will not be disabled to bypass that requirement."
        ),
    ),
    ModuleDefinition(
        module_id="flow.half-duplex",
        title="Half-Duplex",
        category="flow-control",
        status="integration_pending",
        summary="Core provides HalfDuplexClient and HalfDuplexServer nodes for splitting upload and download paths.",
        client_node_type="HalfDuplexClient",
        server_node_type="HalfDuplexServer",
        integration_note=(
            "Manager 2 must first model and validate two independent directional carrier paths and the corresponding server-side pair references."
        ),
    ),
)

MODULES = MappingProxyType({item.module_id: item for item in _MODULES})


def list_modules() -> list[dict[str, Any]]:
    """Return display-safe metadata; never expose builders or mutable settings."""
    return [
        {
            "id": item.module_id,
            "title": item.title,
            "category": item.category,
            "status": item.status,
            "summary": item.summary,
            "client_node_type": item.client_node_type,
            "server_node_type": item.server_node_type,
            "integration_note": item.integration_note,
        }
        for item in _MODULES
    ]


def _build_module_pair(
    module_id: str,
    settings: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    if module_id == "security.encryption":
        required = {
            "algorithm",
            "password",
            "salt",
            "kdf-iterations",
            "max-frame-size",
        }
        if set(settings) != required:
            raise ModuleCompositionError("The encryption module settings are invalid.")
        client = {
            "name": "encrypt-out",
            "type": "EncryptionClient",
            "settings": dict(settings),
        }
        server = {
            "name": "decrypt-in",
            "type": "EncryptionServer",
            "settings": dict(settings),
        }
        pair = {
            "module_id": module_id,
            "client_node": client["name"],
            "server_node": server["name"],
            "client_type": client["type"],
            "server_type": server["type"],
        }
        return client, server, pair

    if module_id == "multiplexing.mux":
        if settings:
            raise ModuleCompositionError("The Mux module does not accept unreviewed settings.")
        # Timer mode requires connection-duration-ms in the pinned Core docs.
        # Reactive flow control is selected explicitly and identically on both peers.
        client = {
            "name": "mux-out",
            "type": "MuxClient",
            "settings": {
                "mode": "timer",
                "connection-duration-ms": 30_000,
                "flow-control": "reactive",
            },
        }
        server = {
            "name": "mux-in",
            "type": "MuxServer",
            "settings": {"flow-control": "reactive"},
        }
        pair = {
            "module_id": module_id,
            "client_node": client["name"],
            "server_node": server["name"],
            "client_type": client["type"],
            "server_type": server["type"],
        }
        return client, server, pair

    definition = MODULES.get(module_id)
    if definition is None:
        raise ModuleCompositionError("The requested module is not in the Manager 2 allowlist.")
    if definition.status != "ready":
        raise ModuleCompositionError(
            definition.integration_note or "The requested module is not ready in this Manager 2 release."
        )
    raise ModuleCompositionError("The requested module has no reviewed composition builder.")


def compose_module_stack(
    module_ids: Sequence[str],
    module_settings: Mapping[str, Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, str]]]:
    """Build paired layer fragments; reverse module order on the Server side."""
    if isinstance(module_ids, (str, bytes)) or not isinstance(module_ids, Sequence) or not module_ids:
        raise ModuleCompositionError("Choose at least one approved module.")
    if not isinstance(module_settings, Mapping):
        raise ModuleCompositionError("Module settings must be a mapping.")
    if any(not isinstance(module_id, str) for module_id in module_ids):
        raise ModuleCompositionError("Module identifiers must be strings.")
    if len(set(module_ids)) != len(module_ids):
        raise ModuleCompositionError("A module cannot appear more than once in the same stack.")
    if set(module_settings) != set(module_ids):
        raise ModuleCompositionError("The module settings do not match the selected module stack.")

    client_layers: list[dict[str, Any]] = []
    server_layers: list[dict[str, Any]] = []
    pair_manifest: list[dict[str, str]] = []
    for module_id in module_ids:
        if module_id not in MODULES:
            raise ModuleCompositionError("The requested module is not in the Manager 2 allowlist.")
        settings = module_settings[module_id]
        if not isinstance(settings, Mapping):
            raise ModuleCompositionError("Each module must receive an object of settings.")
        client_node, server_node, pair = _build_module_pair(module_id, settings)
        client_layers.append(client_node)
        server_layers.append(server_node)
        pair_manifest.append(pair)

    return client_layers, list(reversed(server_layers)), pair_manifest


def linearize_nodes(nodes: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Copy approved node fragments and connect them using deterministic next edges."""
    if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)) or len(nodes) < 2:
        raise ModuleCompositionError("A tunnel chain requires an entry and an exit node.")
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, source in enumerate(nodes):
        if not isinstance(source, Mapping):
            raise ModuleCompositionError("A tunnel node fragment is invalid.")
        node = dict(source)
        name = node.get("name")
        node_type = node.get("type")
        if not isinstance(name, str) or not name or name in seen or not isinstance(node_type, str):
            raise ModuleCompositionError("A tunnel node name or type is invalid.")
        seen.add(name)
        node.pop("next", None)
        if index + 1 < len(nodes):
            next_node = nodes[index + 1]
            if not isinstance(next_node, Mapping) or not isinstance(next_node.get("name"), str):
                raise ModuleCompositionError("The tunnel chain contains an invalid next node.")
            node["next"] = next_node["name"]
        result.append(node)
    return result
