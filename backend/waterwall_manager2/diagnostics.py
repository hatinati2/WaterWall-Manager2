"""Structured, secret-safe diagnostics for WaterWall Manager 2.

Only registered event codes and allowlisted metadata are accepted. Raw
configuration objects, user messages, exception strings, credentials, and
arbitrary context are intentionally not part of this logging API.
"""
from __future__ import annotations

import re
import secrets
import threading
import uuid
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

EVENTS: dict[str, tuple[str, str, str]] = {
    "APP_STARTED": ("INFO", "app", "Application started."),
    "RECIPE_BUILD_STARTED": ("INFO", "recipe-engine", "Recipe generation started."),
    "RECIPE_BUILD_SUCCEEDED": ("INFO", "recipe-engine", "Recipe generation completed."),
    "RECIPE_BUILD_REJECTED": ("WARNING", "validator", "Recipe input did not pass validation."),
    "RECIPE_BUILD_FAILED": ("ERROR", "recipe-engine", "Recipe generation failed."),
    "CONFIG_VALIDATION_FAILED": ("ERROR", "validator", "Generated configuration validation failed."),
    "CORE_CAPABILITY_UNKNOWN": ("WARNING", "runtime", "Installed Core capabilities have not been verified."),
    "CONFIG_ACCEPTANCE_NOT_CHECKED": ("INFO", "runtime", "Exact-binary configuration acceptance has not been checked."),
    "API_REQUEST_FAILED": ("ERROR", "api", "An API request failed."),
    "UNEXPECTED_ERROR": ("ERROR", "app", "An unexpected application error occurred."),
    "DIAGNOSTICS_EXPORTED": ("INFO", "diagnostics", "A sanitized diagnostics report was exported."),
    "CORE_CONFIGURATION_APPLIED": ("INFO", "runtime", "A validated tunnel configuration was applied to the local Core service."),
    "CORE_CONFIGURATION_REJECTED": ("WARNING", "runtime", "A tunnel configuration package was rejected."),
    "CORE_CONFIGURATION_DELETED": ("INFO", "runtime", "The locally managed tunnel configuration was deleted."),
    "CORE_CONFIGURATION_DELETE_FAILED": ("ERROR", "runtime", "The locally managed tunnel configuration could not be deleted safely."),
    "CORE_SERVICE_STARTED": ("INFO", "runtime", "The local WaterWall Core service was started."),
    "CORE_SERVICE_STOPPED": ("INFO", "runtime", "The local WaterWall Core service was stopped."),
    "CORE_SERVICE_RESTARTED": ("INFO", "runtime", "The local WaterWall Core service was restarted."),
    "CORE_SERVICE_OPERATION_FAILED": ("ERROR", "runtime", "The local WaterWall Core service operation failed."),
}

_REQUEST_ID = re.compile(r"^[a-f0-9]{16,32}$")
_EXCEPTION_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.]{0,79}$")
_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
_ALLOWED_RECIPE_IDS = frozenset({
    "tcp.encrypted-forward",
    "tcp.mux-encrypted-forward",
    "udp.encrypted-forward",
})
_ALLOWED_STAGES = frozenset({
    "input",
    "generate-pair",
    "graph-validation",
    "pair-validation",
    "runtime-probe",
    "config-acceptance",
    "service-startup",
    "handshake",
    "traffic",
    "log-export",
    "configuration",
    "service-control",
    "package-import",
    "request",
})
_ALLOWED_ERROR_CODES = frozenset({
    "invalid_host",
    "invalid_listener_address",
    "invalid_port",
    "required",
    "unsupported_recipe",
    "secret_generation_failed",
    "salt_generation_failed",
    "pair_mismatch",
    "graph_invalid",
    "schema_invalid",
    "request_failed",
    "timeout",
    "core_capability_unknown",
    "config_rejected",
    "service_start_failed",
    "handshake_failed",
    "traffic_failed",
    "unexpected_error",
    "core_control_unavailable",
    "core_not_configured",
    "core_start_failed",
    "core_stop_failed",
    "core_restart_failed",
    "invalid_core_package",
    "core_apply_failed",
    "core_delete_failed",
    "wildcard_destination",
    "unknown_field",
    "invalid_request",
    "invalid_generated_graph",
    "duplicate_node",
    "invalid_chain_end",
    "broken_chain",
    "invalid_module_stack",
})


