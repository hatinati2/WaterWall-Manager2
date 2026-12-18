#!/usr/bin/env python3
"""Run a bounded loopback-only UDP echo service and exact datagram probes.

This helper is intended for controlled acceptance tests on disposable hosts.
The echo service can bind only to an explicit loopback address. The probe sends
one empty datagram plus a bounded sequence of uniquely tagged binary datagrams
through a selected local UDP listener and verifies the exact echoes.
"""
from __future__ import annotations

import argparse
import ipaddress
import re
import socket
import sys
import time
from typing import Sequence

MAX_DATAGRAM_BYTES = 16_356
MAX_DATAGRAM_COUNT = 256
MAX_RETRIES = 5
MIN_PROBE_PAYLOAD_BYTES = 16
DEFAULT_TIMEOUT_SECONDS = 1.0
_HOST_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE)
_PAYLOAD_PREFIX = b"WWM2-UDP\x00"


class ProbeError(ValueError):
    """A validation or application-datagram acceptance failure."""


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
            "The temporary UDP echo service may bind only to a loopback address."
        )
    return str(address)


def validate_target_address(value: str) -> str:
    """Accept an explicit IP literal or DNS hostname, never a URL or wildcard."""
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > 253
        or any(character.isspace() or ord(character) < 33 for character in value)
        or any(character in value for character in ("/", "\\", "@", "?", "#"))
    ):
        raise ProbeError("Provide one explicit target IP address or hostname.")

    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        address = None
    if address is not None:
        is_unspecified = address.is_unspecified
        if address.version == 6 and address.ipv4_mapped is not None:
            is_unspecified = is_unspecified or address.ipv4_mapped.is_unspecified
        if is_unspecified:
            raise ProbeError("A wildcard address is not a valid connector destination.")
        return str(address)

    hostname = value[:-1] if value.endswith(".") else value
    labels = hostname.split(".")
    if not labels or any(not _HOST_LABEL.fullmatch(label) for label in labels):
        raise ProbeError("Provide one explicit target IP address or hostname.")
    return value


def build_payload(datagram_index: int, payload_bytes: int) -> bytes:
    """Build a unique binary payload with a stable sequence marker."""
    if not 0 <= datagram_index < MAX_DATAGRAM_COUNT:
        raise ProbeError(f"Datagram count must not exceed {MAX_DATAGRAM_COUNT}.")
    if not MIN_PROBE_PAYLOAD_BYTES <= payload_bytes <= MAX_DATAGRAM_BYTES:
        raise ProbeError(
            f"Payload size must be between {MIN_PROBE_PAYLOAD_BYTES} "
            f"and {MAX_DATAGRAM_BYTES} bytes."
        )
    sequence = datagram_index.to_bytes(4, "big")
    prefix = _PAYLOAD_PREFIX + sequence
    remaining = payload_bytes - len(prefix)
    return prefix + bytes(
        ((position * 31) + (datagram_index * 17)) & 0xFF
        for position in range(remaining)
    )


