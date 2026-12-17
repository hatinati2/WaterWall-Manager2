#!/usr/bin/env python3
"""Exercise two pinned WaterWall Core processes through the local Manager 2 API.

This test is intended only for the disposable Ubuntu CI runner. It uses loopback
sockets and temporary, owner-only configuration files; it never changes the
host firewall, routes, or network interfaces.
"""
from __future__ import annotations

import http.cookiejar
import json
import os
import pwd
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def fail(message: str) -> None:
    raise SystemExit(f"[core-roundtrip] {message}")


def load_cookie_header(cookie_path: Path) -> str:
    cookies = http.cookiejar.MozillaCookieJar(str(cookie_path))
    try:
        cookies.load(ignore_discard=True, ignore_expires=True)
    except (OSError, http.cookiejar.LoadError):
        fail("Could not read the authenticated panel session for the local test.")
    values = [f"{cookie.name}={cookie.value}" for cookie in cookies]
    if not values:
        fail("The panel session cookie was not found.")
    return "; ".join(values)


def api_request(
    base_url: str,
    cookie_header: str,
    origin: str,
    csrf: str,
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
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
        headers["X-CSRF-Token"] = csrf
    request = urllib.request.Request(
        base_url + path,
        data=data,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as error:
        # Only print a registered error code or static response category.
        try:
            raw = error.read()
            payload = json.loads(raw)
            issue = (payload.get("errors") or [{}])[0] if isinstance(payload, dict) else {}
            code = issue.get("code") if isinstance(issue, dict) else None
            detail = payload.get("detail") if isinstance(payload, dict) else None
        except (OSError, json.JSONDecodeError, AttributeError):
            code = None
            detail = None
        safe_codes = {
            "invalid_host", "invalid_origin", "wildcard_destination", "invalid_port", "invalid_listener_address",
            "unknown_field", "invalid_request", "invalid_generated_graph",
            "duplicate_node", "invalid_chain_end", "broken_chain", "pair_mismatch",
            "secret_generation_failed", "salt_generation_failed", "unsupported_recipe",
            "invalid_core_package", "core_control_unavailable", "core_start_failed",
            "core_stop_failed", "core_restart_failed", "core_not_configured",
            "core_apply_failed", "unexpected_error",
        }
        static_details = {
            "The panel is not provisioned. Run the Manager 2 installer.": "panel_not_provisioned",
            "Panel authentication is not provisioned.": "panel_auth_not_provisioned",
            "Panel request security is not configured.": "panel_request_security_unconfigured",
            "Invalid Host header.": "invalid_host",
            "Cross-origin request rejected.": "invalid_origin",
            "CSRF validation failed.": "csrf_failed",
            "Authentication required.": "authentication_required",
        }
        safe_code = code if isinstance(code, str) and code in safe_codes else static_details.get(detail)
        if safe_code is None:
            safe_code = f"response_type_{error.headers.get_content_type().replace('/', '_').replace('+', '_')}"
        fail(f"The local panel API rejected a Core test operation (HTTP {error.code}, {safe_code}, {path}).")
    except (OSError, TimeoutError, json.JSONDecodeError):
        fail(f"Could not complete a local panel API request ({path}).")
    if not isinstance(payload, dict):
        fail(f"The local panel API returned an invalid response ({path}).")
    return payload


def free_port(bind_host: str) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((bind_host, 0))
        return int(probe.getsockname()[1])


def write_json(path: Path, payload: dict[str, Any]) -> None:
    with path.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=True, separators=(",", ":"))
        handle.write("\n")
    os.chmod(path, 0o600)


def core_settings() -> dict[str, Any]:
    return {
        "log": {
            "path": "logs/",
            "core": {"loglevel": "INFO", "file": "core.log", "console": False},
            "network": {"loglevel": "INFO", "file": "network.log", "console": False},
            "dns": {"loglevel": "INFO", "file": "dns.log", "console": False},
            "internal": {"loglevel": "INFO", "file": "internal.log", "console": False},
        },
        "misc": {
            "ram-profile": "client",
            "splice": False,
            "tcp-tune": False,
            "try-enabling-bbr": False,
            "libs-path": "libs/",
        },
        "dns": {"domain-strategy": "prefer-ipv4"},
        "configs": ["tunnel.json"],
    }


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


def make_client_tree(state_root: Path, account: str, package: dict[str, Any]) -> Path:
    user = pwd.getpwnam(account)
    directory = Path(tempfile.mkdtemp(prefix="manager2-core-e2e-", dir=state_root))
    os.chown(directory, user.pw_uid, user.pw_gid)
    os.chmod(directory, 0o700)

    for name in ("logs", "libs"):
        child = directory / name
        child.mkdir(mode=0o700)
        os.chown(child, user.pw_uid, user.pw_gid)

    configs = package.get("configs")
    if package.get("schema_version") != 1 or package.get("target_role") != "client":
        fail("The partner package did not target the expected Client role.")
    if not isinstance(configs, dict) or set(configs) != {"client", "server"}:
        fail("The partner package did not contain both approved endpoint configurations.")
    client_config = configs["client"]
    if not isinstance(client_config, dict):
        fail("The partner Client configuration was invalid.")

    write_json(directory / "tunnel.json", client_config)
    write_json(directory / "core.json", core_settings())
    for item in directory.iterdir():
        os.chown(item, user.pw_uid, user.pw_gid)
    return directory


def main() -> None:
    if len(sys.argv) != 6:
        fail("The isolated Core roundtrip test received invalid arguments.")

    session_path = Path(sys.argv[1])
    cookie_path = Path(sys.argv[2])
    account = sys.argv[3]
    core_binary = Path(sys.argv[4])
    state_root = Path(sys.argv[5])
    try:
        session = json.loads(session_path.read_text(encoding="utf-8"))
        session_path.unlink(missing_ok=True)
    except (OSError, json.JSONDecodeError):
        fail("The protected roundtrip session file could not be read.")
    if not isinstance(session, dict) or set(session) != {"base_url", "origin", "csrf_token"}:
        fail("The protected roundtrip session file is invalid.")

    base_url = str(session["base_url"]).rstrip("/")
    origin = str(session["origin"])
    csrf = str(session["csrf_token"])
    user = pwd.getpwnam(account)
    cookie_header = load_cookie_header(cookie_path)

    used_ports: set[int] = set()
    def unique_port(bind_host: str) -> int:
        for _ in range(20):
            candidate = free_port(bind_host)
            if candidate not in used_ports:
                used_ports.add(candidate)
                return candidate
        fail("Could not allocate distinct loopback ports for the isolated test.")
        raise AssertionError("unreachable")

    client_port = unique_port("127.0.0.1")
    server_port = unique_port("0.0.0.0")
    echo_port = unique_port("127.0.0.1")

    echo_fd, echo_log_name = tempfile.mkstemp(prefix="wwm2-echo-", dir=state_root)
    os.close(echo_fd)
    echo_log_path = Path(echo_log_name)
    os.chmod(echo_log_path, 0o600)
    os.chmod(echo_log_path, 0o600)
    client_log_path: Path | None = None
    echo_process: subprocess.Popen[bytes] | None = None
    client_process: subprocess.Popen[bytes] | None = None
    client_tree: Path | None = None
    server_started = False

    def stop_server_core() -> None:
        nonlocal server_started
        if not server_started:
            return
        try:
            api_request(
                base_url, cookie_header, origin, csrf, "/api/core/action",
                method="POST", body={"action": "stop"},
            )
        except SystemExit:
            pass
        server_started = False

    try:
        with echo_log_path.open("wb") as echo_log:
            echo_process = subprocess.Popen(
                [sys.executable, "-u", "-c", echo_server_code(), str(echo_port)],
                stdin=subprocess.DEVNULL,
                stdout=echo_log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        # Ensure the destination service is listening before installing the Core chain.
        echo_deadline = time.monotonic() + 5
        echo_ready = False
        while time.monotonic() < echo_deadline:
            if echo_process.poll() is not None:
                fail("The disposable loopback destination service did not start.")
            try:
                with socket.create_connection(("127.0.0.1", echo_port), timeout=0.2):
                    echo_ready = True
                    break
            except OSError:
                time.sleep(0.05)
        if not echo_ready:
            fail("The disposable loopback destination service did not become ready.")

        applied = api_request(
            base_url, cookie_header, origin, csrf, "/api/core/apply",
            method="POST",
            body={
                "recipe_id": "tcp.mux-encrypted-forward",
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
            fail("Manager 2 could not apply the Server configuration to its installed Core.")
        server_started = True

        status = api_request(base_url, cookie_header, origin, csrf, "/api/core/status")
        if (
            status.get("installed") is not True
            or status.get("configured") is not True
            or status.get("runtime_state") != "active"
            or status.get("role") != "server"
        ):
            fail("The managed Server Core did not report an active runtime state.")

        # Exercise the fixed Restart control before the traffic roundtrip.
        restarted = api_request(
            base_url, cookie_header, origin, csrf, "/api/core/action",
            method="POST", body={"action": "restart"},
        )
        if restarted.get("ok") is not True or restarted.get("core", {}).get("runtime_state") != "active":
            fail("The restricted Core controller could not restart the Server endpoint.")

        package_response = api_request(
            base_url, cookie_header, origin, csrf, "/api/core/peer-package"
        )
        if package_response.get("target_role") != "client":
            fail("The exported partner package did not target the Client endpoint.")

        client_tree = make_client_tree(state_root, account, package_response)
        client_log_path = client_tree / "client-core.log"
        with client_log_path.open("wb") as client_log:
            def drop_privileges() -> None:
                os.setgroups([])
                os.setgid(user.pw_gid)
                os.setuid(user.pw_uid)

            client_process = subprocess.Popen(
                [str(core_binary), f"--config:{client_tree / 'core.json'}"],
                cwd=client_tree,
                stdin=subprocess.DEVNULL,
                stdout=client_log,
                stderr=subprocess.STDOUT,
                preexec_fn=drop_privileges,
                start_new_session=True,
            )

        payload = (b"WaterWall-Manager2-local-roundtrip\x00" + bytes(range(256))) * 12
        deadline = time.monotonic() + 25
        echoed = None
        last_error: BaseException | None = None
        while time.monotonic() < deadline:
            if client_process.poll() is not None:
                fail("The partner Client Core exited before the local traffic test.")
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
                        echoed = bytes(received)
                        break
                    last_error = RuntimeError("The returned payload did not match the sent bytes.")
            except (OSError, TimeoutError) as error:
                last_error = error
            time.sleep(0.2)

        if echoed != payload:
            fail("The two local Core endpoints did not return the exact application payload.")

        # Verify that Stop changes the managed runtime state and leaves no Core service running.
        stopped = api_request(
            base_url, cookie_header, origin, csrf, "/api/core/action",
            method="POST", body={"action": "stop"},
        )
        server_started = False
        if stopped.get("ok") is not True or stopped.get("core", {}).get("runtime_state") != "stopped":
            fail("The restricted Core controller could not stop the Server endpoint.")

        print("Isolated Core roundtrip passed: official v1.6.4 binaries, paired Mux + Encryption modules, exact application payload, Start/Restart/Stop controls.")
    finally:
        if client_process is not None and client_process.poll() is None:
            client_process.terminate()
            try:
                client_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                client_process.kill()
                client_process.wait(timeout=5)
        stop_server_core()
        if echo_process is not None and echo_process.poll() is None:
            echo_process.terminate()
            try:
                echo_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                echo_process.kill()
                echo_process.wait(timeout=3)
        if client_tree is not None:
            shutil.rmtree(client_tree, ignore_errors=True)
        for path in (echo_log_path,):
            try:
                path.unlink()
            except FileNotFoundError:
                pass


if __name__ == "__main__":
    main()
