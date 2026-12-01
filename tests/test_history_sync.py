"""history_sync 的退避、熔断与单 worker 队列（不访问外部网络）。"""
from __future__ import annotations

import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from threading import Event

from src import db
from src.services import history_sync


NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
FINISHED = "2026-12-01 10:00:00"  # NOW 前 2 小时


def make_job(**overrides) -> dict:
    job = {
        "status": "completed",
        "sync_version": history_sync.HISTORY_SYNC_VERSION,
        "finished_at": FINISHED,
        "expected_points": 365,
        "available_days": 365,
        "attempts": 0,
        "source": "sync",
    }
    job.update(overrides)
    return job


class RetryBackoffTests(unittest.TestCase):
    def test_retry_delay_doubles_then_caps(self) -> None:
        expected = [1, 1, 2, 4, 8, 16, 24, 24]
        for attempts, hours in enumerate(expected):
            with self.subTest(attempts=attempts):
                self.assertEqual(history_sync.retry_delay(attempts), timedelta(hours=hours))

    def test_degraded_job_waits_for_its_own_backoff(self) -> None:
        # 第 3 次失败后要等 4 小时，2 小时还不够。
        job = make_job(source="kline", attempts=3)
        tail = "2026-12-01 10:00:00"

        self.assertFalse(history_sync.needs_sync(
            job, 365, 0, now=NOW, synchronized_latest_at=tail,
        ))
        self.assertTrue(history_sync.needs_sync(
            job, 365, 0, now=NOW + timedelta(hours=3), synchronized_latest_at=tail,
        ))

    def test_exhausted_job_stops_auto_retrying(self) -> None:
        job = make_job(source="kline", attempts=history_sync.MAX_AUTO_ATTEMPTS)

        self.assertFalse(history_sync.needs_sync(
            job, 365, 0,
            now=NOW + timedelta(days=3),
            synchronized_latest_at="2026-11-01 10:00:00",
        ))

    def test_healthy_sync_still_refreshes_daily(self) -> None:
        job = make_job(source="sync", finished_at="2026-11-29 10:00:00")

        self.assertTrue(history_sync.needs_sync(
            job, 365, 0,
            now=NOW,
            synchronized_latest_at="2026-11-29 10:00:00",
        ))

    def test_fresh_sync_with_complete_coverage_is_left_alone(self) -> None:
        job = make_job()

        self.assertFalse(history_sync.needs_sync(
            job, 365, 0, now=NOW, synchronized_latest_at="2026-12-01 11:30:00",
        ))


class BreakerTests(unittest.TestCase):
    def setUp(self) -> None:
        history_sync.reset_state()

    def tearDown(self) -> None:
        history_sync.reset_state()

    def test_threshold_failures_open_then_cooldown_closes(self) -> None:
        for _ in range(history_sync.BREAKER_THRESHOLD - 1):
            history_sync.record_outcome("kline")
        self.assertFalse(history_sync.breaker_open())
        self.assertTrue(history_sync.accepting())

        history_sync.record_outcome("kline")
        self.assertTrue(history_sync.breaker_open())
        self.assertFalse(history_sync.accepting())

        self.assertFalse(history_sync.breaker_open(
            now=datetime.now(timezone.utc) + history_sync.BREAKER_COOLDOWN,
        ))
        self.assertTrue(history_sync.accepting())

    def test_success_resets_the_failure_streak(self) -> None:
        history_sync.record_outcome("failed")
        history_sync.record_outcome("failed")
        history_sync.record_outcome("sync")

        for _ in range(history_sync.BREAKER_THRESHOLD - 1):
            history_sync.record_outcome("failed")

        self.assertFalse(history_sync.breaker_open())


class QueueTests(unittest.TestCase):
    def setUp(self) -> None:
        history_sync.reset_state()

    def tearDown(self) -> None:
        history_sync.reset_state()

    def test_same_item_is_not_queued_twice(self) -> None:
        gate = Event()
        started = Event()

        def slow() -> None:
            started.set()
            gate.wait(3)

        self.assertTrue(history_sync.submit("AK-47 | Redline (Field-Tested)", slow))
        self.assertFalse(history_sync.submit("AK-47 | Redline (Field-Tested)", lambda: None))
        self.assertTrue(started.wait(3))
        gate.set()

    def test_task_is_released_after_it_runs(self) -> None:
        done = Event()
        name = "M4A1-S | Printstream (Field-Tested)"

        self.assertTrue(history_sync.submit(name, done.set))
        self.assertTrue(done.wait(3))

        deadline = time.time() + 3
        while time.time() < deadline and history_sync.queue_depth():
            time.sleep(0.01)
        self.assertTrue(history_sync.submit(name, lambda: None))

    def test_tasks_run_one_at_a_time(self) -> None:
        order: list[str] = []
        started = Event()
        release = Event()

        def first() -> None:
            order.append("first")
            started.set()
            release.wait(3)
            order.append("first-done")

        def second() -> None:
            order.append("second")

        self.assertTrue(history_sync.submit("a", first))
        self.assertTrue(history_sync.submit("b", second))
        self.assertTrue(started.wait(3))
        release.set()

        deadline = time.time() + 3
        while time.time() < deadline and len(order) < 3:
            time.sleep(0.01)
        self.assertEqual(order, ["first", "first-done", "second"])


