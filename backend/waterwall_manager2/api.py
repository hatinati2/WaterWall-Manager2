"""HTTP API and path-mounted single-admin panel for Manager 2.

Production access is served only below an installer-generated secret path. The
HTTP server is intentionally compatible with direct IP:port access; because
the owner requires HTTP, deployment must restrict source IPs at the network
firewall. The secret URL path is defense-in-depth, not a replacement for login.
"""
from __future__ import annotations

import asyncio
import hmac
import ipaddress
import json
import os
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from waterwall_manager2 import auth
from waterwall_manager2.diagnostics import DiagnosticStore, new_request_id
from waterwall_manager2.pairing import (
    DEFAULT_INVITATION_TTL_SECONDS,
    PairingFoundationError,
    create_pairing_invitation,
    decode_pairing_invitation_code,
    forget_pairing_peer,
    get_pairing_peers,
)
from waterwall_manager2.pairing_transport import (
    MAX_NOISE_MESSAGE_BYTES,
    NOISE_PREFACE,
    NOISE_SUBPROTOCOL,
    PairingTransportError,
    connect_pairing_invitation,
    serve_pairing_session,
)
from waterwall_manager2.core_runtime import CoreRuntime, CoreRuntimeError
from waterwall_manager2.modules.registry import MODULE_ENGINE_VERSION, list_modules
from waterwall_manager2.recipes.registry import (
    DEFAULT_RECIPE_ID,
    build_recipe,
    get_recipe_info,
    list_recipes,
)
from waterwall_manager2.request_security import (
    InvalidHostHeader,
    InvalidOriginHeader,
    RequestSecurityConfigurationError,
    validate_panel_request,
    validate_panel_websocket_request,
)

app = FastAPI(
    title="WaterWall Manager 2 API",
    version="0.2.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

_PUBLIC_AUTH_PATHS = {"/api/health", "/api/auth/status", "/api/auth/login"}
_ALLOWED_ERROR_CODES = {
    "invalid_host",
    "wildcard_destination",
    "invalid_port",
    "invalid_listener_address",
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
    "invalid_module_stack",
    "core_not_configured",
    "core_control_unavailable",
    "core_start_failed",
    "core_stop_failed",
    "core_restart_failed",
    "invalid_core_package",
    "core_apply_failed",
    "core_delete_failed",
}

diagnostics = DiagnosticStore(max_events=500)
_login_failures: dict[str, deque[float]] = defaultdict(deque)
_login_lock = threading.Lock()
_LOGIN_WINDOW_SECONDS = 15 * 60
_LOGIN_MAX_FAILURES = 5
_PAIRING_WS_SEMAPHORE = threading.BoundedSemaphore(8)
_PAIRING_WS_MAX_SECONDS = 30.0


def _development_request(request: Request) -> bool:
    if os.environ.get("WATERWALL_MANAGER2_DEV_MODE") != "1":
        return False
    client_host = request.client.host if request.client else ""
    try:
        return ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        return False


def _login_is_limited(client_ref: str) -> bool:
    now = time.monotonic()
    with _login_lock:
        failures = _login_failures[client_ref]
        while failures and now - failures[0] > _LOGIN_WINDOW_SECONDS:
            failures.popleft()
        return len(failures) >= _LOGIN_MAX_FAILURES


def _record_login_failure(client_ref: str) -> None:
    now = time.monotonic()
    with _login_lock:
        failures = _login_failures[client_ref]
        while failures and now - failures[0] > _LOGIN_WINDOW_SECONDS:
            failures.popleft()
        failures.append(now)


def _clear_login_failures(client_ref: str) -> None:
    with _login_lock:
        _login_failures.pop(client_ref, None)


@app.middleware("http")
async def panel_path_auth_and_headers(request: Request, call_next):
    """Strip the random URL prefix, check Host/Origin, enforce login and CSRF."""
    base_path = auth.get_base_path()
    if base_path is None:
        return JSONResponse(
            {"detail": "The panel is not provisioned. Run the Manager 2 installer."},
            status_code=503,
        )

    incoming_path = request.scope.get("path", "")
    if incoming_path != base_path and not incoming_path.startswith(base_path + "/"):
        return JSONResponse({"detail": "Not found."}, status_code=404)

    if incoming_path == base_path:
        return RedirectResponse(url=f"{base_path}/", status_code=307)

    development = _development_request(request)
    if os.environ.get("WATERWALL_MANAGER2_DEV_MODE") == "1" and not development:
        return JSONResponse({"detail": "Development mode is restricted to loopback clients."}, status_code=403)

    if not development:
        try:
            validate_panel_request(request)
        except RequestSecurityConfigurationError:
            return JSONResponse({"detail": "Panel request security is not configured."}, status_code=503)
        except InvalidHostHeader:
            return JSONResponse({"detail": "Invalid Host header."}, status_code=400)
        except InvalidOriginHeader:
            return JSONResponse({"detail": "Cross-origin request rejected."}, status_code=403)

    # Strip the external path prefix; the internal routes remain stable.
    request.scope["path"] = incoming_path[len(base_path):] or "/"
    request.scope["root_path"] = base_path
    internal_path = request.scope["path"]

    if internal_path.startswith("/api/") and internal_path not in _PUBLIC_AUTH_PATHS:
        if development:
            pass
        elif not auth.auth_ready():
            return JSONResponse({"detail": "Panel authentication is not provisioned."}, status_code=503)
        elif not auth.validate_session(request.cookies.get(auth.SESSION_COOKIE)):
            return JSONResponse({"detail": "Authentication required."}, status_code=401)
        elif request.method not in {"GET", "HEAD", "OPTIONS"} and not auth.csrf_valid(
            request.cookies.get(auth.CSRF_COOKIE),
            request.headers.get("x-csrf-token"),
        ):
            return JSONResponse({"detail": "CSRF validation failed."}, status_code=403)

    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/api/modules")
async def module_catalog() -> dict[str, Any]:
    """Describe Manager 2 modules and recipes without exposing mutable builders."""
    return {
        "engine_version": MODULE_ENGINE_VERSION,
        "modules": list_modules(),
        "recipes": list_recipes(),
    }


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "application": "WaterWall Manager 2", "version": "0.2.0"}


