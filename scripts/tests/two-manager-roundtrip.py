#!/usr/bin/env python3
"""Exercise two independent Manager 2 HTTP panels and two real Core processes.

This test runs only on the disposable Ubuntu installer-smoke runner. Panel A is
the normal installed service with its root-owned Unix-socket controller. Panel B
is a second unprivileged HTTP process with isolated authentication/runtime state
and a test-only process controller that launches the official Core binary.
Both Core processes carry a byte-exact TCP payload over loopback.
"""
from __future__ import annotations

import base64
import http.cookiejar
import json
import os
import pwd
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


class TestFailure(RuntimeError):
    pass


def fail(message: str) -> None:
    raise TestFailure(message)


def free_port(used: set[int]) -> int:
    for _ in range(30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            candidate = int(probe.getsockname()[1])
        if candidate >= 1024 and candidate not in used:
            used.add(candidate)
            return candidate
    fail("Could not allocate distinct loopback ports for the two-panel test.")
    raise AssertionError("unreachable")


def load_cookie_header(path: Path) -> str:
    cookies = http.cookiejar.MozillaCookieJar(str(path))
    try:
        cookies.load(ignore_discard=True, ignore_expires=True)
    except (OSError, http.cookiejar.LoadError):
        fail("Could not load the first panel's protected CI session.")
    values = [f"{cookie.name}={cookie.value}" for cookie in cookies]
    if not values:
        fail("The first panel's session cookie was not found.")
    return "; ".join(values)


def request_json(
    base_url: str,
    cookie_header: str,
    origin: str,
    csrf: str | None,
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    expected_status: int = 200,
) -> dict[str, Any]:
    headers = {
        "Origin": origin,
        "Cookie": cookie_header,
        "Accept": "application/json",
    }
    data = None
    if body is not None:
        data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        headers["Content-Type"] = "application/json"
        if csrf:
            headers["X-CSRF-Token"] = csrf
    request = urllib.request.Request(
        base_url + path,
        data=data,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            status = response.status
            raw = response.read()
    except urllib.error.HTTPError as error:
        status = error.code
        raw = error.read()
    except (OSError, TimeoutError):
        fail("A Manager 2 panel did not answer an integration-test request.")
    if status != expected_status:
        fail("A Manager 2 panel returned an unexpected HTTP status.")
    if expected_status == 401:
        return {}
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        fail("A Manager 2 panel returned invalid JSON.")
    if not isinstance(payload, dict):
        fail("A Manager 2 panel returned an invalid response object.")
    return payload


def login_panel(base_url: str, origin: str, username: str, password: str) -> tuple[str, str]:
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    body = json.dumps(
        {"username": username, "password": password},
        separators=(",", ":"),
    ).encode("utf-8")
    request = urllib.request.Request(
        base_url + "/api/auth/login",
        data=body,
        headers={"Origin": origin, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(request, timeout=12) as response:
            payload = json.loads(response.read())
    except (OSError, TimeoutError, urllib.error.HTTPError, json.JSONDecodeError):
        fail("The second independent Manager 2 panel could not authenticate.")
    if not isinstance(payload, dict) or payload.get("authenticated") is not True:
        fail("The second independent Manager 2 panel rejected its own credentials.")
    csrf = payload.get("csrf_token")
    cookie_header = "; ".join(f"{item.name}={item.value}" for item in jar)
    if not isinstance(csrf, str) or len(csrf) < 32 or not cookie_header:
        fail("The second panel did not issue a valid authenticated session.")
    return cookie_header, csrf


def echo_server_code() -> str:
    return """import socket, sys
port = int(sys.argv[1])
listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(("127.0.0.1", port))
listener.listen(8)
while True:
    connection, _ = listener.accept()
    with connection:
        while True:
            data = connection.recv(65536)
            if not data:
                break
            connection.sendall(data)
"""


PANEL_SERVER_CODE = textwrap.dedent(
    r"""
    import atexit
    import os
    import signal
    import subprocess
    from pathlib import Path

    import uvicorn
    from waterwall_manager2 import api
    from waterwall_manager2.core_runtime import CoreRuntime

    runtime_dir = Path(os.environ["WATERWALL_MANAGER2_CORE_RUNTIME_DIR"])
    core_binary = os.environ["WATERWALL_MANAGER2_CORE_BINARY"]
    process = None
    enabled = False

    def stop_core():
        global process, enabled
        current = process
        process = None
        enabled = False
        if current is not None and current.poll() is None:
            current.terminate()
            try:
                current.wait(timeout=8)
            except subprocess.TimeoutExpired:
                current.kill()
                current.wait(timeout=5)

    def control(action):
        global process, enabled
        if action == "status":
            active = process is not None and process.poll() is None
            return {
                "active_state": "active" if active else "inactive",
                "unit_state": "enabled" if enabled else "disabled",
            }
        if action == "stop":
            stop_core()
            return None
        if action == "restart":
            stop_core()
        elif action != "start":
            raise ValueError("Unsupported test controller action.")

        if process is None or process.poll() is not None:
            log_path = runtime_dir / "logs" / "core-panel-b.log"
            core_environment = os.environ.copy()
            for key in tuple(core_environment):
                if key.startswith("WATERWALL_MANAGER2_") or key in {"PYTHONPATH", "PYTHONDONTWRITEBYTECODE"}:
                    core_environment.pop(key, None)
            with log_path.open("ab") as log_file:
                process = subprocess.Popen(
                    [core_binary, f"--config:{runtime_dir / 'core.json'}"],
                    cwd=runtime_dir,
                    stdin=subprocess.DEVNULL,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    env=core_environment,
                    start_new_session=True,
                )
        enabled = True
        return None

    runtime = CoreRuntime(
        runtime_dir=runtime_dir,
        control_runner=control,
        wait_timeout=8.0,
        poll_interval=0.05,
    )
    api.CoreRuntime = lambda: runtime

    def shutdown(_signum, _frame):
        stop_core()
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, shutdown)
    atexit.register(stop_core)
    uvicorn.run(
        api.app,
        host="127.0.0.1",
        port=int(os.environ["WATERWALL_MANAGER2_PORT"]),
        log_level="warning",
        access_log=False,
        proxy_headers=False,
    )
    """
)


def wait_for_health(process: subprocess.Popen[bytes], url: str) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process.poll() is not None:
            fail("The second Manager 2 panel process exited during startup.")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                payload = json.loads(response.read())
            if isinstance(payload, dict) and payload.get("status") == "ok":
                return
        except (OSError, TimeoutError, urllib.error.HTTPError, json.JSONDecodeError):
            time.sleep(0.1)
    fail("The second Manager 2 panel did not become healthy.")


def start_echo(port: int) -> subprocess.Popen[bytes]:
    process = subprocess.Popen(
        [sys.executable, "-u", "-c", echo_server_code(), str(port)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if process.poll() is not None:
            fail("The loopback destination process exited unexpectedly.")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return process
        except OSError:
            time.sleep(0.05)
    fail("The loopback destination process did not become ready.")
    raise AssertionError("unreachable")


def verify_payload(client_port: int) -> None:
    payload = (b"Manager2-two-panel-encrypted-roundtrip\x00" + bytes(range(256))) * 12
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", client_port), timeout=0.5) as connection:
                connection.settimeout(3)
                connection.sendall(payload)
                received = bytearray()
                while len(received) < len(payload):
                    block = connection.recv(min(8192, len(payload) - len(received)))
                    if not block:
                        break
                    received.extend(block)
                if bytes(received) == payload:
                    return
        except (OSError, TimeoutError):
            time.sleep(0.2)
            continue
        time.sleep(0.2)
    fail("The two Manager 2 endpoints did not return the exact application payload.")


def drop_privileges(account: str) -> None:
    user = pwd.getpwnam(account)
    os.setgroups([])
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)


def main() -> None:
    if len(sys.argv) != 8:
        fail("The two-panel test received an invalid argument set.")
    session_path = Path(sys.argv[1])
    cookie_path = Path(sys.argv[2])
    account = sys.argv[3]
    core_binary = Path(sys.argv[4])
    core_manifest = Path(sys.argv[5])
    state_root = Path(sys.argv[6])
    install_source = Path(sys.argv[7])

    try:
        session = json.loads(session_path.read_text(encoding="utf-8"))
        session_path.unlink(missing_ok=True)
    except (OSError, json.JSONDecodeError):
        fail("The protected first-panel test session could not be read.")
    if not isinstance(session, dict) or set(session) != {"base_url", "origin", "csrf_token"}:
        fail("The protected first-panel test session is invalid.")

    first_base = str(session["base_url"]).rstrip("/")
    first_origin = str(session["origin"])
    first_csrf = str(session["csrf_token"])
    first_cookie = load_cookie_header(cookie_path)
    first_port = urlsplit(first_origin).port
    if not isinstance(first_port, int):
        fail("The first test panel did not use a valid TCP port.")

    if os.geteuid() != 0:
        fail("The two-panel integration test must run as root on the disposable CI runner.")
    user = pwd.getpwnam(account)
    used_ports = {first_port}
    second_port = free_port(used_ports)
    client_port = free_port(used_ports)
    server_port = free_port(used_ports)
    echo_port = free_port(used_ports)

    second_root = Path(tempfile.mkdtemp(prefix="manager2-second-panel-", dir=state_root))
    runtime_dir = second_root / "core-runtime"
    pairing_state_dir = second_root / "pairing-state"
    log_path = second_root / "panel-b.log"
    runtime_dir.mkdir(mode=0o700)
    pairing_state_dir.mkdir(mode=0o700)
    os.chown(pairing_state_dir, user.pw_uid, user.pw_gid)
    os.chmod(pairing_state_dir, 0o700)
    (runtime_dir / "logs").mkdir(mode=0o700)
    (runtime_dir / "libs").mkdir(mode=0o700)
    for path in (second_root, runtime_dir, runtime_dir / "logs", runtime_dir / "libs"):
        os.chown(path, user.pw_uid, user.pw_gid)
        os.chmod(path, 0o700)
    log_path.touch(mode=0o600)
    os.chmod(log_path, 0o600)

    second_base_path = "/" + secrets.token_urlsafe(32)
    second_base = f"http://127.0.0.1:{second_port}{second_base_path}"
    second_origin = f"http://127.0.0.1:{second_port}"
    second_username = "ci-manager-b"
    second_password = secrets.token_urlsafe(24)

    sys.path.insert(0, str(install_source / "backend"))
    from waterwall_manager2.auth import hash_password

    password_hash = hash_password(second_password)
    session_secret = base64.urlsafe_b64encode(secrets.token_bytes(48)).decode("ascii")
    panel_python = install_source.parent / "venv" / "bin" / "python"
    if not panel_python.is_file():
        fail("The installed Manager 2 Python environment was not found.")

    environment = os.environ.copy()
    environment.pop("WATERWALL_MANAGER2_DEV_MODE", None)
    environment.update(
        {
            "PYTHONPATH": str(install_source / "backend"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "WATERWALL_MANAGER2_PORT": str(second_port),
            "WATERWALL_MANAGER2_BASE_PATH": second_base_path,
            "WATERWALL_MANAGER2_SESSION_SECRET": session_secret,
            "WATERWALL_MANAGER2_ADMIN_USERNAME": second_username,
            "WATERWALL_MANAGER2_ADMIN_PASSWORD_HASH": password_hash,
            "WATERWALL_MANAGER2_ALLOWED_HOSTS": "",
            "WATERWALL_MANAGER2_STATE_DIR": str(pairing_state_dir),
            "WATERWALL_MANAGER2_CORE_RUNTIME_DIR": str(runtime_dir),
            "WATERWALL_MANAGER2_CORE_MANIFEST": str(core_manifest),
            "WATERWALL_MANAGER2_CORE_BINARY": str(core_binary),
            # A distinct, intentionally nonexistent socket proves Panel B
            # never falls through to Panel A's root-owned systemd broker.
            "WATERWALL_MANAGER2_CORE_CONTROL_SOCKET": str(second_root / "unused-control.sock"),
        }
    )

    panel_process: subprocess.Popen[bytes] | None = None
    echo_process: subprocess.Popen[bytes] | None = None
    first_core_started = False
    second_cookie = ""
    second_csrf = ""
    try:
        with log_path.open("ab") as panel_log:
            panel_process = subprocess.Popen(
                [str(panel_python), "-c", PANEL_SERVER_CODE],
                cwd=install_source,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=panel_log,
                stderr=subprocess.STDOUT,
                preexec_fn=lambda: drop_privileges(account),
                start_new_session=True,
            )

        wait_for_health(panel_process, second_base + "/api/health")
        second_cookie, second_csrf = login_panel(
            second_base,
            second_origin,
            second_username,
            second_password,
        )

        # A session signed by Panel A must not authenticate against Panel B.
        request_json(
            second_base,
            first_cookie,
            second_origin,
            None,
            "/api/core/status",
            expected_status=401,
        )

        # Pair the two independent Manager 2 processes over their real WebSocket listeners.
        invitation = request_json(
            first_base,
            first_cookie,
            first_origin,
            first_csrf,
            "/api/pairing/invitations",
            method="POST",
            body={
                "advertised_host": "127.0.0.1",
                "remote_role": "client",
            },
        )
        invitation_code = invitation.get("code")
        inviter_id = invitation.get("manager_id")
        inviter_fingerprint = invitation.get("fingerprint")
        if (
            invitation.get("ok") is not True
            or not isinstance(invitation_code, str)
            or not invitation_code.startswith("WWM2.")
            or not isinstance(inviter_id, str)
            or not isinstance(inviter_fingerprint, str)
        ):
            fail("Panel A could not create a valid one-time server-pairing invitation.")

        preview = request_json(
            second_base,
            second_cookie,
            second_origin,
            second_csrf,
            "/api/pairing/preview",
            method="POST",
            body={"code": invitation_code},
        )
        if (
            preview.get("ok") is not True
            or preview.get("manager_id") != inviter_id
            or preview.get("fingerprint") != inviter_fingerprint
            or preview.get("remote_role") != "client"
            or "token" in preview
            or "psk" in preview
        ):
            fail("Panel B did not validate the inviter's signed pairing invitation.")

        # A wrong independently-entered fingerprint must not start a network exchange.
        request_json(
            second_base,
            second_cookie,
            second_origin,
            second_csrf,
            "/api/pairing/connect",
            method="POST",
            body={
                "code": invitation_code,
                "expected_fingerprint": "sha256:" + ("0" * 64),
            },
            expected_status=409,
        )

        paired = request_json(
            second_base,
            second_cookie,
            second_origin,
            second_csrf,
            "/api/pairing/connect",
            method="POST",
            body={
                "code": invitation_code,
                "expected_fingerprint": inviter_fingerprint,
            },
        )
        paired_peer = paired.get("peer")
        if (
            paired.get("ok") is not True
            or not isinstance(paired_peer, dict)
            or paired_peer.get("manager_id") != inviter_id
            or paired_peer.get("fingerprint") != inviter_fingerprint
            or paired_peer.get("local_role") != "client"
            or paired_peer.get("peer_role") != "server"
        ):
            fail("The two Manager processes did not complete the invitation-bound Noise pairing.")

        first_peers = request_json(
            first_base, first_cookie, first_origin, first_csrf, "/api/pairing/peers"
        ).get("peers")
        second_peers = request_json(
            second_base, second_cookie, second_origin, second_csrf, "/api/pairing/peers"
        ).get("peers")
        if (
            not isinstance(first_peers, list)
            or len(first_peers) != 1
            or not isinstance(second_peers, list)
            or len(second_peers) != 1
        ):
            fail("The two Manager processes did not persist one peer identity each.")
        first_peer = first_peers[0]
        second_peer = second_peers[0]
        if (
            first_peer.get("manager_id") == inviter_id
            or first_peer.get("local_role") != "server"
            or first_peer.get("peer_role") != "client"
            or first_peer.get("fingerprint") == inviter_fingerprint
            or second_peer.get("manager_id") != inviter_id
            or second_peer.get("fingerprint") != inviter_fingerprint
            or second_peer.get("local_role") != "client"
            or second_peer.get("peer_role") != "server"
        ):
            fail("The paired identity records or complementary endpoint roles are inconsistent.")

        # The inviter consumes the code atomically; the exact same bearer code cannot be replayed.
        replayed = request_json(
            second_base,
            second_cookie,
            second_origin,
            second_csrf,
            "/api/pairing/connect",
            method="POST",
            body={
                "code": invitation_code,
                "expected_fingerprint": inviter_fingerprint,
            },
            expected_status=502,
        )
        if replayed.get("ok") is True:
            fail("A consumed one-time pairing invitation was accepted again.")

        echo_process = start_echo(echo_port)
        applied = request_json(
            first_base,
            first_cookie,
            first_origin,
            first_csrf,
            "/api/core/apply",
            method="POST",
            body={
                "local_role": "server",
                "local_port": client_port,
                "client_listen_address": "127.0.0.1",
                "server_listen_address": "127.0.0.1",
                "server_address": "127.0.0.1",
                "server_port": server_port,
                "destination_address": "127.0.0.1",
                "destination_port": echo_port,
            },
        )
        if applied.get("ok") is not True:
            fail("Panel A could not apply and start its local Server Core.")
        first_core_started = True
        peer_package = applied.get("peer_package")
        if not isinstance(peer_package, dict) or peer_package.get("target_role") != "client":
            fail("Panel A did not export the expected Client partner package.")

        imported = request_json(
            second_base,
            second_cookie,
            second_origin,
            second_csrf,
            "/api/core/import",
            method="POST",
            body={"package": peer_package},
        )
        if (
            imported.get("ok") is not True
            or imported.get("local_role") != "client"
            or imported.get("core", {}).get("runtime_state") != "active"
        ):
            fail("Panel B did not import and start its independent Client Core.")

        first_status = request_json(
            first_base, first_cookie, first_origin, first_csrf, "/api/core/status"
        )
        second_status = request_json(
            second_base, second_cookie, second_origin, second_csrf, "/api/core/status"
        )
        if (
            first_status.get("role") != "server"
            or first_status.get("runtime_state") != "active"
            or second_status.get("role") != "client"
            or second_status.get("runtime_state") != "active"
        ):
            fail("The two panels did not report independent active Core roles.")

        verify_payload(client_port)
        restarted = request_json(
            second_base,
            second_cookie,
            second_origin,
            second_csrf,
            "/api/core/action",
            method="POST",
            body={"action": "restart"},
        )
        if restarted.get("ok") is not True or restarted.get("core", {}).get("runtime_state") != "active":
            fail("Panel B could not restart its own Client Core.")
        verify_payload(client_port)

        # Forget is local-only: removing the peer on B must not remove A's record.
        forgotten_on_second = request_json(
            second_base,
            second_cookie,
            second_origin,
            second_csrf,
            f"/api/pairing/peers/{inviter_id}",
            method="DELETE",
            body={},
        )
        if forgotten_on_second.get("ok") is not True:
            fail("Panel B could not forget Panel A on this installation.")
        first_peers_after_second_forget = request_json(
            first_base, first_cookie, first_origin, first_csrf, "/api/pairing/peers"
        ).get("peers")
        second_peers_after_second_forget = request_json(
            second_base, second_cookie, second_origin, second_csrf, "/api/pairing/peers"
        ).get("peers")
        if (
            not isinstance(first_peers_after_second_forget, list)
            or len(first_peers_after_second_forget) != 1
            or first_peers_after_second_forget[0].get("manager_id") != first_peer.get("manager_id")
            or second_peers_after_second_forget != []
        ):
            fail("Forgetting a peer on Panel B changed the wrong Manager registry.")

        forgotten_on_first = request_json(
            first_base,
            first_cookie,
            first_origin,
            first_csrf,
            f"/api/pairing/peers/{first_peer['manager_id']}",
            method="DELETE",
            body={},
        )
        if forgotten_on_first.get("ok") is not True:
            fail("Panel A could not forget Panel B on this installation.")
        first_peers_after_both_forget = request_json(
            first_base, first_cookie, first_origin, first_csrf, "/api/pairing/peers"
        ).get("peers")
        second_peers_after_both_forget = request_json(
            second_base, second_cookie, second_origin, second_csrf, "/api/pairing/peers"
        ).get("peers")
        if first_peers_after_both_forget != [] or second_peers_after_both_forget != []:
            fail("The paired peer records were not cleared independently on both Managers.")
        repeated_forget = request_json(
            second_base,
            second_cookie,
            second_origin,
            second_csrf,
            f"/api/pairing/peers/{inviter_id}",
            method="DELETE",
            body={},
            expected_status=404,
        )
        if repeated_forget.get("ok") is not False:
            fail("Forgetting an absent peer did not return the expected not-found result.")

        # Forget must not stop or rewrite either Core runtime or the application traffic.
        first_core_after_forget = request_json(
            first_base, first_cookie, first_origin, first_csrf, "/api/core/status"
        )
        second_core_after_forget = request_json(
            second_base, second_cookie, second_origin, second_csrf, "/api/core/status"
        )
        if (
            first_core_after_forget.get("runtime_state") != "active"
            or second_core_after_forget.get("runtime_state") != "active"
        ):
            fail("Forgetting peer identities unexpectedly changed a Core service.")
        verify_payload(client_port)

        secret_settings = peer_package["configs"]["client"]["nodes"][1]["settings"]
        secret_values = [secret_settings.get("password"), secret_settings.get("salt")]
        for base, cookie, origin in (
            (first_base, first_cookie, first_origin),
            (second_base, second_cookie, second_origin),
        ):
            bundle = request_json(base, cookie, origin, None, "/api/logs/export")
            serialized = json.dumps(bundle, sort_keys=True)
            if any(isinstance(secret, str) and secret in serialized for secret in secret_values):
                fail("A panel diagnostic export exposed a Recipe secret.")
            if '"nodes"' in serialized or '"password"' in serialized:
                fail("A panel diagnostic export included raw Core configuration.")

        second_stopped = request_json(
            second_base,
            second_cookie,
            second_origin,
            second_csrf,
            "/api/core/action",
            method="POST",
            body={"action": "stop"},
        )
        if second_stopped.get("ok") is not True or second_stopped.get("core", {}).get("runtime_state") != "stopped":
            fail("Panel B could not stop its own Client Core.")
        request_json(
            first_base,
            first_cookie,
            first_origin,
            first_csrf,
            "/api/core/action",
            method="POST",
            body={"action": "stop"},
        )
        first_core_started = False

        for filename in ("tunnel.json", "core.json", "peer.json", "runtime-state.json"):
            file_path = runtime_dir / filename
            if not file_path.is_file() or file_path.stat().st_mode & 0o777 != 0o600:
                fail("Panel B did not store its Core configuration with restrictive permissions.")
        if runtime_dir.stat().st_mode & 0o777 != 0o700:
            fail("Panel B did not protect its independent Core runtime directory.")

        print(
            "Two-panel integration passed: separate HTTP processes and sessions, "
            "invitation-bound Noise pairing over WebSocket, reciprocal peer identity "
            "persistence, replay rejection and local-only Forget lifecycle, partner import, independent Core "
            "processes, encrypted TCP payload, restart/stop controls, and sanitized diagnostics."
        )
    finally:
        if second_cookie and panel_process is not None and panel_process.poll() is None:
            try:
                request_json(
                    second_base,
                    second_cookie,
                    second_origin,
                    second_csrf,
                    "/api/core/action",
                    method="POST",
                    body={"action": "stop"},
                )
            except TestFailure:
                pass
        if first_core_started:
            try:
                request_json(
                    first_base,
                    first_cookie,
                    first_origin,
                    first_csrf,
                    "/api/core/action",
                    method="POST",
                    body={"action": "stop"},
                )
            except TestFailure:
                pass
        if panel_process is not None and panel_process.poll() is None:
            panel_process.terminate()
            try:
                panel_process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                panel_process.kill()
                panel_process.wait(timeout=5)
        if echo_process is not None and echo_process.poll() is None:
            echo_process.terminate()
            try:
                echo_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                echo_process.kill()
                echo_process.wait(timeout=3)
        shutil.rmtree(second_root, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except TestFailure as error:
        # Failure messages are static and never include credentials, URL paths,
        # serialized Recipe data, or raw Core/installer logs.
        raise SystemExit(f"[two-manager-roundtrip] {error}") from None
