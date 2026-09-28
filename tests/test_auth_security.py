"""注册验证码与共享注册限流测试。"""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from src import db


class AuthSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._previous_db_path = db._DB_PATH
        db._DB_PATH = os.path.join(self._temp_dir.name, "auth.db")
        db.init_db()
        from src.web_server import app

        app.config.update(
            TESTING=True,
            SECRET_KEY="test-secret",
            REQUIRE_REGISTRATION_CAPTCHA=True,
            REQUIRE_REGISTRATION_RATE_LIMIT=True,
        )
        self.client = app.test_client()

    def tearDown(self) -> None:
        db._DB_PATH = self._previous_db_path
        self._temp_dir.cleanup()

    def test_registration_requires_one_time_captcha(self) -> None:
        with patch("src.auth._create_captcha_text", return_value="ABCD2"):
            image = self.client.get("/api/auth/captcha")
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.mimetype, "image/png")
        self.assertEqual(image.headers["Cache-Control"], "no-store")

        response = self.client.post(
            "/api/auth/register",
            json={"username": "alice", "password": "pass1234", "captcha": "abcd2"},
        )
        self.assertEqual(response.status_code, 200)

        replay = self.client.post(
            "/api/auth/register",
            json={"username": "bob", "password": "pass1234", "captcha": "abcd2"},
        )
        self.assertEqual(replay.status_code, 400)
        self.assertEqual(replay.get_json()["error_code"], "captcha_required")

    def test_invalid_captcha_is_rejected_and_consumed(self) -> None:
        with patch("src.auth._create_captcha_text", return_value="EFGH3"):
            self.client.get("/api/auth/captcha")
        response = self.client.post(
            "/api/auth/register",
            json={"username": "alice", "password": "pass1234", "captcha": "wrong"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error_code"], "captcha_invalid")

    def test_shared_registration_rate_limit_blocks_request(self) -> None:
        with patch("src.auth._access_store.consume_rate_limit", return_value=False):
            response = self.client.post(
                "/api/auth/register",
                json={"username": "alice", "password": "pass1234", "captcha": "ABCD2"},
            )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.get_json()["error_code"], "register_rate_limited")

    def test_shared_login_rate_limit_blocks_request(self) -> None:
        with patch("src.auth._access_store.consume_rate_limit", return_value=False):
            response = self.client.post(
                "/api/auth/login", json={"username": "alice", "password": "pass1234"},
            )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.get_json()["error_code"], "login_rate_limited")


if __name__ == "__main__":
    unittest.main()