def _pairing_state_directory() -> Path:
    configured = os.environ.get("WATERWALL_MANAGER2_STATE_DIR", "")
    return Path(configured) if configured else Path("/var/lib/waterwall-manager2")


def _panel_http_port() -> int:
    raw = os.environ.get("WATERWALL_MANAGER2_PORT", "")
    try:
        port = int(raw, 10)
    except ValueError:
        raise PairingFoundationError("The installed panel port is not configured.") from None
    if not 1024 <= port <= 65535:
        raise PairingFoundationError("The installed panel port is invalid.")
    return port


@app.post("/api/pairing/invitations")
async def create_pairing_invitation_endpoint(request: Request) -> JSONResponse:
    """Create one short-lived signed invitation for the selected remote role."""
    try:
        raw = await request.body()
        if len(raw) > 4096:
            raise ValueError
        body = json.loads(raw or b"{}")
        if not isinstance(body, dict) or set(body) != {"advertised_host", "remote_role"}:
            raise ValueError
        invitation = await run_in_threadpool(
            create_pairing_invitation,
            _pairing_state_directory(),
            advertised_host=body["advertised_host"],
            panel_port=_panel_http_port(),
            panel_base_path=auth.get_base_path(),
            remote_role=body["remote_role"],
            ttl_seconds=DEFAULT_INVITATION_TTL_SECONDS,
        )
        return JSONResponse({
            "ok": True,
            "code": invitation.code,
            "manager_id": invitation.manager_id,
            "remote_role": invitation.remote_role,
            "fingerprint": invitation.fingerprint,
            "created_at": invitation.created_at,
            "expires_at": invitation.expires_at,
            "endpoint": {
                "host": invitation.endpoint["host"],
                "port": invitation.endpoint["port"],
            },
        })
    except PairingFoundationError as exc:
        return JSONResponse({"ok": False, "detail": str(exc)}, status_code=400)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError, TypeError):
        return JSONResponse(
            {"ok": False, "detail": "Provide a valid advertised address and remote endpoint role."},
            status_code=400,
        )


