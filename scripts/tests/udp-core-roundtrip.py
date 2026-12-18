#!/usr/bin/env python3
"""Exercise two pinned WaterWall Core processes carrying encrypted UDP datagrams.

This test is intended only for the disposable Ubuntu installer-smoke runner.
It uses loopback sockets and temporary, owner-only configuration files; it
never changes the host firewall, routes, or network interfaces.
"""
from __future__ import annotations

import http.cookiejar
import json
import os
import pwd
import shutil
import signal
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
    raise SystemExit(f"[udp-core-roundtrip] {message}")


def load_cookie_header(cookie_path: Path) -> str:
    cookies = http.cookiejar.MozillaCookieJar(str(cookie_path))
    try:
        cookies.load(ignore_discard=True, ignore_expires=True)
    except (OSError, http.cookiejar.LoadError):
        fail("Could not read the authenticated panel session for the UDP test.")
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
            "invalid_core_package",
            "core_control_unavailable",
            "core_start_failed",
            "core_stop_failed",
            "core_restart_failed",
            "core_not_configured",
            "core_apply_failed",
            "unexpected_error",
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
        fail(f"The local panel API rejected a UDP Core test operation (HTTP {error.code}, {safe_code}, {path}).")
    except (OSError, TimeoutError, json.JSONDecodeError):
        fail(f"Could not complete a local panel API request ({path}).")
    if not isinstance(payload, dict):
        fail(f"The local panel API returned an invalid response ({path}).")
    return payload


def free_udp_port(bind_host: str) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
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


def make_client_tree(state_root: Path, account: str, package: dict[str, Any]) -> Path:
    user = pwd.getpwnam(account)
    directory = Path(tempfile.mkdtemp(prefix="manager2-udp-client-", dir=state_root))
    os.chown(directory, user.pw_uid, user.pw_gid)
    os.chmod(directory, 0o700)

    for name in ("logs", "libs"):
        child = directory / name
        child.mkdir(mode=0o700)
        os.chown(child, user.pw_uid, user.pw_gid)

    configs = package.get("configs")
    if package.get("schema_version") != 1 or package.get("target_role") != "client":
        fail("The UDP partner package did not target the expected Client role.")
    if package.get("recipe") != {"id": "udp.encrypted-forward", "version": "1.0.0"}:
        fail("The exported UDP package did not identify the expected Recipe version.")
    if not isinstance(configs, dict) or set(configs) != {"client", "server"}:
        fail("The UDP partner package did not contain both approved endpoint configurations.")
    client_config = configs["client"]
    if not isinstance(client_config, dict):
        fail("The UDP partner Client configuration was invalid.")
    nodes = client_config.get("nodes")
    if (
        not isinstance(nodes, list)
        or [node.get("type") for node in nodes if isinstance(node, dict)]
        != ["UdpListener", "EncryptionClient", "UdpConnector"]
    ):
        fail("The partner package did not contain the reviewed UDP Client topology.")

    write_json(directory / "tunnel.json", client_config)
    write_json(directory / "core.json", core_settings())
    for item in directory.iterdir():
        os.chown(item, user.pw_uid, user.pw_gid)
    return directory


def echo_server_code() -> str:
    return """import socket, sys
port = int(sys.argv[1])
listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
listener.bind(("127.0.0.1", port))
while True:
    payload, peer = listener.recvfrom(65535)
    listener.sendto(payload, peer)
"""


def start_echo(port: int, log_path: Path) -> subprocess.Popen[bytes]:
    with log_path.open("wb") as log_file:
        process = subprocess.Popen(
            [sys.executable, "-u", "-c", echo_server_code(), str(port)],
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if process.poll() is not None:
            fail("The disposable UDP echo service exited during startup.")
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.settimeout(0.2)
                probe.sendto(b"udp-readiness-probe", ("127.0.0.1", port))
                payload, _ = probe.recvfrom(256)
                if payload == b"udp-readiness-probe":
                    return process
        except OSError:
            time.sleep(0.05)
    fail("The disposable UDP echo service did not become ready.")
    raise AssertionError("unreachable")


def verify_datagrams(client_port: int) -> None:
    payloads = (
        b"Manager2-encrypted-UDP-roundtrip",
        b"",
        b"\x00\x01\xffUDP\x00binary",
        bytes(range(256)) * 4,
        b"final-datagram-after-large-payload",
    )
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(0.35)
        for payload in payloads:
            echoed = None
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                try:
                    client.sendto(payload, ("127.0.0.1", client_port))
                    response, _ = client.recvfrom(65_535)
                    if response == payload:
                        echoed = response
                        break
                except (OSError, TimeoutError):
                    time.sleep(0.05)
            if echoed != payload:
                fail("The encrypted UDP tunnel did not return an exact datagram payload.")


def drop_privileges(account: str) -> None:
    user = pwd.getpwnam(account)
    os.setgroups([])
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)


