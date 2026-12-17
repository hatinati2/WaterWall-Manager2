"""Local-first HTTP API for the Manager 2 development panel.

This early panel API is intentionally restricted to loopback clients. It is
not a remotely deployable production API and must sit behind authentication,
CSRF protection, secure session handling, and an explicit host-ownership model
before remote access or deployment operations are added.
"""
from __future__ import annotations

import ipaddress
import json
import time
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from waterwall_manager2.diagnostics import DiagnosticStore, new_request_id
from waterwall_manager2.recipes.registry import build_recipe

app = FastAPI(
    title="WaterWall Manager 2 API",
    version="0.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

_ALLOWED_ORIGINS = {
    "http://127.0.0.1:5173",
    "http://localhost:5173",
}
_ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1"}
_ALLOWED_ERROR_CODES = {
    "invalid_host",
    "wildcard_destination",
    "invalid_port",
    "unknown_field",
    "invalid_request",
    "invalid_generated_graph",
    "duplicate_node",
    "invalid_chain_end",
    "broken_chain",
    "pair_mismatch",
    "secret_generation_failed",
    "salt_generation_failed",
    "unsupported_recipe",
}

diagnostics = DiagnosticStore(max_events=500)


app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(_ALLOWED_ORIGINS),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def local_only_and_no_cache(request: Request, call_next):
    """Reject non-loopback requests and prevent browser/proxy caching."""
    host = request.url.hostname
    if host not in _ALLOWED_HOSTS:
        return JSONResponse({"detail": "Local access only."}, status_code=403)

    client_host = request.client.host if request.client else ""
    try:
        is_loopback = ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        is_loopback = False
    if not is_loopback:
        return JSONResponse({"detail": "Local access only."}, status_code=403)

    origin = request.headers.get("origin")
    if origin and origin not in _ALLOWED_ORIGINS:
        return JSONResponse({"detail": "Origin is not allowed."}, status_code=403)

    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return response


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "application": "WaterWall Manager 2"}


@app.get("/api/logs")
async def list_logs(level: str | None = None, limit: int = 100) -> dict[str, Any]:
    try:
        events = diagnostics.list_events(level=level, limit=limit)
    except ValueError:
        return JSONResponse(
            {"detail": "Invalid log filter. Check the severity and limit values."},
            status_code=400,
        )
    return {"events": events, "count": len(events)}


@app.get("/api/logs/export")
async def export_logs() -> dict[str, Any]:
    diagnostics.record("DIAGNOSTICS_EXPORTED", stage="log-export")
    return diagnostics.export_bundle(limit=200)


@app.post("/api/recipes/tcp.encrypted-forward/build")
async def build_tcp_encrypted_forward(request: Request) -> JSONResponse:
    started = time.monotonic()
    request_id = new_request_id()
    diagnostics.record(
        "RECIPE_BUILD_STARTED",
        request_id=request_id,
        recipe_id="tcp.encrypted-forward",
        stage="generate-pair",
    )

    try:
        raw_body = await request.body()
        if len(raw_body) > 16_384:
            raise ValueError("Request body exceeds the allowed size.")
        body = json.loads(raw_body or b"{}")
        if not isinstance(body, dict):
            body = None

        result = build_recipe("tcp.encrypted-forward", body)
        duration_ms = max(0, int((time.monotonic() - started) * 1000))
        result["request_id"] = request_id

        if result.get("ok") is True:
            diagnostics.record(
                "RECIPE_BUILD_SUCCEEDED",
                request_id=request_id,
                recipe_id="tcp.encrypted-forward",
                stage="generate-pair",
                duration_ms=duration_ms,
            )
        else:
            errors = result.get("errors") or []
            error_code = errors[0].get("code") if isinstance(errors[0], dict) else None
            if error_code not in _ALLOWED_ERROR_CODES:
                error_code = "invalid_request"
            stage = "pair-validation" if error_code in {
                "pair_mismatch",
                "invalid_generated_graph",
                "duplicate_node",
                "invalid_chain_end",
                "broken_chain",
            } else "input"
            diagnostics.record(
                "RECIPE_BUILD_REJECTED",
                request_id=request_id,
                recipe_id="tcp.encrypted-forward",
                stage=stage,
                error_code=error_code,
                duration_ms=duration_ms,
            )

        return JSONResponse(result, status_code=200, headers={"Cache-Control": "no-store"})
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        diagnostics.record(
            "RECIPE_BUILD_REJECTED",
            request_id=request_id,
            recipe_id="tcp.encrypted-forward",
            stage="input",
            error_code="invalid_request",
        )
        return JSONResponse(
            {
                "ok": False,
                "request_id": request_id,
                "errors": [{
                    "field": "request",
                    "code": "invalid_request",
                    "message": "The request body must be valid JSON and must not exceed 16384 bytes.",
                }],
                "configs": None,
                "warnings": [],
            },
            status_code=400,
        )
    except Exception as exc:
        diagnostics.record(
            "UNEXPECTED_ERROR",
            request_id=request_id,
            recipe_id="tcp.encrypted-forward",
            stage="generate-pair",
            error_code="unexpected_error",
            exception=exc,
        )
        return JSONResponse(
            {
                "ok": False,
                "request_id": request_id,
                "errors": [{
                    "field": "request",
                    "code": "unexpected_error",
                    "message": "The build failed unexpectedly. Open Logs & Diagnostics and share the Request ID with support.",
                }],
                "configs": None,
                "warnings": [],
            },
            status_code=500,
        )
