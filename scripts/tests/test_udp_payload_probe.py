from __future__ import annotations

import argparse
import socketserver
import threading
import unittest

from udp_payload_probe import (
    MAX_DATAGRAM_BYTES,
    ProbeError,
    build_payload,
    parse_loopback_address,
    parse_port,
    run_probe,
    validate_target_address,
)


class UdpEchoHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        payload, server_socket = self.request
        if len(payload) <= MAX_DATAGRAM_BYTES:
            server_socket.sendto(payload, self.client_address)


class BoundedUDPEchoServer(socketserver.UDPServer):
    max_packet_size = MAX_DATAGRAM_BYTES + 1


class UDPPayloadProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = BoundedUDPEchoServer(("127.0.0.1", 0), UdpEchoHandler)
        cls.server_thread = threading.Thread(
            target=cls.server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        cls.server_thread.start()
        cls.port = int(cls.server.server_address[1])

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.server_thread.join(timeout=2)

    def test_exact_echo_for_empty_and_binary_datagrams(self) -> None:
        retries_used, duplicates = run_probe(
            "127.0.0.1",
            self.port,
            datagrams=8,
            payload_bytes=2048,
            timeout_seconds=2,
            retries=1,
        )
        self.assertEqual(retries_used, 0)
        self.assertEqual(duplicates, 0)

    def test_exact_echo_for_maximum_reviewed_plaintext_datagram(self) -> None:
        retries_used, duplicates = run_probe(
            "127.0.0.1",
            self.port,
            datagrams=1,
            payload_bytes=MAX_DATAGRAM_BYTES,
            timeout_seconds=2,
            retries=0,
        )
        self.assertEqual(retries_used, 0)
        self.assertEqual(duplicates, 0)

    def test_payload_builder_creates_unique_exact_sized_datagrams(self) -> None:
        first = build_payload(0, 64)
        second = build_payload(1, 64)
        self.assertEqual(len(first), 64)
        self.assertEqual(len(second), 64)
        self.assertNotEqual(first, second)

    def test_echo_bind_rejects_non_loopback_addresses(self) -> None:
        for address in ("0.0.0.0", "192.0.2.10", "::"):
            with self.subTest(address=address):
                with self.assertRaises(argparse.ArgumentTypeError):
                    parse_loopback_address(address)

    def test_echo_bind_accepts_explicit_loopback_addresses(self) -> None:
        self.assertEqual(parse_loopback_address("127.0.0.1"), "127.0.0.1")
        self.assertEqual(parse_loopback_address("::1"), "::1")

    def test_connector_target_rejects_wildcard_addresses(self) -> None:
        for address in ("0.0.0.0", "::", "::ffff:0.0.0.0"):
            with self.subTest(address=address):
                with self.assertRaises(ProbeError):
                    validate_target_address(address)

    def test_target_rejects_empty_whitespace_url_and_path_values(self) -> None:
        for address in ("", "127.0.0.1 extra", "udp://127.0.0.1", "127.0.0.1/path"):
            with self.subTest(address=address):
                with self.assertRaises(ProbeError):
                    validate_target_address(address)

    def test_listener_port_requires_operator_selected_unprivileged_range(self) -> None:
        self.assertEqual(parse_port(str(self.port)), self.port)
        for value in ("0", "1023", "65536", "not-a-port"):
            with self.subTest(value=value):
                with self.assertRaises(argparse.ArgumentTypeError):
                    parse_port(value)

    def test_probe_rejects_unbounded_counts_payload_and_retries(self) -> None:
        cases = (
            {"datagrams": 0, "payload_bytes": 64, "retries": 1},
            {"datagrams": 257, "payload_bytes": 64, "retries": 1},
            {"datagrams": 1, "payload_bytes": 15, "retries": 1},
            {"datagrams": 1, "payload_bytes": MAX_DATAGRAM_BYTES + 1, "retries": 1},
            {"datagrams": 1, "payload_bytes": 64, "retries": 6},
        )
        for values in cases:
            with self.subTest(values=values):
                with self.assertRaises(ProbeError):
                    run_probe(
                        "127.0.0.1",
                        self.port,
                        timeout_seconds=1,
                        **values,
                    )


if __name__ == "__main__":
    unittest.main()