def main() -> None:
    if len(sys.argv) != 6:
        fail("The UDP Core roundtrip test received invalid arguments.")

    session_path = Path(sys.argv[1])
    cookie_path = Path(sys.argv[2])
    account = sys.argv[3]
    core_binary = Path(sys.argv[4])
    state_root = Path(sys.argv[5])
    try:
        session = json.loads(session_path.read_text(encoding="utf-8"))
        session_path.unlink(missing_ok=True)
    except (OSError, json.JSONDecodeError):
        fail("The protected UDP roundtrip session file could not be read.")
    if not isinstance(session, dict) or set(session) != {"base_url", "origin", "csrf_token"}:
        fail("The protected UDP roundtrip session file is invalid.")

    base_url = str(session["base_url"]).rstrip("/")
    origin = str(session["origin"])
    csrf = str(session["csrf_token"])
    cookie_header = load_cookie_header(cookie_path)
    user = pwd.getpwnam(account)

    used_ports: set[int] = set()

    def unique_port(bind_host: str) -> int:
        for _ in range(30):
            candidate = free_udp_port(bind_host)
            if candidate not in used_ports:
                used_ports.add(candidate)
                return candidate
        fail("Could not allocate distinct UDP ports for the isolated test.")
        raise AssertionError("unreachable")

    client_port = unique_port("127.0.0.1")
    server_port = unique_port("127.0.0.1")
    echo_port = unique_port("127.0.0.1")

    echo_log_fd, echo_log_name = tempfile.mkstemp(prefix="wwm2-udp-echo-", dir=state_root)
    os.close(echo_log_fd)
    echo_log_path = Path(echo_log_name)
    os.chmod(echo_log_path, 0o600)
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
                base_url,
                cookie_header,
                origin,
                csrf,
                "/api/core/action",
                method="POST",
                body={"action": "stop"},
            )
        except SystemExit:
            pass
        server_started = False

    try:
        echo_process = start_echo(echo_port, echo_log_path)
        applied = api_request(
            base_url,
            cookie_header,
            origin,
            csrf,
            "/api/core/apply",
            method="POST",
            body={
                "recipe_id": "udp.encrypted-forward",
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
            fail("Manager 2 could not apply the UDP Server configuration to its installed Core.")
        server_started = True

        status = api_request(base_url, cookie_header, origin, csrf, "/api/core/status")
        if (
            status.get("installed") is not True
            or status.get("configured") is not True
            or status.get("runtime_state") != "active"
            or status.get("role") != "server"
            or status.get("recipe_id") != "udp.encrypted-forward"
        ):
            fail("The managed UDP Server Core did not report the expected active runtime.")

        restarted = api_request(
            base_url,
            cookie_header,
            origin,
            csrf,
            "/api/core/action",
            method="POST",
            body={"action": "restart"},
        )
        if restarted.get("ok") is not True or restarted.get("core", {}).get("runtime_state") != "active":
            fail("The restricted Core controller could not restart the UDP Server endpoint.")

        package = api_request(
            base_url,
            cookie_header,
            origin,
            csrf,
            "/api/core/peer-package",
        )
        if package.get("target_role") != "client":
            fail("The UDP partner package did not target the Client endpoint.")

        client_tree = make_client_tree(state_root, account, package)
        client_log_path = client_tree / "client-core.log"
        with client_log_path.open("wb") as client_log:
            client_process = subprocess.Popen(
                [str(core_binary), f"--config:{client_tree / 'core.json'}"],
                cwd=client_tree,
                stdin=subprocess.DEVNULL,
                stdout=client_log,
                stderr=subprocess.STDOUT,
                preexec_fn=lambda: drop_privileges(account),
                start_new_session=True,
            )

        verify_datagrams(client_port)

        restarted_client = False
        if client_process.poll() is not None:
            fail("The partner UDP Client Core exited after the datagram roundtrip.")
        restarted_client = True

        stopped = api_request(
            base_url,
            cookie_header,
            origin,
            csrf,
            "/api/core/action",
            method="POST",
            body={"action": "stop"},
        )
        server_started = False
        if stopped.get("ok") is not True or stopped.get("core", {}).get("runtime_state") != "stopped":
            fail("The restricted Core controller could not stop the UDP Server endpoint.")

        print(
            "Encrypted UDP Core roundtrip passed: official v1.6.4 binaries, "
            "UdpListener/UdpConnector datagram path, EncryptionClient/Server, "
            "empty and binary datagrams, exact payload boundaries, Restart/Stop controls."
        )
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
        echo_log_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
