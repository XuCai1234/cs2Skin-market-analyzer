"""AI 免费额度、缓存与并发控制测试。"""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from src import db
from src.services.ai_access import AIAccessStore

SHANGHAI = timezone(timedelta(hours=8), name="Asia/Shanghai")


class AIAccessStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._previous_db_path = db._DB_PATH
        db._DB_PATH = os.path.join(self._temp_dir.name, "ai-access.db")
        db.init_db()
        self.store = AIAccessStore()
        self.now = datetime(2026, 9, 27, 12, 0, tzinfo=SHANGHAI)

    def tearDown(self) -> None:
        db._DB_PATH = self._previous_db_path
        self._temp_dir.cleanup()

    def test_successful_reservation_consumes_quota_and_failure_refunds_it(self) -> None:
        first = self.store.reserve_daily_quota(7, limit=2, now=self.now)
        self.assertTrue(first.allowed)
        self.store.finish_daily_quota(first, success=True)
        self.assertEqual(self.store.get_daily_quota(7, limit=2, now=self.now).used, 1)

        second = self.store.reserve_daily_quota(7, limit=2, now=self.now)
        self.store.finish_daily_quota(second, success=False)
        quota = self.store.get_daily_quota(7, limit=2, now=self.now)
        self.assertEqual(quota.used, 1)
        self.assertEqual(quota.remaining, 1)

    def test_reservation_prevents_concurrent_requests_exceeding_daily_limit(self) -> None:
        first = self.store.reserve_daily_quota(9, limit=1, now=self.now)
        blocked = self.store.reserve_daily_quota(9, limit=1, now=self.now)

        self.assertTrue(first.allowed)
        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.remaining, 0)

    def test_stale_reservation_is_recovered_after_worker_crash(self) -> None:
        self.store.reserve_daily_quota(10, limit=1, now=self.now)
        conn = db.get_conn()
        conn.execute("UPDATE ai_quota_reservations SET created_at = created_at - 300")
        conn.commit()
        conn.close()

        later = datetime(2026, 9, 27, 12, 3, tzinfo=SHANGHAI)
        recovered = self.store.reserve_daily_quota(10, limit=1, now=later)
        self.assertTrue(recovered.allowed)

    def test_ai_cache_expires(self) -> None:
        self.store.put_cached_report("cache-key", {"status": "ok", "content": "报告"}, ttl_seconds=60, now=self.now)
        self.assertEqual(self.store.get_cached_report("cache-key", now=self.now)["content"], "报告")

        later = datetime(2026, 9, 27, 12, 2, tzinfo=SHANGHAI)
        self.assertIsNone(self.store.get_cached_report("cache-key", now=later))

    def test_single_user_and_global_concurrency_limits(self) -> None:
        self.assertTrue(self.store.acquire_slot(1, global_limit=2, now=self.now))
        self.assertFalse(self.store.acquire_slot(1, global_limit=2, now=self.now))
        self.assertTrue(self.store.acquire_slot(2, global_limit=2, now=self.now))
        self.assertFalse(self.store.acquire_slot(3, global_limit=2, now=self.now))

        self.store.release_slot(1)
        self.assertTrue(self.store.acquire_slot(3, global_limit=2, now=self.now))

    def test_shared_rate_limit_is_atomic_per_bucket(self) -> None:
        self.assertTrue(self.store.consume_rate_limit("register:127.0.0.1", limit=2, window_seconds=60, now=self.now))
        self.assertTrue(self.store.consume_rate_limit("register:127.0.0.1", limit=2, window_seconds=60, now=self.now))
        self.assertFalse(self.store.consume_rate_limit("register:127.0.0.1", limit=2, window_seconds=60, now=self.now))


if __name__ == "__main__":
    unittest.main()
