from __future__ import annotations

import base64
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from waterwall_manager2 import auth
from waterwall_manager2.api import app


class AuthenticationPrimitiveTests(unittest.TestCase):
    def test_password_hash_round_trip_and_rejects_bad_passwords(self) -> None:
        encoded = auth.hash_password("correct horse battery staple")
        self.assertTrue(auth.verify_password("correct horse battery staple", encoded))
        self.assertFalse(auth.verify_password("incorrect password", encoded))
        self.assertFalse(auth.verify_password("correct horse battery staple", "invalid"))
        with self.assertRaises(ValueError):
            auth.hash_password("short")

    def test_installer_path_must_be_long_and_url_safe(self) -> None:
        with patch.dict(os.environ, {"WATERWALL_MANAGER2_BASE_PATH": "/" + "A" * 32}):
            self.assertEqual(auth.get_base_path(), "/" + "A" * 32)
        with patch.dict(os.environ, {"WATERWALL_MANAGER2_BASE_PATH": "/short"}):
            self.assertIsNone(auth.get_base_path())
        with patch.dict(os.environ, {"WATERWALL_MANAGER2_BASE_PATH": "/" + "a" * 31 + "/x"}):
            self.assertIsNone(auth.get_base_path())

    def test_session_signature_and_expiry_validation(self) -> None:
        secret = base64.urlsafe_b64encode(b"s" * 32).decode("ascii")
        with patch.dict(os.environ, {"WATERWALL_MANAGER2_SESSION_SECRET": secret}):
            session, csrf = auth.issue_session()
            self.assertTrue(auth.validate_session(session))
            self.assertEqual(len(csrf), 43)
            self.assertFalse(auth.validate_session(session + "tamper"))
            self.assertFalse(auth.validate_session(None))

    def test_csrf_requires_constant_time_matching_values(self) -> None:
        self.assertTrue(auth.csrf_valid("token", "token"))
        self.assertFalse(auth.csrf_valid("token", "other"))
        self.assertFalse(auth.csrf_valid(None, "token"))


class PanelLoginApiTests(unittest.TestCase):
    def setUp(self) -> None:
        base_path = "/" + "M" * 40
        encoded_hash = auth.hash_password("correct horse battery staple")
        session_secret = base64.urlsafe_b64encode(b"x" * 32).decode("ascii")
        self.env = patch.dict(
            os.environ,
            {
                "WATERWALL_MANAGER2_DEV_MODE": "0",
                "WATERWALL_MANAGER2_BASE_PATH": base_path,
                "WATERWALL_MANAGER2_PORT": "8000",
                "WATERWALL_MANAGER2_ALLOWED_HOSTS": "",
                "WATERWALL_MANAGER2_ADMIN_USERNAME": "admin",
                "WATERWALL_MANAGER2_ADMIN_PASSWORD_HASH": encoded_hash,
                "WATERWALL_MANAGER2_SESSION_SECRET": session_secret,
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.base_path = base_path
        self.client = TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            client=("127.0.0.1", 43123),
        )

    def test_login_sets_http_only_session_and_csrf_cookies(self) -> None:
        response = self.client.post(
            self.base_path + "/api/auth/login",
            json={"username": "admin", "password": "correct horse battery staple"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["authenticated"])
        self.assertIn("wwm2_session", response.cookies)
        self.assertIn("wwm2_csrf", response.cookies)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=strict", response.headers["set-cookie"])

    def test_protected_api_requires_login(self) -> None:
        response = self.client.get(self.base_path + "/api/logs")
        self.assertEqual(response.status_code, 401)

    def test_login_is_required_and_csrf_is_required_for_state_changes(self) -> None:
        login = self.client.post(
            self.base_path + "/api/auth/login",
            json={"username": "admin", "password": "correct horse battery staple"},
        )
        csrf = login.json()["csrf_token"]
        without_csrf = self.client.post(
            self.base_path + "/api/recipes/tcp.encrypted-forward/build",
            json={
                "local_port": 25001,
                "client_listen_address": "127.0.0.1",
                "server_listen_address": "127.0.0.1",
                "server_address": "203.0.113.10",
                "server_port": 25002,
                "destination_address": "127.0.0.1",
                "destination_port": 22,
            },
        )
        self.assertEqual(without_csrf.status_code, 403)

        with_csrf = self.client.post(
            self.base_path + "/api/recipes/tcp.encrypted-forward/build",
            headers={"X-CSRF-Token": csrf},
            json={
                "local_port": 25001,
                "client_listen_address": "127.0.0.1",
                "server_listen_address": "127.0.0.1",
                "server_address": "203.0.113.10",
                "server_port": 25002,
                "destination_address": "127.0.0.1",
                "destination_port": 22,
            },
        )
        self.assertEqual(with_csrf.status_code, 200)
        self.assertTrue(with_csrf.json()["ok"])

    def test_invalid_credentials_are_rejected(self) -> None:
        response = self.client.post(
            self.base_path + "/api/auth/login",
            json={"username": "admin", "password": "wrong password"},
        )
        self.assertEqual(response.status_code, 401)

    def test_login_rejects_cross_origin_and_host_header_mismatch(self) -> None:
        origin_response = self.client.post(
            self.base_path + "/api/auth/login",
            headers={"Origin": "http://attacker.example:8000"},
            json={"username": "admin", "password": "correct horse battery staple"},
        )
        self.assertEqual(origin_response.status_code, 403)
        host_response = self.client.get(
            self.base_path + "/api/auth/status",
            headers={"Host": "attacker.example:8000"},
        )
        self.assertEqual(host_response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