@app.post("/api/pairing/preview")
async def preview_pairing_invitation(request: Request) -> JSONResponse:
    """Validate a copied invitation without opening a network connection."""
    try:
        raw = await request.body()
        if len(raw) > 128 * 1024:
            raise ValueError
        body = json.loads(raw or b"{}")
        if not isinstance(body, dict) or set(body) != {"code"} or not isinstance(body["code"], str):
            raise ValueError
        decoded = await run_in_threadpool(decode_pairing_invitation_code, body["code"])
        invitation = decoded.invitation
        return JSONResponse({
            "ok": True,
            "manager_id": invitation["manager_id"],
            "fingerprint": decoded.fingerprint,
            "remote_role": invitation["remote_role"],
            "expires_at": invitation["expires_at"],
            "endpoint": {
                "host": invitation["endpoint"]["host"],
                "port": invitation["endpoint"]["port"],
            },
        })
    except PairingFoundationError as exc:
        return JSONResponse({"ok": False, "detail": str(exc)}, status_code=400)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError, TypeError):
        return JSONResponse(
            {"ok": False, "detail": "Enter a valid Manager 2 connection code."},
            status_code=400,
        )


@app.post("/api/pairing/connect")
async def connect_pairing_invitation_endpoint(request: Request) -> JSONResponse:
    """Connect to the invitation owner and exchange only signed public identities."""
    try:
        raw = await request.body()
        if len(raw) > 128 * 1024:
            raise ValueError
        body = json.loads(raw or b"{}")
        if (
            not isinstance(body, dict)
            or set(body) != {"code", "expected_fingerprint"}
            or not isinstance(body["code"], str)
            or not isinstance(body["expected_fingerprint"], str)
        ):
            raise ValueError
        decoded = await run_in_threadpool(decode_pairing_invitation_code, body["code"])
        if not hmac.compare_digest(decoded.fingerprint, body["expected_fingerprint"]):
            return JSONResponse(
                {"ok": False, "detail": "The inviter fingerprint does not match your confirmation."},
                status_code=409,
            )
        peer = await run_in_threadpool(
            connect_pairing_invitation,
            _pairing_state_directory(),
            decoded,
            expected_fingerprint=body["expected_fingerprint"],
        )
        return JSONResponse({
            "ok": True,
            "peer": {
                "manager_id": peer.manager_id,
                "fingerprint": peer.fingerprint,
                "local_role": peer.local_role,
                "peer_role": peer.peer_role,
                "paired_at": peer.paired_at,
            },
        })
    except PairingFoundationError as exc:
        return JSONResponse({"ok": False, "detail": str(exc)}, status_code=400)
    except PairingTransportError:
        return JSONResponse(
            {"ok": False, "detail": "The secure pairing exchange could not be completed. Create a fresh invitation and try again."},
            status_code=502,
        )
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError, TypeError):
        return JSONResponse(
            {"ok": False, "detail": "Provide a valid connection code and confirmed fingerprint."},
            status_code=400,
        )


@app.get("/api/pairing/peers")
async def list_pairing_peers_endpoint() -> dict[str, Any]:
    """List only verified public peer identities and their local endpoint roles."""
    try:
        peers = await run_in_threadpool(get_pairing_peers, _pairing_state_directory())
        return {
            "peers": [
                {
                    "manager_id": peer.manager_id,
                    "fingerprint": peer.fingerprint,
                    "local_role": peer.local_role,
                    "peer_role": peer.peer_role,
                    "paired_at": peer.paired_at,
                }
                for peer in peers
            ]
        }
    except PairingFoundationError:
        return JSONResponse(
            {"detail": "The paired server identity registry is unavailable."},
            status_code=503,
        )


