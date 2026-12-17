from __future__ import annotations

import argparse
import threading
import unittest

from tcp_payload_probe import (
    EchoRequestHandler,
    ProbeError,
    ThreadedTCPServer,
    parse_loopback_address,
    parse_port,
    run_probe,
    validate_target_address,
)


class TCPPayloadProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadedTCPServer(("127.0.0.1", 0), EchoRequestHandler)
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

    def test_byte_exact_binary_payload_with_one_connection(self) -> None:
        run_probe("127.0.0.1", self.port, 1, 4097, timeout_seconds=3)

    def test_byte_exact_binary_payload_with_parallel_connections(self) -> None:
        run_probe("127.0.0.1", self.port, 12, 65_537, timeout_seconds=3)

    def test_echo_bind_rejects_non_loopback_addresses(self) -> None:
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_loopback_address("0.0.0.0")

    def test_connector_target_rejects_wildcard_addresses(self) -> None:
        with self.assertRaises(ProbeError):
            validate_target_address("0.0.0.0")
        with self.assertRaises(ProbeError):
            validate_target_address("::")

    def test_listener_port_requires_operator_selected_unprivileged_range(self) -> None:
        self.assertEqual(parse_port(str(self.port)), self.port)
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_port("0")
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_port("65536")

    def test_probe_rejects_unbounded_connection_or_payload_counts(self) -> None:
        with self.assertRaises(ProbeError):
            run_probe("127.0.0.1", self.port, 33, 1)
        with self.assertRaises(ProbeError):
            run_probe("127.0.0.1", self.port, 1, 1_048_577)

    def test_target_rejects_whitespace_and_empty_values(self) -> None:
        with self.assertRaises(ProbeError):
            validate_target_address("")
        with self.assertRaises(ProbeError):
            validate_target_address("127.0.0.1 extra")


if __name__ == "__main__":
    unittest.main()