def new_request_id() -> str:
    """Create a non-secret correlation ID suitable for support conversations."""
    return secrets.token_hex(8)


def _optional_id(value: Any, field: str, pattern: re.Pattern[str]) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"{field} must be a short, safe identifier.")
    return value


class DiagnosticStore:
    """Thread-safe bounded event store; records contain no raw user payloads."""

    def __init__(self, max_events: int = 500) -> None:
        if type(max_events) is not int or not 1 <= max_events <= 10_000:
            raise ValueError("max_events must be an integer from 1 to 10000.")
        self._events: deque[dict[str, Any]] = deque(maxlen=max_events)
        self._lock = threading.Lock()

    def record(
        self,
        event_code: str,
        *,
        request_id: str | None = None,
        recipe_id: str | None = None,
        stage: str | None = None,
        error_code: str | None = None,
        exception: BaseException | None = None,
        duration_ms: int | None = None,
    ) -> dict[str, Any]:
        """Record one registered event with strictly allowlisted metadata."""
        definition = EVENTS.get(event_code)
        if definition is None:
            raise ValueError("Unknown diagnostic event code.")

        level, component, message = definition
        safe_request_id = _optional_id(request_id, "request_id", _REQUEST_ID)
        if safe_request_id is None:
            safe_request_id = new_request_id()
        if recipe_id is not None and recipe_id not in _ALLOWED_RECIPE_IDS:
            raise ValueError("recipe_id is not in the registered recipe allowlist.")
        if stage is not None and stage not in _ALLOWED_STAGES:
            raise ValueError("stage is not in the registered diagnostic stage allowlist.")
        if error_code is not None and error_code not in _ALLOWED_ERROR_CODES:
            raise ValueError("error_code is not in the registered diagnostic code allowlist.")
        safe_recipe_id = recipe_id
        safe_stage = stage
        safe_error_code = error_code

        exception_type: str | None = None
        if exception is not None:
            candidate = type(exception).__name__
            exception_type = candidate if _EXCEPTION_NAME.fullmatch(candidate) else "Exception"

        if duration_ms is not None and (type(duration_ms) is not int or not 0 <= duration_ms <= 86_400_000):
            raise ValueError("duration_ms must be an integer from 0 to 86400000.")

        event: dict[str, Any] = {
            "event_id": uuid.uuid4().hex,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "level": level,
            "component": component,
            "event_code": event_code,
            "message": message,
            "request_id": safe_request_id,
        }
        for key, value in (
            ("recipe_id", safe_recipe_id),
            ("stage", safe_stage),
            ("error_code", safe_error_code),
            ("exception_type", exception_type),
            ("duration_ms", duration_ms),
        ):
            if value is not None:
                event[key] = value

        with self._lock:
            self._events.append(event)
        return deepcopy(event)

    def list_events(self, *, level: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """Return newest-first event copies, optionally filtered by severity."""
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("limit must be an integer from 1 to 500.")
        if level is not None and level not in _LEVELS:
            raise ValueError("Unsupported log level.")

        with self._lock:
            events = list(self._events)
        if level is not None:
            events = [event for event in events if event["level"] == level]
        return deepcopy(list(reversed(events[-limit:])))

    def export_bundle(self, *, limit: int = 200) -> dict[str, Any]:
        """Build a support bundle without host addresses, configs, or secrets."""
        events = self.list_events(limit=limit)
        return {
            "schema_version": "1.0",
            "application": "WaterWall Manager 2",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "event_count": len(events),
            "events": events,
            "privacy": {
                "includes_raw_configuration": False,
                "includes_credentials_or_private_keys": False,
                "includes_server_addresses": False,
                "includes_exception_messages": False,
                "note": "The report contains registered diagnostic events and allowlisted metadata only.",
            },
        }

    def clear(self) -> int:
        """Clear in-memory diagnostics and return the number of removed events."""
        with self._lock:
            count = len(self._events)
            self._events.clear()
        return count