@app.delete("/api/pairing/peers/{manager_id}")
async def forget_pairing_peer_endpoint(manager_id: str) -> JSONResponse:
    """Forget a paired public identity from this Manager installation only."""
    try:
        removed = await run_in_threadpool(
            forget_pairing_peer,
            _pairing_state_directory(),
            manager_id,
        )
        if not removed:
            return JSONResponse(
                {"ok": False, "detail": "The paired server identity was not found on this installation."},
                status_code=404,
            )
        return JSONResponse({"ok": True})
    except PairingFoundationError as exc:
        return JSONResponse({"ok": False, "detail": str(exc)}, status_code=400)


@app.websocket("/{full_path:path}")
async def pairing_websocket_endpoint(websocket: WebSocket, full_path: str) -> None:
    """Accept only the invitation-bound Noise route beneath the private panel path."""
    base_path = auth.get_base_path()
    expected_path = f"{base_path}/api/pairing/transport" if base_path else ""
    if not base_path or websocket.scope.get("path") != expected_path:
        await websocket.close(code=1008)
        return
    if NOISE_SUBPROTOCOL not in websocket.scope.get("subprotocols", []):
        await websocket.close(code=1002)
        return

    if os.environ.get("WATERWALL_MANAGER2_DEV_MODE") == "1":
        try:
            client_host = websocket.client.host if websocket.client else ""
            if not ipaddress.ip_address(client_host).is_loopback:
                await websocket.close(code=1008)
                return
        except ValueError:
            await websocket.close(code=1008)
            return
    else:
        try:
            validate_panel_websocket_request(websocket.scope)
        except (RequestSecurityConfigurationError, InvalidHostHeader, InvalidOriginHeader):
            await websocket.close(code=1008)
            return

    if not _PAIRING_WS_SEMAPHORE.acquire(blocking=False):
        await websocket.close(code=1013)
        return

    await websocket.accept(subprotocol=NOISE_SUBPROTOCOL)

    async def receive_binary_frame() -> bytes:
        message = await websocket.receive()
        if message.get("type") == "websocket.disconnect":
            raise PairingTransportError("The remote Manager closed the pairing connection.")
        data = message.get("bytes")
        if not isinstance(data, bytes) or not data or len(data) > MAX_NOISE_MESSAGE_BYTES:
            raise PairingTransportError("The pairing frame is invalid or too large.")
        return data

    async def send_binary_frame(data: bytes) -> None:
        if not isinstance(data, bytes) or not data or len(data) > MAX_NOISE_MESSAGE_BYTES:
            raise PairingTransportError("The pairing frame is invalid or too large.")
        await websocket.send_bytes(data)

    try:
        initial = await asyncio.wait_for(receive_binary_frame(), timeout=12.0)
        if len(initial) != len(NOISE_PREFACE) + 32 or not initial.startswith(NOISE_PREFACE):
            raise PairingTransportError("The pairing preface is invalid.")
        invitation_id = initial[len(NOISE_PREFACE):]
        await asyncio.wait_for(
            serve_pairing_session(
                _pairing_state_directory(),
                invitation_id,
                receive_frame=receive_binary_frame,
                send_frame=send_binary_frame,
            ),
            timeout=_PAIRING_WS_MAX_SECONDS,
        )
        await websocket.close(code=1000)
    except (PairingFoundationError, PairingTransportError, asyncio.TimeoutError, WebSocketDisconnect):
        await websocket.close(code=1008)
    except Exception:
        await websocket.close(code=1011)
    finally:
        _PAIRING_WS_SEMAPHORE.release()


@app.get("/api/auth/status")
async def auth_status(request: Request) -> dict[str, Any]:
    development = _development_request(request)
    authenticated = development or auth.validate_session(request.cookies.get(auth.SESSION_COOKIE))
    state = auth.public_auth_state(authenticated=authenticated)
    if authenticated and not development:
        state["csrf_token"] = request.cookies.get(auth.CSRF_COOKIE)
    state["development_bypass"] = development
    return state


