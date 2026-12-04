"""Admin authorization, user governance, audit, and health tests."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from src import db


class AdminTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_db = db._DB_PATH
        db._DB_PATH = os.path.join(self.temp_dir.name, "admin.db")
        db.init_db()
        self.admin = db.create_user("owner", generate_password_hash("owner-pass"))
        self.user = db.create_user("member", generate_password_hash("member-pass"))
        conn = db.get_conn()
        conn.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (self.admin["id"],))
        conn.commit()
        conn.close()

        from src.web_server import app
        app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.app = app
        self.client = app.test_client()
        with self.client.session_transaction() as state:
            state["user_id"] = self.admin["id"]
        session_response = self.client.get("/admin/api/session")
        self.csrf = session_response.get_json()["data"]["csrf_token"]

    def tearDown(self) -> None:
        db._DB_PATH = self.previous_db
        self.temp_dir.cleanup()

    def _headers(self) -> dict[str, str]:
        return {"X-CSRF-Token": self.csrf}

    def test_valve_refresh_requires_csrf_and_records_heartbeat(self) -> None:
        import json as _json
        import time as _time

        # 没有 CSRF 令牌直接拒绝
        self.assertEqual(self.client.post("/admin/api/valve/refresh").status_code, 403)

        with patch(
            "src.services.valve_monitor_service.check_updates",
            return_value={
                "fetched": 3, "inserted": 1, "analyzed": 1, "ai_used": 1,
                "ai_degraded": 0, "pending_notify": 0,
                "email_sent": False, "email_configured": False, "errors": [],
            },
        ):
            response = self.client.post("/admin/api/valve/refresh", headers=self._headers())
            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.get_json()["data"]["status"], "queued")

            # 采集在后台线程执行，等它把心跳写下来
            deadline = _time.time() + 3
            row = None
            while _time.time() < deadline:
                conn = db.get_conn()
                row = conn.execute(
                    "SELECT metadata_json FROM service_heartbeats WHERE service_name = 'valve_monitor'"
                ).fetchone()
                conn.close()
                if row:
                    break
                _time.sleep(0.05)

        self.assertIsNotNone(row)
        metadata = _json.loads(row["metadata_json"])
        self.assertTrue(metadata["manual"])
        self.assertEqual(metadata["fetched"], 3)

    def test_admin_permissions_and_paginated_users(self) -> None:
        self.assertEqual(self.app.test_client().get("/admin/api/users").status_code, 401)
        ordinary = self.app.test_client()
        with ordinary.session_transaction() as state:
            state["user_id"] = self.user["id"]
        self.assertEqual(ordinary.get("/admin/api/users").status_code, 403)

        response = self.client.get("/admin/api/users?page=1&page_size=1&q=mem")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()["data"]
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["username"], "member")

    def test_sensitive_write_requires_csrf_and_password(self) -> None:
        path = f"/admin/api/users/{self.user['id']}/status"
        body = {"status": "suspended", "reason": "abuse", "admin_password": "owner-pass"}
        self.assertEqual(self.client.patch(path, json=body).status_code, 403)
        wrong = self.client.patch(path, json={**body, "admin_password": "wrong"}, headers=self._headers())
        self.assertEqual(wrong.status_code, 403)

        response = self.client.patch(path, json=body, headers=self._headers())
        self.assertEqual(response.status_code, 200)
        member = db.get_user_by_username("member")
        self.assertEqual(member["status"], "suspended")
        login = self.app.test_client().post(
            "/api/auth/login", json={"username": "member", "password": "member-pass"},
        )
        self.assertEqual(login.status_code, 403)
        self.assertEqual(login.get_json()["error_code"], "account_suspended")

    def test_password_reset_forces_change_and_is_audited(self) -> None:
        response = self.client.post(
            f"/admin/api/users/{self.user['id']}/reset-password",
            json={"admin_password": "owner-pass"}, headers=self._headers(),
        )
        self.assertEqual(response.status_code, 200)
        temporary = response.get_json()["data"]["temporary_password"]
        user_client = self.app.test_client()
        login = user_client.post(
            "/api/auth/login", json={"username": "member", "password": temporary},
        )
        self.assertTrue(login.get_json()["data"]["must_change_password"])
        self.assertEqual(user_client.get("/api/favorites").status_code, 403)
        changed = user_client.post(
            "/api/auth/password",
            json={"current_password": temporary, "new_password": "new-member-pass"},
        )
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(user_client.get("/api/favorites").status_code, 200)
        audit = self.client.get("/admin/api/audit").get_json()["data"]["items"]
        self.assertEqual(audit[0]["action"], "user.password_reset")
        self.assertNotIn(temporary, str(audit[0]))

    def test_delete_is_transactional_and_preserves_audit(self) -> None:
        db.add_history(self.user["id"], "AK-47")
        db.add_favorite(self.user["id"], 123, "AK-47")
        path = f"/admin/api/users/{self.user['id']}"
        rejected = self.client.delete(
            path, json={"admin_password": "owner-pass", "confirmation": "wrong"},
            headers=self._headers(),
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertIsNotNone(db.get_user_by_id(self.user["id"]))

        deleted = self.client.delete(
            path, json={"admin_password": "owner-pass", "confirmation": "member"},
            headers=self._headers(),
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertIsNone(db.get_user_by_id(self.user["id"]))
        audit = self.client.get("/admin/api/audit").get_json()["data"]["items"]
        self.assertEqual(audit[0]["target_username"], "member")

    def test_health_reports_sanitized_heartbeat(self) -> None:
        db.update_service_heartbeat(
            "price_collector", status="degraded", error="1 item failed",
            metadata={"failed": 1},
        )
        with patch.dict(os.environ, {"STEAMDT_API_KEY": "secret-value"}, clear=False):
            response = self.client.get("/admin/api/health")
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["data"]["configuration"]["steamdt_configured"])
        self.assertNotIn("secret-value", str(body))
        self.assertEqual(body["data"]["collectors"][0]["metadata"]["failed"], 1)
        self.assertEqual(body["data"]["collectors"][0]["freshness"], "fresh")

        conn = db.get_conn()
        conn.execute(
            "UPDATE service_heartbeats SET last_seen_at = datetime('now', '-1 hour')"
        )
        conn.commit()
        conn.close()
        stale = self.client.get("/admin/api/health").get_json()
        self.assertEqual(stale["data"]["collectors"][0]["freshness"], "stale")


if __name__ == "__main__":
    unittest.main()
