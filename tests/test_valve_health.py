"""V社动向采集健康度接口。"""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from src import db
import src.web_server as web_server


class ValveHealthTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._previous_db_path = db._DB_PATH
        db._DB_PATH = os.path.join(self._temp_dir.name, "valve-health.db")
        db.init_db()
        self.client = web_server.app.test_client()

    def tearDown(self) -> None:
        db._DB_PATH = self._previous_db_path
        self._temp_dir.cleanup()

    def _payload(self) -> dict:
        response = self.client.get("/api/valve-updates/health")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertTrue(body["success"])
        return body["data"]

    def test_reports_last_run_counters_and_pending(self) -> None:
        db.update_service_heartbeat(
            "valve_monitor", status="degraded", succeeded=False,
            error="SMTP 未配置，跳过推送",
            metadata={
                "interval_minutes": 60, "fetched": 20, "inserted": 0,
                "analyzed": 0, "pending_notify": 10, "email_configured": False,
            },
        )

        data = self._payload()

        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["fetched"], 20)
        self.assertEqual(data["inserted"], 0)
        self.assertEqual(data["pending_notify"], 10)
        self.assertFalse(data["email_configured"])
        self.assertIsNotNone(data["last_checked_at"])

    def test_stale_heartbeat_is_reported_as_stale(self) -> None:
        db.update_service_heartbeat(
            "valve_monitor", status="ok", succeeded=True,
            metadata={"interval_minutes": 60},
        )
        old = (datetime.now(timezone.utc) - timedelta(hours=6)).strftime("%Y-%m-%d %H:%M:%S")
        conn = db.get_conn()
        conn.execute(
            "UPDATE service_heartbeats SET last_seen_at = ? WHERE service_name = 'valve_monitor'",
            (old,),
        )
        conn.commit()
        conn.close()

        self.assertEqual(self._payload()["status"], "stale")

    def test_missing_heartbeat_is_unknown(self) -> None:
        data = self._payload()

        self.assertEqual(data["status"], "unknown")
        self.assertIsNone(data["last_checked_at"])
        self.assertEqual(data["pending_notify"], 0)


if __name__ == "__main__":
    unittest.main()