@app.post("/api/auth/login")
async def auth_login(request: Request) -> JSONResponse:
    if not auth.auth_ready():
        return JSONResponse({"detail": "Panel authentication is not provisioned."}, status_code=503)

    client_host = request.client.host if request.client else "unknown"
    try:
        client_ref = auth.login_client_ref(client_host)
    except RuntimeError:
        return JSONResponse({"detail": "Panel authentication is not provisioned."}, status_code=503)

    if _login_is_limited(client_ref):
        return JSONResponse({"detail": "Too many login attempts. Try again later."}, status_code=429)

    try:
        raw = await request.body()
        if len(raw) > 4096:
            raise ValueError
        body = json.loads(raw or b"{}")
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
        return JSONResponse({"detail": "The login request must be valid JSON."}, status_code=400)

    username = body.get("username") if isinstance(body, dict) else None
    password = body.get("password") if isinstance(body, dict) else None
    if not isinstance(username, str) or not isinstance(password, str) or not auth.verify_credentials(username, password):
        _record_login_failure(client_ref)
        return JSONResponse({"detail": "Invalid username or password."}, status_code=401)

    _clear_login_failures(client_ref)
    session, csrf = auth.issue_session()
    cookie_path = f"{auth.get_base_path()}/"
    response = JSONResponse({"authenticated": True, "csrf_token": csrf})
    response.set_cookie(
        auth.SESSION_COOKIE,
        session,
        max_age=auth.SESSION_TTL_SECONDS,
        httponly=True,
        secure=False,
        samesite="strict",
        path=cookie_path,
    )
    response.set_cookie(
        auth.CSRF_COOKIE,
        csrf,
        max_age=auth.SESSION_TTL_SECONDS,
        httponly=False,
        secure=False,
        samesite="strict",
        path=cookie_path,
    )
    return response


@app.post("/api/auth/logout")
async def auth_logout() -> JSONResponse:
    response = JSONResponse({"authenticated": False})
    cookie_path = f"{auth.get_base_path()}/"
    response.delete_cookie(auth.SESSION_COOKIE, path=cookie_path, httponly=True, samesite="strict")
    response.delete_cookie(auth.CSRF_COOKIE, path=cookie_path, httponly=False, samesite="strict")
    return response


@app.get("/api/core/status")
async def core_status() -> dict[str, Any]:
    """Report the pinned Core release and its locally managed service state."""
    manifest_path = Path(
        os.environ.get(
            "WATERWALL_MANAGER2_CORE_MANIFEST",
            "/opt/waterwall-manager2/core/manifest.json",
        )
    )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        runtime_status = await run_in_threadpool(CoreRuntime().status)
        return {"installed": False, **runtime_status}

    digest = manifest.get("sha256") if isinstance(manifest, dict) else None
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version") != 1
        or not isinstance(manifest.get("version"), str)
        or not isinstance(manifest.get("release"), str)
        or manifest.get("architecture") not in {"linux-x64", "linux-arm64"}
        or manifest.get("checksum_verified") is not True
        or not isinstance(digest, str)
        or len(digest) != 64
        or any(character not in "0123456789abcdef" for character in digest)
    ):
        return {"installed": False, **CoreRuntime().status()}

    runtime_status = await run_in_threadpool(CoreRuntime().status)
    return {
        "installed": True,
        "version": manifest["version"],
        "release": manifest["release"],
        "architecture": manifest["architecture"],
        "checksum_verified": True,
        **runtime_status,
    }


@app.get("/api/core/managed-tunnel")
async def core_managed_tunnel() -> dict[str, Any]:
    """Return safe editable fields for this panel's current local tunnel."""
    tunnel = await run_in_threadpool(CoreRuntime().read_managed_tunnel)
    return {"configured": tunnel is not None, "tunnel": tunnel}