def run_probe(
    target_address: str,
    target_port: int,
    datagrams: int,
    payload_bytes: int,
    *,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    retries: int = 2,
) -> tuple[int, int]:
    """Verify one empty and N binary UDP datagrams; return (retries, duplicates)."""
    target_address = validate_target_address(target_address)
    if type(target_port) is not int or not 1024 <= target_port <= 65535:
        raise ProbeError("Target port must be between 1024 and 65535.")
    if type(datagrams) is not int or not 1 <= datagrams <= MAX_DATAGRAM_COUNT:
        raise ProbeError(f"Datagrams must be between 1 and {MAX_DATAGRAM_COUNT}.")
    if type(payload_bytes) is not int or not MIN_PROBE_PAYLOAD_BYTES <= payload_bytes <= MAX_DATAGRAM_BYTES:
        raise ProbeError(
            f"Payload size must be between {MIN_PROBE_PAYLOAD_BYTES} "
            f"and {MAX_DATAGRAM_BYTES} bytes."
        )
    if not 0.1 <= timeout_seconds <= 60:
        raise ProbeError("Timeout must be between 0.1 and 60 seconds.")
    if type(retries) is not int or not 0 <= retries <= MAX_RETRIES:
        raise ProbeError(f"Retries must be between 0 and {MAX_RETRIES}.")

    try:
        candidates = socket.getaddrinfo(
            target_address,
            target_port,
            type=socket.SOCK_DGRAM,
        )
    except socket.gaierror as exc:
        raise ProbeError("The target address could not be resolved.") from exc
    if not candidates:
        raise ProbeError("The target address did not resolve to a UDP endpoint.")

    family, socket_type, protocol, _canonical_name, sockaddr = candidates[0]
    completed: set[bytes] = set()
    retries_used = 0
    duplicate_echoes = 0

    try:
        with socket.socket(family, socket_type, protocol) as client:
            client.connect(sockaddr)

            def send_and_verify(payload: bytes, label: str) -> None:
                nonlocal retries_used, duplicate_echoes
                for attempt in range(retries + 1):
                    try:
                        sent = client.send(payload)
                        if sent != len(payload):
                            raise ProbeError(
                                f"The local UDP socket did not send the complete {label}."
                            )
                    except OSError as exc:
                        raise ProbeError(
                            "The UDP probe could not send a datagram to the selected target."
                        ) from exc

                    deadline = time.monotonic() + timeout_seconds
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        client.settimeout(remaining)
                        try:
                            echoed = client.recv(MAX_DATAGRAM_BYTES + 1)
                        except socket.timeout:
                            break
                        except OSError as exc:
                            raise ProbeError(
                                "The UDP probe could not receive a datagram from the target."
                            ) from exc

                        if echoed == payload:
                            completed.add(payload)
                            return
                        if echoed in completed:
                            duplicate_echoes += 1
                            continue
                        raise ProbeError(
                            f"The UDP echo for {label} did not match the expected datagram."
                        )

                    if attempt < retries:
                        retries_used += 1

                raise ProbeError(
                    f"No exact UDP echo was received for {label} after {retries + 1} attempt(s). "
                    "Check both endpoint configurations, the selected UDP ports, "
                    "and the controlled network path."
                )

            # Empty UDP datagrams are valid and are tested separately from payload sizing.
            send_and_verify(b"", "the empty datagram")
            for datagram_index in range(datagrams):
                payload = build_payload(datagram_index, payload_bytes)
                send_and_verify(payload, f"datagram {datagram_index + 1}")

    except ProbeError:
        raise
    except OSError as exc:
        raise ProbeError(
            "The UDP probe could not open or use the selected local socket."
        ) from exc

    return retries_used, duplicate_echoes


def serve_echo(bind_address: str, port: int) -> None:
    """Echo UDP datagrams only on an explicit loopback address."""
    bind_address = parse_loopback_address(bind_address)
    if not 1024 <= port <= 65535:
        raise ProbeError("Echo-service port must be between 1024 and 65535.")
    family = socket.AF_INET6 if ipaddress.ip_address(bind_address).version == 6 else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as server:
        server.bind((bind_address, port))
        print(
            "Temporary loopback-only UDP echo service is ready. "
            "Stop it with Ctrl+C when the acceptance test is complete.",
            flush=True,
        )
        try:
            while True:
                payload, peer = server.recvfrom(MAX_DATAGRAM_BYTES + 1)
                # The tested Recipe does not fragment oversized plaintext datagrams.
                if len(payload) <= MAX_DATAGRAM_BYTES:
                    server.sendto(payload, peer)
        except KeyboardInterrupt:
            print("Stopping temporary UDP echo service.", flush=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify exact UDP datagram echoes for a controlled two-host test."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser(
        "serve",
        help="Run a temporary UDP echo service on an explicit loopback address.",
    )
    serve.add_argument("--bind-address", required=True, type=parse_loopback_address)
    serve.add_argument("--port", required=True, type=parse_port)

    probe = commands.add_parser(
        "probe",
        help="Send an empty datagram and tagged binary datagrams to a UDP endpoint.",
    )
    probe.add_argument("--target-address", required=True)
    probe.add_argument("--target-port", required=True, type=parse_port)
    probe.add_argument("--datagrams", required=True, type=int)
    probe.add_argument("--payload-bytes", required=True, type=int)
    probe.add_argument(
        "--timeout-seconds",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
    )
    probe.add_argument("--retries", type=int, default=2)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "serve":
            serve_echo(args.bind_address, args.port)
            return 0
        retries_used, duplicates = run_probe(
            args.target_address,
            args.target_port,
            args.datagrams,
            args.payload_bytes,
            timeout_seconds=args.timeout_seconds,
            retries=args.retries,
        )
        print(
            "PASS: "
            f"{args.datagrams + 1} UDP datagram(s), including one empty datagram, "
            f"returned exact payloads; retries_used={retries_used}; "
            f"duplicate_echoes={duplicates}."
        )
        return 0
    except (ProbeError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
