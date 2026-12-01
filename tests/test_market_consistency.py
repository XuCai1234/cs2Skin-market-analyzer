"""行情聚合口径与历史同步新鲜度的回归测试（不访问外部 API）。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
import tempfile
import unittest

from src import db
from src.services.market_service import MarketData
import src.web_server as web_server


def _listing(
    platform: str,
    *,
    sell_price: float,
    sell_count: int,
    bid_price: float = 0.0,
    bid_count: int = 0,
    is_stale: bool = False,
    bid_valid: bool = True,
    flags: tuple[str, ...] = (),
) -> dict:
    return {
        "platform": platform,
        "sell_price": sell_price,
        "sell_count": sell_count,
        "bidding_price": bid_price,
        "bidding_count": bid_count,
        "is_stale": is_stale,
        "ask_valid": not is_stale,
        "bid_valid": bid_valid and not is_stale,
        "validation_flags": list(flags),
    }


class MarketAggregateTests(unittest.TestCase):
    """顶部汇总数字必须和「多平台比价」表自洽。"""

    def _market(self) -> MarketData:
        # 复现 M4A1-S | 印花集（久经沙场）当时的报价：YOUPIN/C5 求购价高于在售价被
        # 标为倒挂，BUFF 报价过期，于是旧的 buy_count 过滤后变成 0，而表里是 69/21/43。
        return MarketData(
            item_name="M4A1消音版 | 印花集 (久经沙场)",
            market_hash_name="M4A1-S | Printstream (Field-Tested)",
            current_price=1042.5,
            lowest_price=1042.5,
            listing_count=2249,
            volume_24h=None,
            platform_prices=[
                _listing("YOUPIN", sell_price=1042.5, sell_count=1509, bid_price=1090.0,
                         bid_count=69, bid_valid=False,
                         flags=("inverted_own_book", "crossed_market")),
                _listing("C5", sell_price=1090.5, sell_count=385, bid_price=1320.0,
                         bid_count=21, bid_valid=False,
                         flags=("inverted_own_book", "crossed_market")),
                _listing("BUFF", sell_price=1042.5, sell_count=1144, bid_price=1020.0,
                         bid_count=43, is_stale=True),
                _listing("HALOSKINS", sell_price=1103.96, sell_count=355, is_stale=True),
                _listing("STEAM", sell_price=1344.65, sell_count=104, is_stale=True),
            ],
            history=[],
            data_sources={"steamdt": "ok"},
        )

    def test_buy_count_includes_inverted_and_stale_platform_orders(self) -> None:
        result = web_server._serialize_v5_result(
            self._market(), {"data_insufficient": True}, {"status": "not_requested"}
        )
        self.assertEqual(result["buy_count"], 69 + 21 + 43)
        self.assertEqual(result["sell_count"], 2249)
        self.assertEqual(result["supply_demand_ratio"], round(2249 / 133, 2))

    def test_platform_rows_keep_freshness_flags_for_the_table(self) -> None:
        result = web_server._serialize_v5_result(
            self._market(), {"data_insufficient": True}, {"status": "not_requested"}
        )
        rows = {row["platform"]: row for row in result["platform_prices"]}
        self.assertTrue(rows["BUFF"]["is_stale"])
        self.assertIn("inverted_own_book", rows["YOUPIN"]["validation_flags"])
        # 价格层面的可信度判断不变：倒挂的求购价不会被当成 best_bid。
        self.assertFalse(rows["YOUPIN"]["bid_valid"])


class HistorySyncFreshnessTests(unittest.TestCase):
    """同步结果超过一天、或落盘尾部没跟上就重新拉取，避免图表尾部混口径。"""

    def _job(self, *, finished_at: str | None) -> dict:
        return {
            "status": "completed",
            "sync_version": web_server._HISTORY_SYNC_VERSION,
            "finished_at": finished_at,
            "expected_points": 2566,
            "available_days": 365,
        }

    def test_fresh_sync_is_not_requeued(self) -> None:
        now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
        job = self._job(finished_at=(now - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"))
        self.assertFalse(web_server._needs_synchronized_history(
            job, 365, 2200, now=now,
            synchronized_latest_at=(now - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S"),
        ))

    def test_stale_sync_is_requeued(self) -> None:
        now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
        job = self._job(finished_at=(now - timedelta(days=14)).strftime("%Y-%m-%d %H:%M:%S"))
        self.assertTrue(web_server._needs_synchronized_history(
            job, 365, 2200, now=now,
            synchronized_latest_at=(now - timedelta(days=14)).strftime("%Y-%m-%d %H:%M:%S"),
        ))

    def test_incomplete_hourly_coverage_still_upgrades(self) -> None:
        now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
        job = self._job(finished_at=(now - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"))
        self.assertTrue(web_server._needs_synchronized_history(
            job, 365, 10, now=now,
            synchronized_latest_at=(now - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S"),
        ))

    def test_missing_or_broken_job_timestamp_does_not_force_resync(self) -> None:
        now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
        for finished_at in (None, "not-a-date"):
            with self.subTest(finished_at=finished_at):
                job = self._job(finished_at=finished_at)
                self.assertFalse(
                    web_server._needs_synchronized_history(job, 365, 2200, now=now)
                )

    def test_pending_job_never_reports_an_upgrade(self) -> None:
        now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
        job = {**self._job(finished_at=None), "status": "running"}
        self.assertFalse(web_server._needs_synchronized_history(job, 365, 0, now=now))


class SynchronizedTailFreshnessTests(unittest.TestCase):
    """任务写着「完成」也可能只是退化成单平台价格 K 线：按落盘同步线尾部判断。"""

    def _job(self, finished_at: datetime) -> dict:
        return {
            "status": "completed",
            "sync_version": web_server._HISTORY_SYNC_VERSION,
            "finished_at": finished_at.strftime("%Y-%m-%d %H:%M:%S"),
            "expected_points": 365,
            "available_days": 365,
        }

    def test_degraded_tail_is_requeued_after_the_cooldown(self) -> None:
        now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
        stale_tail = (now - timedelta(days=14)).strftime("%Y-%m-%d %H:%M:%S")

        self.assertTrue(web_server._needs_synchronized_history(
            self._job(now - timedelta(hours=2)), listing_days=365, hourly_points=0,
            now=now, synchronized_latest_at=stale_tail,
        ))

    def test_missing_synchronized_tail_is_treated_as_degraded(self) -> None:
        now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)

        self.assertTrue(web_server._needs_synchronized_history(
            self._job(now - timedelta(hours=2)), listing_days=365, hourly_points=0,
            now=now, synchronized_latest_at=None,
        ))

    def test_degraded_tail_respects_the_retry_cooldown(self) -> None:
        now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
        stale_tail = (now - timedelta(days=14)).strftime("%Y-%m-%d %H:%M:%S")

        self.assertFalse(web_server._needs_synchronized_history(
            self._job(now - timedelta(minutes=10)), listing_days=365, hourly_points=0,
            now=now, synchronized_latest_at=stale_tail,
        ))

    def test_fresh_tail_is_not_requeued(self) -> None:
        now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
        fresh_tail = (now - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")

        self.assertFalse(web_server._needs_synchronized_history(
            self._job(now - timedelta(hours=2)), listing_days=365, hourly_points=0,
            now=now, synchronized_latest_at=fresh_tail,
        ))

    def test_unparseable_tail_timestamp_is_treated_as_degraded(self) -> None:
        now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)

        # 规则只有一个：「落盘同步线没有确认覆盖到尾部」即为退化，冷却后重试。
        for tail in ("not-a-date", ""):
            with self.subTest(tail=tail):
                self.assertTrue(web_server._needs_synchronized_history(
                    self._job(now - timedelta(hours=2)), listing_days=365, hourly_points=0,
                    now=now, synchronized_latest_at=tail,
                ))


class HistorySyncPayloadSourceTests(unittest.TestCase):
    """payload.source 是写入时的事实；stale 单独表达「数据旧了」。"""

    market_hash_name = "M4A1-S | Printstream (Field-Tested)"
    item_name = "M4A1消音版 | 印花集 (久经沙场)"

    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._previous_db_path = db._DB_PATH
        db._DB_PATH = os.path.join(self._temp_dir.name, "sync-payload.db")
        db.init_db()

    def tearDown(self) -> None:
        db._DB_PATH = self._previous_db_path
        self._temp_dir.cleanup()

    def _completed_job(self, source: str = "sync") -> dict:
        db.queue_history_backfill(self.item_name, self.market_hash_name, available_days=365)
        db.claim_history_backfill(self.market_hash_name)
        db.update_history_backfill_job(
            self.market_hash_name, status="completed", available_days=365,
            expected_points=365, inserted_points=27,
            sync_version=web_server._HISTORY_SYNC_VERSION,
            source=source, finished=True,
        )
        return db.get_history_backfill_job(self.market_hash_name)

    def _seed_tail(self, hours_ago: float) -> str:
        stamp = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        db.upsert_synchronized_price_history_batch(
            self.item_name, self.market_hash_name, [(stamp, 1042.5, 3497)],
        )
        return stamp

    def test_recorded_kline_wins_over_a_fresh_tail(self) -> None:
        # 有旧同步线也不代表这次写的是同步线：以任务行记录为准。
        self._seed_tail(0.5)

        payload = web_server._history_sync_payload(
            self._completed_job("kline"), self.market_hash_name,
        )

        self.assertEqual(payload["source"], "kline")
        self.assertFalse(payload["stale"])

    def test_recorded_sync_with_fresh_tail_is_not_stale(self) -> None:
        self._seed_tail(0.5)

        payload = web_server._history_sync_payload(
            self._completed_job("sync"), self.market_hash_name,
        )

        self.assertEqual(payload["source"], "sync")
        self.assertFalse(payload["stale"])
        self.assertIsNotNone(payload["last_synced_at"])

    def test_recorded_sync_with_old_tail_is_stale_not_degraded(self) -> None:
        # 这条就是线上那个误解：同步明明是好的，只是数据旧了。
        self._seed_tail(24 * 14)

        payload = web_server._history_sync_payload(
            self._completed_job("sync"), self.market_hash_name,
        )

        self.assertEqual(payload["source"], "sync")
        self.assertTrue(payload["stale"])

    def test_legacy_job_without_recorded_source_stays_unknown(self) -> None:
        self._seed_tail(0.5)
        job = dict(self._completed_job())
        job["source"] = None

        payload = web_server._history_sync_payload(job, self.market_hash_name)

        self.assertEqual(payload["source"], "unknown")

    def test_payload_without_a_hash_name_does_not_guess_staleness(self) -> None:
        payload = web_server._history_sync_payload(self._completed_job("sync"))

        self.assertEqual(payload["source"], "sync")
        self.assertFalse(payload["stale"])
        self.assertIsNone(payload["last_synced_at"])

    def test_not_requested_job_reports_no_source_and_no_staleness(self) -> None:
        payload = web_server._history_sync_payload(None, self.market_hash_name)

        self.assertEqual(payload["source"], "unknown")
        self.assertFalse(payload["stale"])

    def test_recorded_kline_is_requeued_even_with_a_fresh_tail(self) -> None:
        now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
        fresh_tail = (now - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
        job = dict(self._completed_job("kline"))
        job["finished_at"] = (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")

        self.assertTrue(web_server._needs_synchronized_history(
            job, listing_days=365, hourly_points=0,
            now=now, synchronized_latest_at=fresh_tail,
        ))


if __name__ == "__main__":
    unittest.main()