@app.post("/api/core/delete")
async def core_delete_configuration(request: Request) -> JSONResponse:
    """Stop Core and remove only this panel's locally managed tunnel files."""
    request_id = new_request_id()
    try:
        raw = await request.body()
        if len(raw) > 1024:
            raise ValueError
        body = json.loads(raw or b"{}")
        if not isinstance(body, dict) or body:
            raise ValueError

        deleted = await run_in_threadpool(CoreRuntime().delete_configuration)
        tunnel = deleted["tunnel"]
        recipe_id = tunnel.get("recipe_id")
        diagnostics.record(
            "CORE_CONFIGURATION_DELETED",
            request_id=request_id,
            recipe_id=recipe_id,
            stage="configuration",
        )
        return JSONResponse({
            "ok": True,
            "request_id": request_id,
            "deleted": True,
            "core": deleted["status"],
        })
    except CoreRuntimeError as exc:
        diagnostics.record(
            "CORE_CONFIGURATION_DELETE_FAILED",
            request_id=request_id,
            recipe_id=None,
            stage="configuration",
            error_code=exc.code,
        )
        status_code = 409 if exc.code == "core_not_configured" else 503
        return JSONResponse(
            {
                "ok": False,
                "request_id": request_id,
                "errors": [{
                    "field": "tunnel",
                    "code": exc.code,
                    "message": (
                        "There is no valid Manager 2 tunnel configuration to remove."
                        if exc.code == "core_not_configured"
                        else "Manager 2 could not safely stop Core and remove the local tunnel configuration. The previous configuration was restored where possible."
                    ),
                }],
            },
            status_code=status_code,
        )
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return JSONResponse(
            {
                "ok": False,
                "request_id": request_id,
                "errors": [{
                    "field": "request",
                    "code": "invalid_request",
                    "message": "The delete request must be an empty JSON object.",
                }],
            },
            status_code=400,
        )


@app.post("/api/core/apply")
async def core_apply(request: Request) -> JSONResponse:
    """Generate an allowlisted recipe pair, apply the selected side, and start Core."""
    request_id = new_request_id()
    started = time.monotonic()
    diagnostic_recipe_id: str | None = None
    try:
        raw = await request.body()
        if len(raw) > 16_384:
            raise ValueError
        body = json.loads(raw or b"{}")
        if not isinstance(body, dict):
            raise ValueError
        local_role = body.pop("local_role", None)
        recipe_id = body.pop("recipe_id", DEFAULT_RECIPE_ID)
        if not isinstance(local_role, str) or local_role not in {"client", "server"}:
            raise CoreRuntimeError("invalid_core_package")
        if not isinstance(recipe_id, str) or not recipe_id or len(recipe_id) > 128:
            raise CoreRuntimeError("invalid_core_package")
        recipe_info = get_recipe_info(recipe_id)
        diagnostic_recipe_id = recipe_info["id"] if recipe_info is not None else "unknown"
        result = build_recipe(recipe_id, body)
        if not result.get("ok"):
            error = (result.get("errors") or [{}])[0]
            code = error.get("code") if isinstance(error, dict) else "invalid_request"
            if code not in _ALLOWED_ERROR_CODES:
                code = "invalid_request"
            diagnostics.record(
                "RECIPE_BUILD_REJECTED",
                request_id=request_id,
                recipe_id=diagnostic_recipe_id,
                stage="input",
                error_code=code,
            )
            result["request_id"] = request_id
            return JSONResponse(result, status_code=200)

        configs = {
            side: result["configs"][side]["config"]
            for side in ("client", "server")
        }
        applied = await run_in_threadpool(
            CoreRuntime().apply_pair,
            configs,
            local_role=local_role,
            recipe_id=recipe_id,
        )
        result["request_id"] = request_id
        result["local_role"] = local_role
        result["peer_package"] = applied["peer_package"]
        result["core"] = applied["status"]
        # A systemd-active process is not proof of a protocol handshake or
        # real application traffic. Keep those evidence levels distinct.
        result["validation"]["exact_binary_config_acceptance"] = "not_proven"
        result["validation"]["service_startup"] = "systemd_active"
        result["validation"]["protocol_handshake"] = "not_checked"
        result["validation"]["application_traffic"] = "not_checked"
        result["runtime_validation_required"] = True
        result["warnings"].append(
            "The local Core systemd service is active. Verify a real application connection through both endpoints before treating the tunnel as operational."
        )
        diagnostics.record(
            "CONFIG_ACCEPTANCE_NOT_CHECKED",
            request_id=request_id,
            recipe_id=diagnostic_recipe_id,
            stage="config-acceptance",
        )
        diagnostics.record(
            "CORE_CONFIGURATION_APPLIED",
            request_id=request_id,
            recipe_id=diagnostic_recipe_id,
            stage="service-startup",
            duration_ms=max(0, int((time.monotonic() - started) * 1000)),
        )
        return JSONResponse(result)
    except CoreRuntimeError as exc:
        diagnostics.record(
            "CORE_SERVICE_OPERATION_FAILED",
            request_id=request_id,
            recipe_id=diagnostic_recipe_id,
            stage="service-startup",
            error_code=exc.code,
        )
        return JSONResponse(
            {
                "ok": False,
                "request_id": request_id,
                "errors": [{
                    "field": "core",
                    "code": exc.code,
                    "message": "Manager 2 could not apply and start the local Core service. Open Logs & Diagnostics for the operation code.",
                }],
                "configs": None,
                "warnings": [],
            },
            status_code=503,
        )
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return JSONResponse(
            {
                "ok": False,
                "request_id": request_id,
                "errors": [{
                    "field": "request",
                    "code": "invalid_request",
                    "message": "The request must be valid JSON and must not exceed 16384 bytes.",
                }],
                "configs": None,
                "warnings": [],
            },
            status_code=400,
        )


