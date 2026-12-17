#!/usr/bin/env python3
"""Run a bounded TCP echo endpoint and byte-exact concurrent payload probes.

The echo service is deliberately restricted to a loopback bind address. It is
intended only for a controlled two-host acceptance test, not as a proxy or a
general-purpose public service.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import ipaddress
import socket
import socketserver
import sys
from typing import Sequence

MAX_CONNECTIONS = 32
MAX_PAYLOAD_BYTES = 1_048_576
DEFAULT_TIMEOUT_SECONDS = 10.0


class ProbeError(ValueError):
    """A validation or application-payload acceptance failure."""


class EchoRequestHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        while True:
            data = self.request.recv(65_536)
            if not data:
                return
            self.request.sendall(data)


class ThreadedTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = False
    daemon_threads = True
    request_queue_size = 32


class ThreadedTCPServerV6(ThreadedTCPServer):
    address_family = socket.AF_INET6


def parse_port(value: str) -> int:
    try:
        port = int(value, 10)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Port must be an integer.") from exc
    if not 1024 <= port <= 65535:
        raise argparse.ArgumentTypeError("Port must be between 1024 and 65535.")
    return port


def parse_loopback_address(value: str) -> str:
    try:
        address = ipaddress.ip_address(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use an explicit IPv4 or IPv6 loopback address.") from exc
    if not address.is_loopback:
        raise argparse.ArgumentTypeError(
            "The temporary echo service may bind only to a loopback address."
        )
    return str(address)


def validate_target_address(value: str) -> str:
    if not value or value != value.strip() or any(character.isspace() for character in value):
        raise ProbeError("Provide one explicit target IP address or hostname.")
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return value
    if address.is_unspecified:
        raise ProbeError("A wildcard address is not a valid connector destination.")
    return str(address)


def build_payload(connection_index: int, payload_bytes: int) -> bytes:
    return bytes(
        ((position * 31) + (connection_index * 17)) & 0xFF
        for position in range(payload_bytes)
    )


def probe_one(
    target_address: str,
    target_port: int,
    connection_index: int,
    payload_bytes: int,
    timeout_seconds: float,
) -> None:
    payload = build_payload(connection_index, payload_bytes)
    try:
        with socket.create_connection(
            (target_address, target_port),
            timeout=timeout_seconds,
        ) as connection:
            connection.settimeout(timeout_seconds)
            connection.sendall(payload)
            connection.shutdown(socket.SHUT_WR)
            received = bytearray()
            while len(received) <= len(payload):
                block = connection.recv(min(65_536, len(payload) + 1 - len(received)))
                if not block:
                    break
                received.extend(block)
            if bytes(received) != payload:
                raise ProbeError(
                    f"Connection {connection_index + 1} did not return the exact payload."
                )
    except ProbeError:
        raise
    except (OSError, TimeoutError) as exc:
        raise ProbeError(
            "A payload connection failed. Check both endpoints, the selected ports, "
            "the destination service, and the controlled network path."
        ) from exc


def run_probe(
    target_address: str,
    target_port: int,
    connections: int,
    payload_bytes: int,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> None:
    target_address = validate_target_address(target_address)
    if not 1024 <= target_port <= 65535:
        raise ProbeError("Target port must be between 1024 and 65535.")
    if not 1 <= connections <= MAX_CONNECTIONS:
        raise ProbeError(f"Connections must be between 1 and {MAX_CONNECTIONS}.")
    if not 1 <= payload_bytes <= MAX_PAYLOAD_BYTES:
        raise ProbeError(
            f"Payload size must be between 1 and {MAX_PAYLOAD_BYTES} bytes per connection."
        )
    if not 0.1 <= timeout_seconds <= 60:
        raise ProbeError("Timeout must be between 0.1 and 60 seconds.")

    with concurrent.futures.ThreadPoolExecutor(max_workers=connections) as executor:
        futures = [
            executor.submit(
                probe_one,
                target_address,
                target_port,
                connection_index,
                payload_bytes,
                timeout_seconds,
            )
            for connection_index in range(connections)
        ]
        for future in futures:
            future.result()


def serve_echo(bind_address: str, port: int) -> None:
    bind_address = parse_loopback_address(bind_address)
    if not 1024 <= port <= 65535:
        raise ProbeError("Echo-service port must be between 1024 and 65535.")
    address_family = ipaddress.ip_address(bind_address).version
    server_class = ThreadedTCPServerV6 if address_family == 6 else ThreadedTCPServer
    with server_class((bind_address, port), EchoRequestHandler) as server:
        print(
            "Temporary loopback-only TCP echo service is ready. "
            "Stop it with Ctrl+C when the acceptance test is complete.",
            flush=True,
        )
        try:
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            print("Stopping temporary TCP echo service.", flush=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify byte-exact TCP application payloads for a controlled two-host test."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser(
        "serve",
        help="Run a temporary TCP echo service on an explicit loopback address.",
    )
    serve.add_argument("--bind-address", required=True, type=parse_loopback_address)
    serve.add_argument("--port", required=True, type=parse_port)

    probe = commands.add_parser(
        "probe",
        help="Send concurrent binary payloads to a TCP endpoint and verify exact echoes.",
    )
    probe.add_argument("--target-address", required=True)
    probe.add_argument("--target-port", required=True, type=parse_port)
    probe.add_argument("--connections", required=True, type=int)
    probe.add_argument("--payload-bytes", required=True, type=int)
    probe.add_argument(
        "--timeout-seconds",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "serve":
            serve_echo(args.bind_address, args.port)
            return 0
        run_probe(
            args.target_address,
            args.target_port,
            args.connections,
            args.payload_bytes,
            args.timeout_seconds,
        )
        print(
            "PASS: "
            f"{args.connections} connection(s) returned the exact "
            f"{args.payload_bytes}-byte binary payload."
        )
        return 0
    except (ProbeError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