class PayloadTests(unittest.TestCase):
    def test_degraded_payload_reports_attempts_and_next_retry(self) -> None:
        job = make_job(source="kline", attempts=2, degraded_reason="页面结构变化")

        payload = history_sync.payload(job)

        self.assertEqual(payload["source"], "kline")
        self.assertEqual(payload["attempts"], 2)
        self.assertEqual(payload["degraded_reason"], "页面结构变化")
        # finished 10:00 UTC → 上海 18:00；第 2 次失败退避 2 小时 → 20:00。
        self.assertEqual(payload["next_retry_at"], "2026-12-01 20:00:00")

    def test_exhausted_payload_has_no_next_retry(self) -> None:
        job = make_job(source="kline", attempts=history_sync.MAX_AUTO_ATTEMPTS)

        self.assertIsNone(history_sync.payload(job)["next_retry_at"])

    def test_not_requested_payload_is_empty_but_well_formed(self) -> None:
        payload = history_sync.payload(None)

        self.assertEqual(payload["status"], "not_requested")
        self.assertEqual(payload["source"], "unknown")
        self.assertEqual(payload["attempts"], 0)
        self.assertIsNone(payload["next_retry_at"])


class SnapshotListingTests(unittest.TestCase):
    """本机快照兜住尾部时，不再为了「尾部新鲜」拉浏览器。"""

    name = "M4A1-S | Printstream (Field-Tested)"

    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._previous_db_path = db._DB_PATH
        db._DB_PATH = os.path.join(self._temp_dir.name, "snapshot-listing.db")
        db.init_db()

    def tearDown(self) -> None:
        db._DB_PATH = self._previous_db_path
        self._temp_dir.cleanup()

    def test_latest_snapshot_ignores_web_trend_and_kline(self) -> None:
        db.add_price_history(
            "AK-47 | 红线", self.name, 100.0, listing_count=250, source="steamdt:buff",
            created_at="2026-12-01 09:00:00",
        )
        db.add_price_history(
            "AK-47 | 红线", self.name, 101.0, listing_count=260, source="steamdt:youpin",
            created_at="2026-12-01 10:00:00",
        )
        db.upsert_synchronized_price_history_batch(
            "AK-47 | 红线", self.name, [("2026-12-01 11:00:00", 110.0, 9000)],
        )
        db.add_price_history(
            "AK-47 | 红线", self.name, 90.0, source="steamdt_kline:buff",
            created_at="2026-12-01 12:00:00",
        )

        self.assertEqual(db.get_latest_snapshot_listing_at(self.name), "2026-12-01 10:00:00")

    def test_stale_tail_is_not_requeued_when_snapshot_covers_it(self) -> None:
        job = make_job(source="sync", finished_at="2026-12-01 10:00:00")

        self.assertFalse(history_sync.needs_sync(
            job, 365, 0, now=NOW,
            synchronized_latest_at="2026-11-20 10:00:00",
            snapshot_listing_fresh=True,
        ))

    def test_stale_tail_is_still_requeued_without_a_snapshot(self) -> None:
        job = make_job(source="sync", finished_at="2026-12-01 10:00:00")

        self.assertTrue(history_sync.needs_sync(
            job, 365, 0, now=NOW,
            synchronized_latest_at="2026-11-20 10:00:00",
            snapshot_listing_fresh=False,
        ))

    def test_payload_reports_snapshot_listing_time(self) -> None:
        db.add_price_history(
            "AK-47 | 红线", self.name, 100.0, listing_count=250, source="steamdt:buff",
            created_at="2026-12-01 10:00:00",
        )

        payload = history_sync.payload(make_job(source="kline"), self.name)

        # 10:00 UTC → 上海 18:00
        self.assertEqual(payload["snapshot_listing_at"], "2026-12-01 18:00:00")


class StaleClaimTests(unittest.TestCase):
    """进程重启留下的 running 任务要被扫回 queued，否则单 worker 永远不捡它。"""

    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._previous_db_path = db._DB_PATH
        db._DB_PATH = os.path.join(self._temp_dir.name, "stale-claims.db")
        db.init_db()

    def tearDown(self) -> None:
        db._DB_PATH = self._previous_db_path
        self._temp_dir.cleanup()

    def _claimed(self, name: str) -> None:
        db.queue_history_backfill("AK-47 | 红线", name, available_days=365)
        self.assertIsNotNone(db.claim_history_backfill(name))

    def _backdate(self, name: str, hours: int) -> None:
        conn = db.get_conn()
        conn.execute(
            "UPDATE history_backfill_jobs SET started_at = datetime('now', ?) "
            "WHERE market_hash_name = ?",
            (f"-{hours} hours", name),
        )
        conn.commit()
        conn.close()

    def test_old_running_claim_is_requeued(self) -> None:
        name = "AK-47 | Redline (Field-Tested)"
        self._claimed(name)
        self._backdate(name, hours=1)

        self.assertEqual(db.release_stale_claims(minutes=30), 1)
        self.assertEqual(db.get_history_backfill_job(name)["status"], "queued")

    def test_fresh_running_claim_is_kept(self) -> None:
        name = "AK-47 | Redline (Minimal Wear)"
        self._claimed(name)

        self.assertEqual(db.release_stale_claims(minutes=30), 0)
        self.assertEqual(db.get_history_backfill_job(name)["status"], "running")


if __name__ == "__main__":
    unittest.main()