@app.post("/api/core/import")
async def core_import(request: Request) -> JSONResponse:
    """Import a peer package generated by Manager 2; reject arbitrary Core JSON."""
    request_id = new_request_id()
    try:
        raw = await request.body()
        if len(raw) > 65_536:
            raise ValueError
        body = json.loads(raw or b"{}")
        if not isinstance(body, dict) or set(body) != {"package"}:
            raise ValueError
        imported = await run_in_threadpool(CoreRuntime().import_package, body["package"])
        imported_recipe_id = imported["status"].get("recipe_id") or "unknown"
        diagnostics.record(
            "CORE_CONFIGURATION_APPLIED",
            request_id=request_id,
            recipe_id=imported_recipe_id,
            stage="package-import",
        )
        return JSONResponse({
            "ok": True,
            "request_id": request_id,
            "local_role": imported["local_role"],
            "peer_package": imported["peer_package"],
            "core": imported["status"],
        })
    except CoreRuntimeError as exc:
        diagnostics.record(
            "CORE_CONFIGURATION_REJECTED",
            request_id=request_id,
            recipe_id=None,
            stage="package-import",
            error_code=exc.code,
        )
        return JSONResponse(
            {
                "ok": False,
                "request_id": request_id,
                "errors": [{
                    "field": "package",
                    "code": exc.code,
                    "message": "The configuration package is not a valid Manager 2 partner package.",
                }],
            },
            status_code=400,
        )
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return JSONResponse(
            {
                "ok": False,
                "request_id": request_id,
                "errors": [{
                    "field": "package",
                    "code": "invalid_core_package",
                    "message": "The configuration package must be valid JSON and must not exceed 65536 bytes.",
                }],
            },
            status_code=400,
        )


@app.post("/api/core/action")
async def core_action(request: Request) -> JSONResponse:
    """Run one of the fixed Core service operations."""
    request_id = new_request_id()
    try:
        raw = await request.body()
        if len(raw) > 1024:
            raise ValueError
        body = json.loads(raw or b"{}")
        if not isinstance(body, dict) or set(body) != {"action"}:
            raise ValueError
        action = body["action"]
        result = await run_in_threadpool(CoreRuntime().perform_action, action)
        event_codes = {
            "start": "CORE_SERVICE_STARTED",
            "stop": "CORE_SERVICE_STOPPED",
            "restart": "CORE_SERVICE_RESTARTED",
        }
        diagnostics.record(
            event_codes[action],
            request_id=request_id,
            recipe_id="tcp.encrypted-forward",
            stage="service-control",
        )
        return JSONResponse({"ok": True, "request_id": request_id, "core": result})
    except CoreRuntimeError as exc:
        diagnostics.record(
            "CORE_SERVICE_OPERATION_FAILED",
            request_id=request_id,
            recipe_id="tcp.encrypted-forward",
            stage="service-control",
            error_code=exc.code,
        )
        return JSONResponse(
            {
                "ok": False,
                "request_id": request_id,
                "errors": [{
                    "field": "core",
                    "code": exc.code,
                    "message": "The local Core service operation could not be completed.",
                }],
            },
            status_code=503,
        )
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return JSONResponse(
            {
                "ok": False,
                "request_id": request_id,
                "errors": [{
                    "field": "action",
                    "code": "invalid_request",
                    "message": "Choose one supported Core service action.",
                }],
            },
            status_code=400,
        )


@app.get("/api/core/peer-package")
async def core_peer_package() -> JSONResponse:
    """Return the validated configuration package for the other endpoint."""
    package = await run_in_threadpool(CoreRuntime().read_peer_package)
    if package is None:
        return JSONResponse({"detail": "No peer configuration package is available."}, status_code=404)
    return JSONResponse(package)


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


@app.post("/api/recipes/{recipe_id}/build")
async def build_recipe_endpoint(recipe_id: str, request: Request) -> JSONResponse:
    started = time.monotonic()
    request_id = new_request_id()
    diagnostics.record(
        "RECIPE_BUILD_STARTED",
        request_id=request_id,
        recipe_id=(recipe_id if get_recipe_info(recipe_id) is not None else "unknown"),
        stage="generate-pair",
    )

    try:
        raw_body = await request.body()
        if len(raw_body) > 16_384:
            raise ValueError
        body = json.loads(raw_body or b"{}")
        if not isinstance(body, dict):
            body = None

        result = build_recipe(recipe_id, body)
        duration_ms = max(0, int((time.monotonic() - started) * 1000))
        result["request_id"] = request_id

        if result.get("ok") is True:
            diagnostics.record(
                "RECIPE_BUILD_SUCCEEDED",
                request_id=request_id,
                recipe_id=(recipe_id if get_recipe_info(recipe_id) is not None else "unknown"),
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
                "invalid_module_stack",
                "invalid_generated_graph",
                "duplicate_node",
                "invalid_chain_end",
                "broken_chain",
            } else "input"
            diagnostics.record(
                "RECIPE_BUILD_REJECTED",
                request_id=request_id,
                recipe_id=(recipe_id if get_recipe_info(recipe_id) is not None else "unknown"),
                stage=stage,
                error_code=error_code,
                duration_ms=duration_ms,
            )

        return JSONResponse(result, status_code=200)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        diagnostics.record(
            "RECIPE_BUILD_REJECTED",
            request_id=request_id,
            recipe_id=(recipe_id if get_recipe_info(recipe_id) is not None else "unknown"),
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
            recipe_id=(recipe_id if get_recipe_info(recipe_id) is not None else "unknown"),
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


@app.get("/{full_path:path}")
async def panel_files(full_path: str) -> Any:
    """Serve the built SPA and static assets beneath the external secret path."""
    configured = os.environ.get("WATERWALL_MANAGER2_FRONTEND_DIR", "")
    frontend_dir = (
        Path(configured).resolve()
        if configured
        else Path(__file__).resolve().parents[2] / "frontend" / "dist"
    )
    index_file = frontend_dir / "index.html"
    if not index_file.is_file():
        return JSONResponse({"detail": "Panel frontend is not installed."}, status_code=404)

    if full_path == "api" or full_path.startswith("api/"):
        return JSONResponse({"detail": "Not found."}, status_code=404)

    requested = (frontend_dir / full_path).resolve()
    try:
        requested.relative_to(frontend_dir)
    except ValueError:
        return JSONResponse({"detail": "Not found."}, status_code=404)

    if full_path and requested.is_file():
        return FileResponse(requested)
    return FileResponse(index_file)
