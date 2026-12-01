"""V5 核心数据链回归测试（不访问真实外部 API）。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import requests

from src import db
from src.ai import analyzer as ai_analyzer
from src.ai.analyzer import AIAnalyzer, _clean_report_content
from src.analyzer.market_metrics import calculate_market_metrics
from src.api.steamdt import INTERACTIVE_TIMEOUT, SteamDTAPIError, create_interactive_client
from src.api.steamdt_web import SteamDTWebTrendError
from src.scheduler import PriceCollector
from src.services.item_resolver import (
    SteamMarketNameResolver,
    localize_market_hash_name,
    resolve_common_chinese_name,
    resolve_item_image,
    suggest_common_chinese_items,
)
from src.services.market_service import MarketData, MarketService
from src.services.background_tasks import drain_background_tasks
from src.services.suggestion_service import clear_suggestion_cache, get_suggestions
from werkzeug.middleware.proxy_fix import ProxyFix


def run_background_now(function, *args, **kwargs) -> bool:
    function(*args, **kwargs)
    return True


class FakeSteamDT:
    def get_price_single(self, market_hash_name: str) -> list[dict]:
        if market_hash_name == "broken":
            raise SteamDTAPIError("simulated failure")
        return [
            {"platform": "BUFF", "sellPrice": 156.8, "sellCount": 328},
            {"platform": "STEAM", "sellPrice": 200, "sellCount": 10, "biddingPrice": 190, "biddingCount": 4},
        ]

    def get_price_kline(self, market_hash_name: str, **kwargs) -> list[list]:
        return [["1725753600", 100, 102, 99, 101], ["1757289600", 110, 112, 109, 111]]


class FailingSession:
    def post(self, *args, **kwargs):
        raise requests.ConnectionError("simulated AI failure")


class UnauthorizedResponse:
    status_code = 401

    def raise_for_status(self) -> None:
        raise requests.HTTPError("401")


class UnauthorizedSession:
    def post(self, *args, **kwargs):
        return UnauthorizedResponse()


class V5Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._previous_db_path = db._DB_PATH
        db._DB_PATH = os.path.join(self._temp_dir.name, "v5.db")
        db.init_db()
        clear_suggestion_cache()
        MarketService.clear_price_cache()
        import src.web_server as web_server
        web_server.app.config.update(
            TESTING=True,
            REQUIRE_REGISTRATION_CAPTCHA=False,
            REQUIRE_REGISTRATION_RATE_LIMIT=False,
        )
        self.name = "AK-47 | Redline (Field-Tested)"

    def tearDown(self) -> None:
        MarketService.clear_price_cache()
        db._DB_PATH = self._previous_db_path
        self._temp_dir.cleanup()

    def test_first_and_repeat_search_track_only_once(self) -> None:
        service = MarketService(FakeSteamDT())
        first = service.fetch_and_track(self.name)
        second = service.fetch_and_track(self.name)

        self.assertEqual(len(db.get_tracked_items()), 1)
        self.assertEqual(first.current_price, 156.8)
        self.assertTrue(second.history)
        self.assertEqual(db.get_tracked_item(self.name)["canonical_platform"], "BUFF")

    def test_price_cache_is_shared_across_market_service_instances(self) -> None:
        class CachedSteamDT(FakeSteamDT):
            cache_namespace = "test-price-cache"
            calls = 0

            def get_price_single(self, market_hash_name: str) -> list[dict]:
                type(self).calls += 1
                return super().get_price_single(market_hash_name)

        MarketService.clear_price_cache()
        first = MarketService(CachedSteamDT()).get_market_data(self.name)
        second = MarketService(CachedSteamDT()).get_market_data(self.name)

        self.assertEqual(first.current_price, second.current_price)
        self.assertEqual(CachedSteamDT.calls, 1)
        MarketService.clear_price_cache()

    def test_price_cache_coalesces_concurrent_requests_for_same_item(self) -> None:
        class SlowSteamDT(FakeSteamDT):
            cache_namespace = "test-concurrent-price-cache"
            request_deadline_seconds = 1.0
            calls = 0
            started = threading.Event()
            release = threading.Event()

            def get_price_single(self, market_hash_name: str) -> list[dict]:
                type(self).calls += 1
                type(self).started.set()
                type(self).release.wait(timeout=1)
                return super().get_price_single(market_hash_name)

        MarketService.clear_price_cache()
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(MarketService(SlowSteamDT()).get_market_data, self.name)
            self.assertTrue(SlowSteamDT.started.wait(timeout=1))
            second = executor.submit(MarketService(SlowSteamDT()).get_market_data, self.name)
            time.sleep(0.05)
            SlowSteamDT.release.set()
            first_result = first.result(timeout=2)
            second_result = second.result(timeout=2)

        self.assertEqual(first_result.current_price, second_result.current_price)
        self.assertEqual(SlowSteamDT.calls, 1)

    def test_interactive_steamdt_client_has_seven_second_network_budget(self) -> None:
        client = create_interactive_client("test-key")
        self.assertEqual(client._timeout, INTERACTIVE_TIMEOUT)
        self.assertEqual(client._max_retries, 0)
        self.assertEqual(client.request_deadline_seconds, 7.0)

    def test_remote_suggestions_use_short_timeouts_and_cache_result(self) -> None:
        external = SimpleNamespace(
            name="External Item (Field-Tested)",
            market_hash_name="External Item (Field-Tested)",
        )
        with patch(
            "src.services.suggestion_service.resolve_common_chinese_name",
            return_value=None,
        ), patch(
            "src.services.suggestion_service.suggest_common_chinese_items",
            return_value=[],
        ), patch(
            "src.api.client.YouPinClient"
        ) as youpin_class, patch(
            "src.services.suggestion_service.SteamMarketNameResolver"
        ) as steam_class, patch.dict(
            os.environ,
            {"YOUPIN_COOKIE": "test", "ENABLE_YOUPIN_SOURCE": "true"},
            clear=False,
        ):
            youpin_class.return_value.search.return_value = []
            steam_class.return_value.search.return_value = [external]
            first = get_suggestions("外部缓存测试")
            second = get_suggestions("外部缓存测试")

        self.assertEqual(first, second)
        youpin_class.assert_called_once_with(timeout=(0.5, 1.0), max_retries=0)
        steam_class.assert_called_once_with(timeout=(0.5, 1.0))
        steam_class.return_value.search.assert_called_once()

    def test_kline_backfill_writes_historical_close_prices(self) -> None:
        service = MarketService(FakeSteamDT())
        inserted = service.backfill_year_history(self.name, self.name)
        history = db.get_price_history(self.name, days=2000)
        self.assertEqual(inserted, 2)
        self.assertEqual([row["price"] for row in history], [101.0, 111.0])

    def test_web_trend_backfill_synchronizes_price_and_listing_count(self) -> None:
        class WebTrend:
            def get_year_trend(self, market_hash_name: str) -> list[list]:
                return [
                    ["1757289600", 101.5, 320, 100, 10, 0, 0, "1000"],
                    ["1757376000", 103.0, 287, 102, 12, 0, 0, "1001"],
                ]

        service = MarketService(FakeSteamDT(), web_trend_client=WebTrend())
        inserted = service.backfill_year_history(self.name, self.name)
        history = db.get_price_history(self.name, days=2000)

        self.assertEqual(inserted, 2)
        self.assertEqual([row["price"] for row in history], [101.5, 103.0])
        self.assertEqual([row["listing_count"] for row in history], [320, 287])
        self.assertTrue(all(row["source"] == "steamdt_web_trend:all" for row in history))

    def test_web_trend_backfill_updates_existing_daily_kline_listing_count(self) -> None:
        created_at = "2025-09-08 00:00:00"
        db.add_price_history(
            self.name,
            self.name,
            99.0,
            source="steamdt_kline:steam",
            created_at=created_at,
        )

        class WebTrend:
            def get_year_trend(self, market_hash_name: str) -> list[list]:
                return [["1757289600", 101.5, 320]]

        MarketService(FakeSteamDT(), web_trend_client=WebTrend()).backfill_year_history(
            self.name, self.name,
        )
        history = db.get_price_history(self.name, days=2000)

        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["price"], 101.5)
        self.assertEqual(history[0]["listing_count"], 320)
        self.assertEqual(history[0]["source"], "steamdt_web_trend:all")

    def test_web_trend_backfill_keeps_hourly_points_out_of_daily_metrics(self) -> None:
        now_epoch = int(datetime.now().timestamp())

        class WebTrend:
            def get_trends(self, market_hash_name: str) -> dict[str, list[list]]:
                return {
                    "hourly": [
                        [str(now_epoch - 3600), 101.5, 320],
                        [str(now_epoch), 102.0, 315],
                    ],
                    "daily": [[str(now_epoch - 86400), 100.0, 330]],
                }

        inserted = MarketService(
            FakeSteamDT(), web_trend_client=WebTrend(),
        ).backfill_year_history(self.name, self.name)

        self.assertEqual(inserted, 3)
        self.assertEqual(len(db.get_price_history(self.name, days=2000)), 1)
        hourly = db.get_hourly_price_history(self.name, days=90)
        self.assertEqual([row["price"] for row in hourly], [101.5, 102.0])
        self.assertTrue(all(row["source"].endswith(":hourly") for row in hourly))

    def test_hourly_trend_persists_estimated_transactions_for_24h_summary(self) -> None:
        now_epoch = int(datetime.now().timestamp())

        class WebTrend:
            def get_trends(self, market_hash_name: str) -> dict[str, list[list]]:
                return {
                    "hourly": [
                        [str(now_epoch - 3600), 101.5, 320, 100, 10, 2111.38, 3, "1000"],
                        [str(now_epoch), 102.0, 315, 101, 11, 1400.0, 2, "1001"],
                    ],
                    "daily": [[str(now_epoch - 86400), 100.0, 330]],
                }

        service = MarketService(FakeSteamDT(), web_trend_client=WebTrend())
        service.backfill_year_history(self.name, self.name)
        summary = db.get_hourly_transaction_summary(self.name)
        market = MarketService(FakeSteamDT()).get_market_data(self.name)

        self.assertEqual(summary["transaction_count"], 5)
        self.assertAlmostEqual(summary["transaction_amount"], 3511.38)
        self.assertEqual(market.transaction_count_24h, 5)
        self.assertEqual(market.transaction_observed_hours, 2)
        self.assertEqual(market.data_sources["transactions"], "steamdt_estimated")

    def test_quote_validation_rejects_stale_and_inverted_bids(self) -> None:
        now = 1_800_000_000
        raw = [
            {"platform": "YOUPIN", "sellPrice": 705, "sellCount": 20,
             "biddingPrice": 695, "biddingCount": 5, "updateTime": now - 60},
            {"platform": "C5", "sellPrice": 720, "sellCount": 10,
             "biddingPrice": 790, "biddingCount": 3, "updateTime": now - 60},
            {"platform": "BUFF", "sellPrice": 700, "sellCount": 10,
             "biddingPrice": 690, "biddingCount": 3, "updateTime": now - 901},
        ]

        with patch("src.services.market_service.time.time", return_value=now):
            rows = MarketService._normalize_listings(raw)

        by_platform = {row["platform"]: row for row in rows}
        self.assertTrue(by_platform["YOUPIN"]["bid_valid"])
        self.assertFalse(by_platform["C5"]["bid_valid"])
        self.assertIn("inverted_own_book", by_platform["C5"]["validation_flags"])
        self.assertFalse(by_platform["BUFF"]["ask_valid"])
        self.assertIn("stale_quote", by_platform["BUFF"]["validation_flags"])
        self.assertIsNone(MarketService._build_liquidity_snapshot(rows)["slippage"])

    def test_web_trend_failure_falls_back_to_official_price_kline(self) -> None:
        class UnavailableWebTrend:
            def get_year_trend(self, market_hash_name: str) -> list[list]:
                raise SteamDTWebTrendError("unavailable")

        inserted = MarketService(
            FakeSteamDT(), web_trend_client=UnavailableWebTrend(),
        ).backfill_year_history(self.name, self.name)
        history = db.get_price_history(self.name, days=2000)

        self.assertEqual(inserted, 2)
        self.assertTrue(all(row["source"].startswith("steamdt_kline:") for row in history))
        # 回退到 K 线后没有任何同步口径的点，读取侧据此判定这是一次退化同步。
        self.assertIsNone(db.get_latest_synchronized_history_at(self.name))

    def test_web_trend_without_usable_daily_points_logs_and_falls_back(self) -> None:
        class EmptyWebTrend:
            def get_trends(self, market_hash_name: str) -> dict[str, list[list]]:
                return {"hourly": [], "daily": []}

        with self.assertLogs("src.services.market_service", level="WARNING") as captured:
            inserted = MarketService(
                FakeSteamDT(), web_trend_client=EmptyWebTrend(),
            ).backfill_year_history(self.name, self.name)

        # 拿到响应但 0 个可用点时必须留下日志，不能再静默落进 K 线分支。
        self.assertTrue(any("no usable daily points" in line for line in captured.output))
        self.assertEqual(inserted, 2)
        self.assertIsNone(db.get_latest_synchronized_history_at(self.name))

    def test_hourly_only_trend_persists_hourly_points_then_falls_back(self) -> None:
        now_epoch = int(datetime.now().timestamp())

        class HourlyOnlyTrend:
            def get_trends(self, market_hash_name: str) -> dict[str, list[list]]:
                return {
                    "hourly": [[str(now_epoch), 100.0, 321, 99, 10, 1000.0, 3, "1"]],
                    "daily": [],
                }

        inserted = MarketService(
            FakeSteamDT(), web_trend_client=HourlyOnlyTrend(),
        ).backfill_year_history(self.name, self.name)

        # 只有小时线时先落盘小时点，价格仍走 K 线兜底，数据不该整段丢弃。
        self.assertEqual(len(db.get_hourly_price_history(self.name, days=1)), 1)
        self.assertEqual(inserted, 2)

    def test_kline_backfill_follows_current_lowest_price_platform(self) -> None:
        class PlatformAwareSteamDT(FakeSteamDT):
            requested_platforms: list[str] = []

            def get_price_kline(self, market_hash_name: str, **kwargs) -> list[list]:
                self.requested_platforms.append(kwargs["platform"])
                if kwargs["platform"] == "YOUPIN":
                    return [["1757289600", 110, 112, 109, 111]]
                return []

            def get_price_single(self, market_hash_name: str) -> list[dict]:
                return [
                    {"platform": "YOUPIN", "sellPrice": 14500, "sellCount": 10},
                    {"platform": "BUFF", "sellPrice": 14600, "sellCount": 8},
                    {"platform": "STEAM", "sellPrice": 0, "sellCount": 0},
                ]

        client = PlatformAwareSteamDT()
        inserted = MarketService(client).backfill_year_history(
            self.name, self.name, preferred_platform="YOUPIN"
        )
        self.assertEqual(inserted, 1)
        self.assertEqual(client.requested_platforms, ["YOUPIN"])
        self.assertEqual(db.get_price_history(self.name, days=2000)[0]["source"], "steamdt_kline:youpin")

    def test_history_backfill_job_lifecycle_and_retry(self) -> None:
        queued = db.queue_history_backfill(self.name, self.name, available_days=2)
        self.assertEqual(queued["status"], "queued")
        self.assertEqual(db.claim_history_backfill(self.name)["status"], "running")
        self.assertIsNone(db.claim_history_backfill(self.name))
        db.update_history_backfill_job(
            self.name, status="completed", available_days=29,
            expected_points=29, inserted_points=27, finished=True,
        )
        completed = db.get_history_backfill_job(self.name)
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(completed["expected_points"], 29)
        retried = db.queue_history_backfill(self.name, self.name, available_days=29, retry=True)
        self.assertEqual(retried["status"], "queued")
        self.assertEqual(retried["inserted_points"], 0)

    def test_stale_running_history_backfill_is_requeued(self) -> None:
        db.queue_history_backfill(self.name, self.name, available_days=2)
        db.claim_history_backfill(self.name)
        self.assertEqual(
            db.queue_history_backfill(self.name, self.name, available_days=2, retry=True)["status"],
            "running",
        )
        conn = db.get_conn()
        conn.execute(
            "UPDATE history_backfill_jobs SET started_at = datetime('now', '-2 hours') WHERE market_hash_name = ?",
            (self.name,),
        )
        conn.commit()
        conn.close()
        self.assertEqual(
            db.queue_history_backfill(self.name, self.name, available_days=2)["status"],
            "queued",
        )

    def test_empty_completed_history_job_is_requeued_after_platform_fix(self) -> None:
        db.queue_history_backfill(self.name, self.name, available_days=1)
        db.claim_history_backfill(self.name)
        db.update_history_backfill_job(
            self.name, status="completed", available_days=1,
            expected_points=0, inserted_points=0, finished=True,
        )
        queued = db.queue_history_backfill(self.name, self.name, available_days=1)
        self.assertEqual(queued["status"], "queued")
        self.assertIsNone(queued["expected_points"])

    def test_current_completed_history_job_is_not_requeued_forever(self) -> None:
        db.queue_history_backfill(self.name, self.name, available_days=1)
        db.claim_history_backfill(self.name)
        db.update_history_backfill_job(
            self.name, status="completed", available_days=1,
            expected_points=365, inserted_points=0, sync_version=1, finished=True,
        )

        completed = db.queue_history_backfill(self.name, self.name, available_days=1)

        self.assertEqual(completed["status"], "completed")
        self.assertEqual(completed["sync_version"], 1)

    def test_only_legacy_completed_sync_requests_automatic_upgrade(self) -> None:
        import src.web_server as web_server

        current_job = {"status": "completed", "sync_version": web_server._HISTORY_SYNC_VERSION}
        legacy_job = {"status": "completed", "sync_version": web_server._HISTORY_SYNC_VERSION - 1}

        self.assertFalse(web_server._needs_synchronized_history(current_job, listing_days=5))
        self.assertTrue(web_server._needs_synchronized_history(legacy_job, listing_days=5))

    def test_completed_sync_is_retried_when_hourly_rows_are_incomplete(self) -> None:
        import src.web_server as web_server

        job = {
            "status": "completed",
            "sync_version": web_server._HISTORY_SYNC_VERSION,
            "expected_points": 2376,
            "available_days": 365,
        }

        self.assertTrue(web_server._needs_synchronized_history(
            job, listing_days=365, hourly_points=168,
        ))
        self.assertFalse(web_server._needs_synchronized_history(
            job, listing_days=365, hourly_points=1900,
        ))
        self.assertTrue(web_server._needs_synchronized_history(
            job, listing_days=93, hourly_points=1900,
        ))

    def test_insufficient_and_complete_history_metrics(self) -> None:
        now = datetime(2026, 9, 8, 12, 0, 0)
        short_history = [
            {"created_at": (now - timedelta(days=1)).isoformat(sep=" "), "price": 100},
            {"created_at": now.isoformat(sep=" "), "price": 101},
        ]
        self.assertTrue(calculate_market_metrics(short_history, 101, now=now)["data_insufficient"])

        full_history = [
            {
                "created_at": (now - timedelta(days=30 - day)).isoformat(sep=" "),
                "price": 100 + day,
                "listing_count": 200 - day,
                "volume": 50 + day,
            }
            for day in range(31)
        ]
        metrics = calculate_market_metrics(full_history, 130, now=now)
        self.assertFalse(metrics["data_insufficient"])
        self.assertIsNotNone(metrics["avg_price_7d"])
        self.assertIsInstance(metrics["quant_score"], int)

    def test_ai_failure_returns_status_instead_of_raising(self) -> None:
        market = self._market_data()
        report = AIAnalyzer(api_key="test-key", session=FailingSession()).analyze(market, {})
        self.assertEqual(report.status, "failed")
        self.assertIsNone(report.content)

    def test_ai_invalid_key_returns_safe_actionable_error(self) -> None:
        report = AIAnalyzer(api_key="test-key", session=UnauthorizedSession()).analyze(self._market_data(), {})
        self.assertEqual(report.status, "failed")
        self.assertEqual(report.error, "DeepSeek API Key 无效或已失效")

    def test_ai_uses_windows_user_key_when_process_environment_is_stale(self) -> None:
        with patch.dict(os.environ, {}, clear=True), patch.object(
            ai_analyzer, "_read_windows_user_env", return_value="registry-key"
        ):
            self.assertEqual(AIAnalyzer()._api_key, "registry-key")

    def test_ai_report_cleanup_removes_markdown_prefixes(self) -> None:
        content = "### 市场判断\n- 保持观望\n* 注意波动\n1. 不追高"
        self.assertEqual(_clean_report_content(content), "市场判断\n\n保持观望\n\n注意波动\n\n不追高")

    def test_ai_report_cleanup_limits_length(self) -> None:
        content = "第一句。" * 80
        self.assertLessEqual(len(_clean_report_content(content)), 160)

    def test_collector_continues_after_one_item_fails(self) -> None:
        db.track_item("working", "working")
        db.track_item("broken", "broken")
        PriceCollector(FakeSteamDT(), interval_minutes=1)._tick()
        self.assertEqual(len(db.get_price_history("working", days=1)), 1)
        self.assertEqual(db.get_price_history("broken", days=1), [])

    def test_single_proxy_hop_supplies_client_ip_to_rate_limits(self) -> None:
        import src.web_server as web_server

        proxy = web_server.app.wsgi_app
        self.assertIsInstance(proxy, ProxyFix)
        self.assertEqual((proxy.x_for, proxy.x_proto, proxy.x_host), (1, 1, 1))

        web_server._rate_limits.clear()
        with patch.object(web_server, "_check_rate", return_value=True) as check_rate:
            response = web_server.app.test_client().get(
                "/api/auth/me",
                headers={
                    "X-Forwarded-For": "198.51.100.24",
                    "X-Forwarded-Proto": "https",
                    "X-Forwarded-Host": "cs2ins.site",
                },
            )

        self.assertEqual(response.status_code, 200)
        keys = [call.args[0] for call in check_rate.call_args_list]
        self.assertIn("global:198.51.100.24", keys)
        self.assertIn("auth:198.51.100.24", keys)

    def test_cookie_free_v5_api_and_steamdt_error(self) -> None:
        import src.web_server as web_server

        with patch.dict(os.environ, {"STEAMDT_API_KEY": "test-key"}, clear=True), \
             patch.object(ai_analyzer, "_read_windows_user_env", return_value=""), \
            patch.object(web_server, "AIAnalyzer") as ai_analyzer_class, \
            patch.object(web_server, "MarketService") as service_class, \
            patch.object(web_server, "SteamMarketNameResolver") as resolver_class, \
            patch.object(web_server, "submit_background_task", side_effect=run_background_now), \
            patch.object(web_server, "_backfill_history_async"):
            service_class.return_value.get_market_data.return_value = self._market_data()
            resolver_class.return_value.resolve.return_value = None
            resolver_class.return_value.search.return_value = []
            web_server._rate_limits.clear()
            client = web_server.app.test_client()
            response = client.get(f"/api/analyze?keyword={self.name}")
            body = response.get_json()
            self.assertEqual(response.status_code, 200)
            self.assertTrue(body["success"])
            self.assertTrue(body["data"]["v5"])
            self.assertEqual(body["data"]["ai_report"]["status"], "not_requested")
            self.assertTrue(body["data"]["ai_context_id"])
            ai_analyzer_class.assert_not_called()

            # 行情接口不再直接调用付费 AI；旧参数会被安全忽略。
            ai_response = client.get(f"/api/analyze?keyword={self.name}&include_ai=true")
            self.assertEqual(ai_response.get_json()["data"]["ai_report"]["status"], "not_requested")
            ai_analyzer_class.assert_not_called()

            suggestion = client.get("/api/suggest?keyword=AK")
            self.assertTrue(suggestion.get_json()["success"])

            service_class.return_value.get_market_data.side_effect = SteamDTAPIError("unavailable")
            error_response = client.get(f"/api/analyze?keyword={self.name}")
            self.assertEqual(error_response.status_code, 502)

    def test_blocked_background_persistence_does_not_delay_analysis_response(self) -> None:
        import src.web_server as web_server

        release = threading.Event()

        def blocked_persistence(*args, **kwargs) -> None:
            release.wait(timeout=1)

        market = self._market_data()
        try:
            with patch.dict(os.environ, {"STEAMDT_API_KEY": "test-key"}, clear=True), \
                 patch.object(web_server, "MarketService") as service_class, \
                 patch.object(web_server, "_persist_web_analysis", side_effect=blocked_persistence):
                service_class.return_value.get_market_data.return_value = market
                web_server._rate_limits.clear()
                started_at = time.monotonic()
                response = web_server.app.test_client().get(
                    "/api/analyze",
                    query_string={
                        "keyword": market.item_name,
                        "market_hash_name": market.market_hash_name,
                    },
                )
                duration = time.monotonic() - started_at
        finally:
            release.set()
            drain_background_tasks()

        self.assertEqual(response.status_code, 200)
        self.assertLess(duration, 0.5)

    def test_missing_steam_listing_is_not_reported_as_zero_price(self) -> None:
        import src.web_server as web_server

        market = self._market_data()
        market.platform_prices = [
            {"platform": "YOUPIN", "sell_price": 156.8, "sell_count": 10,
             "bidding_price": 150.0, "bidding_count": 4}
        ]
        data = web_server._serialize_v5_result(
            market,
            calculate_market_metrics([], market.current_price),
            {"status": "not_requested"},
        )
        self.assertIsNone(data["steam_price"])
        self.assertIsNone(data["discount_rate"])

    def test_trend_data_exposes_real_listing_snapshots_not_volume(self) -> None:
        import src.web_server as web_server

        market = self._market_data()
        market.history = [{
            "created_at": "2026-09-25 12:00:00",
            "price": 156.8,
            "listing_count": 338,
            "volume": None,
            "source": "steamdt:buff",
        }]
        data = web_server._serialize_v5_result(
            market,
            calculate_market_metrics(market.history, market.current_price),
            {"status": "not_requested"},
        )

        self.assertEqual(data["trend_data"][0]["listing_count"], 338)
        self.assertNotIn("volume", data["trend_data"][0])

    def test_chinese_name_resolver_extracts_english_market_hash_name(self) -> None:
        class Response:
            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict:
                return {
                    "success": True,
                    "results_html": (
                        '<a href="https://steamcommunity.com/market/listings/730/'
                        'AK-47%20%7C%20Redline%20%28Field-Tested%29">'
                        '<span class="market_listing_item_name">AK-47 | 红线 (略有磨损)</span></a>'
                    ),
                }

        class Session:
            def get(self, url, **kwargs):
                self.params = kwargs["params"]
                return Response()

        session = Session()
        item = SteamMarketNameResolver(session=session).resolve("AK-47 | 红线 (略有磨损)")
        self.assertIsNotNone(item)
        self.assertEqual(item.market_hash_name, "AK-47 | Redline (Field-Tested)")
        self.assertEqual(session.params["l"], "schinese")

    def test_common_chinese_name_has_local_rate_limit_fallback(self) -> None:
        item = resolve_common_chinese_name("AK-47 | 红线 (略有磨损)")
        self.assertIsNotNone(item)
        self.assertEqual(item.market_hash_name, "AK-47 | Redline (Minimal Wear)")

    def test_common_chinese_keyword_returns_chinese_choices(self) -> None:
        items = suggest_common_chinese_items("红线")
        self.assertGreaterEqual(len(items), 1)
        self.assertTrue(all("红线" in item.name for item in items))
        self.assertTrue(all("Redline" not in item.name for item in items))

    def test_catalog_search_ignores_pipe_and_uses_real_wears(self) -> None:
        with_pipe = suggest_common_chinese_items("M4A4 | 皇帝")
        without_pipe = suggest_common_chinese_items("M4A4皇帝")
        self.assertEqual(with_pipe, without_pipe)
        self.assertEqual(len(with_pipe), 5)
        self.assertEqual(
            with_pipe[0].market_hash_name,
            "M4A4 | The Emperor (Factory New)",
        )

    def test_m4a1_s_quick_search_resolves_locally(self) -> None:
        with patch(
            "src.services.suggestion_service.SteamMarketNameResolver.search",
            side_effect=AssertionError("local quick search must not call Steam"),
        ):
            suggestions = get_suggestions("M4A1-S | 印花集")

        self.assertEqual(len(suggestions), 1)
        self.assertEqual(suggestions[0]["name"], "M4A1消音版 | 印花集")
        self.assertEqual(
            suggestions[0]["hash_name"],
            "M4A1-S | Printstream (Field-Tested)",
        )

    def test_item_images_resolve_market_variants_and_localized_names(self) -> None:
        expected = "/skins/ak-47/redline.webp"
        self.assertEqual(resolve_item_image("AK-47 | Redline (Field-Tested)"), expected)
        self.assertEqual(resolve_item_image("StatTrak™ AK-47 | Redline (Minimal Wear)"), expected)
        self.assertEqual(resolve_item_image("AK-47 | 红线 (久经沙场)"), expected)
        self.assertEqual(
            resolve_item_image("★ Bayonet | Doppler Phase 2 (Factory New)"),
            "/skins/bayonet/doppler-phase-2.webp",
        )
        self.assertEqual(
            resolve_item_image("★ Butterfly Knife | Vanilla"),
            "/skins/butterfly-knife/vanilla.webp",
        )
        self.assertEqual(
            resolve_item_image("★ Sport Gloves | Amphibious (Factory New)"),
            "/skins/sport-gloves/amphibious.webp",
        )
        self.assertEqual(
            resolve_item_image("★ Butterfly Knife | Doppler (Factory New)"),
            "/skins/butterfly-knife/doppler-phase-1.webp",
        )

    def test_catalog_localization_matches_complete_item_only(self) -> None:
        self.assertEqual(
            localize_market_hash_name("★ Sport Gloves | Amphibious (Minimal Wear)"),
            "运动手套（★） | 双栖 (略有磨损)",
        )
        self.assertEqual(
            localize_market_hash_name("★ Butterfly Knife | Doppler Phase 2 (Factory New)"),
            "蝴蝶刀（★） | 多普勒阶段 2 (崭新出厂)",
        )
        self.assertEqual(
            localize_market_hash_name("StatTrak™ AWP | Capillary (Field-Tested)"),
            "AWP（StatTrak™） | 毛细血管 (久经沙场)",
        )
        self.assertEqual(
            localize_market_hash_name("Souvenir AK-47 | Safety Net (Minimal Wear)"),
            "AK-47（纪念品） | 安全网 (略有磨损)",
        )
        self.assertEqual(
            localize_market_hash_name("Unknown | Redline (Field-Tested)"),
            "Unknown | Redline (Field-Tested)",
        )

    def test_english_suggestion_uses_catalog_name_and_preserves_hash(self) -> None:
        suggestions = get_suggestions("★ Sport Gloves | Amphibious")
        self.assertEqual(len(suggestions), 1)
        self.assertEqual(suggestions[0]["name"], "运动手套（★） | 双栖")
        self.assertEqual(
            {wear["hash_name"] for wear in suggestions[0]["wear_options"]},
            {f"★ Sport Gloves | Amphibious ({wear})" for wear in (
                "Factory New", "Minimal Wear", "Field-Tested", "Well-Worn", "Battle-Scarred"
            )},
        )

        import src.web_server as web_server
        response = web_server.app.test_client().get(
            "/api/suggest", query_string={"keyword": "★ Sport Gloves | Amphibious"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["data"][0]["name"], "运动手套（★） | 双栖")

    def test_analysis_and_saved_items_localize_without_changing_identity(self) -> None:
        import src.web_server as web_server

        market = self._market_data()
        result = web_server._serialize_v5_result(
            market, {"data_insufficient": True}, {"status": "not_requested"}
        )
        self.assertEqual(result["name"], "AK-47 | 红线 (久经沙场)")
        self.assertEqual(result["market_hash_name"], self.name)

        client = web_server.app.test_client()
        user = client.post(
            "/api/auth/register",
            json={"username": "localized-saved-items", "password": "test-pass"},
        ).get_json()["data"]
        db.add_favorite(user["id"], 123, self.name, market_hash_name=self.name)
        db.add_history(
            user["id"], self.name,
            json.dumps({"name": self.name, "market_hash_name": self.name}),
        )

        favorite = client.get("/api/favorites").get_json()["data"][0]
        history = client.get("/api/history").get_json()["data"][0]
        self.assertEqual(favorite["name"], "AK-47 | 红线 (久经沙场)")
        self.assertEqual(favorite["market_hash_name"], self.name)
        self.assertEqual(history["display_name"], "AK-47 | 红线 (久经沙场)")
        self.assertEqual(history["keyword"], self.name)
        self.assertEqual(history["market_hash_name"], self.name)

    def test_unknown_item_image_uses_local_placeholder(self) -> None:
        self.assertEqual(resolve_item_image("Unknown | Missing"), "/empty-weapon.webp")

    def test_analyze_without_wear_uses_one_preferred_catalog_wear(self) -> None:
        import src.web_server as web_server

        available = self._market_data()
        available.item_name = "M4A4 | 皇帝 (久经沙场)"
        available.market_hash_name = "M4A4 | The Emperor (Field-Tested)"

        with patch.dict(
            os.environ,
            {
                "STEAMDT_API_KEY": "test-key",
                "ENABLE_YOUPIN_SOURCE": "false",
                "YOUPIN_COOKIE": "",
                "YOUPIN_TOKEN": "",
            },
            clear=False,
        ), patch.object(web_server, "MarketService") as service_class, \
             patch.object(web_server, "submit_background_task", side_effect=run_background_now), \
             patch.object(web_server, "_backfill_history_async"):
            service_class.return_value.get_market_data.return_value = available
            web_server._rate_limits.clear()
            response = web_server.app.test_client().get(
                "/api/analyze", query_string={"keyword": "M4A4 | 皇帝"}
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["data"]["market_hash_name"],
            "M4A4 | The Emperor (Field-Tested)",
        )
        service_class.return_value.get_market_data.assert_called_once_with(
            "M4A4 | 皇帝 (久经沙场)",
            "M4A4 | The Emperor (Field-Tested)",
            history_days=365,
        )

    def test_history_replaces_legacy_placeholder_with_resolved_image(self) -> None:
        import json
        import src.web_server as web_server

        client = web_server.app.test_client()
        user = client.post(
            "/api/auth/register",
            json={"username": "legacy-image", "password": "test-pass"},
        ).get_json()["data"]
        db.add_history(
            user["id"],
            "运动手套（★） | 双栖",
            json.dumps({
                "name": "运动手套（★） | 双栖 (崭新出厂)",
                "market_hash_name": "★ Sport Gloves | Amphibious (Factory New)",
                "image_url": "/empty-weapon.webp",
            }, ensure_ascii=False),
        )

        history = client.get("/api/history").get_json()["data"]
        self.assertEqual(history[0]["image_url"], "/skins/sport-gloves/amphibious.webp")
        self.assertEqual(history[0]["display_name"], "运动手套（★） | 双栖 (崭新出厂)")

    def test_chinese_suggestions_prefer_local_catalog_without_youpin_wait(self) -> None:
        import src.web_server as web_server

        with patch.dict(
            os.environ,
            {"YOUPIN_COOKIE": "test", "ENABLE_YOUPIN_SOURCE": "true"},
            clear=False,
        ), patch("src.api.client.YouPinClient") as client_class:
            client_class.return_value.search.side_effect = AssertionError("local match must not call YouPin")
            web_server._rate_limits.clear()
            body = web_server.app.test_client().get(
                "/api/suggest", query_string={"keyword": "M4A4 | 皇帝"}
            ).get_json()
        self.assertTrue(body["success"])
        client_class.return_value.search.assert_not_called()
        self.assertEqual(body["data"][0]["name"], "M4A4 | 皇帝")
        self.assertEqual(body["data"][0]["hash_name"], "M4A4 | The Emperor (Field-Tested)")
        self.assertEqual(body["data"][0]["image_url"], "/skins/m4a4/the-emperor.webp")
        self.assertEqual(body["data"][0]["wear_options"][0]["name"], "崭新出厂")
        self.assertEqual(body["data"][0]["wear_options"][0]["id"], 0)
        self.assertEqual(
            body["data"][0]["wear_options"][0]["image_url"],
            "/skins/m4a4/the-emperor.webp",
        )

    def test_local_suggestions_do_not_depend_on_optional_youpin(self) -> None:
        import src.web_server as web_server

        with patch.dict(
            os.environ,
            {"YOUPIN_COOKIE": "test", "ENABLE_YOUPIN_SOURCE": "true"},
            clear=False,
        ), patch("src.api.client.YouPinClient") as client_class:
            client_class.return_value.search.side_effect = RuntimeError("unavailable")
            web_server._rate_limits.clear()
            response = web_server.app.test_client().get(
                "/api/suggest", query_string={"keyword": "M4A4 | 皇帝"}
            )

        self.assertEqual(response.status_code, 200)
        client_class.return_value.search.assert_not_called()
        self.assertEqual(response.get_json()["data"][0]["name"], "M4A4 | 皇帝")

    def test_suggestions_preserve_distinct_template_id_for_each_wear(self) -> None:
        import src.web_server as web_server

        templates = [
            SimpleNamespace(
                id=44435,
                commodityName="MP9 | 毛细血管 (崭新出厂)",
                current_price=8.59,
                steam_price=12.58,
                commodityHashName="MP9 | Capillary (Factory New)",
                onSaleCount=501,
                onLeaseCount=0,
            ),
            SimpleNamespace(
                id=1167,
                commodityName="MP9 | 毛细血管 (略有磨损)",
                current_price=7.61,
                steam_price=10.00,
                commodityHashName="MP9 | Capillary (Minimal Wear)",
                onSaleCount=400,
                onLeaseCount=0,
            ),
        ]
        with patch.dict(
            os.environ,
            {"YOUPIN_COOKIE": "test", "ENABLE_YOUPIN_SOURCE": "true"},
            clear=False,
        ), patch("src.api.client.YouPinClient") as client_class:
            client_class.return_value.search.return_value = templates
            web_server._rate_limits.clear()
            body = web_server.app.test_client().get(
                "/api/suggest?keyword=%E5%A4%96%E9%83%A8%E9%A5%B0%E5%93%81"
            ).get_json()

        wears = body["data"][0]["wear_options"]
        self.assertEqual(
            [(wear["id"], wear["hash_name"]) for wear in wears],
            [
                (44435, "MP9 | Capillary (Factory New)"),
                (1167, "MP9 | Capillary (Minimal Wear)"),
            ],
        )

    def test_analyze_template_mapping_and_favorite_lifecycle(self) -> None:
        import src.web_server as web_server

        market_hash_name = "MP9 | Capillary (Factory New)"
        template_id = 44435
        template = SimpleNamespace(
            id=template_id,
            commodityHashName=market_hash_name,
        )
        market = self._market_data()
        market.item_name = "MP9 | 毛细血管"
        market.market_hash_name = market_hash_name

        with patch.dict(
            os.environ,
            {
                "STEAMDT_API_KEY": "test-key",
                "YOUPIN_COOKIE": "test",
                "ENABLE_YOUPIN_SOURCE": "true",
            },
            clear=False,
        ), patch("src.api.client.YouPinClient") as youpin_class, \
             patch.object(web_server, "MarketService") as service_class, \
             patch.object(web_server, "submit_background_task", side_effect=run_background_now), \
             patch.object(web_server, "_backfill_history_async"):
            youpin_class.return_value.search.return_value = [template]
            service_class.return_value.get_market_data.return_value = market
            web_server._rate_limits.clear()
            anonymous = web_server.app.test_client()
            self.assertEqual(
                anonymous.post("/api/favorites", json={"template_id": template_id}).status_code,
                401,
            )

            client = web_server.app.test_client()
            register = client.post(
                "/api/auth/register",
                json={"username": "mapping-test", "password": "test-pass"},
            )
            self.assertEqual(register.status_code, 200)

            response = client.get(
                "/api/analyze",
                query_string={
                    "keyword": "MP9 | 毛细血管",
                    "market_hash_name": market_hash_name,
                    "template_id": template_id,
                },
            )
            data = response.get_json()["data"]
            self.assertEqual(response.status_code, 200)
            self.assertEqual(data["template_id"], template_id)
            self.assertEqual(data["market_hash_name"], market_hash_name)
            self.assertEqual(data["image_url"], "/skins/mp9/capillary.webp")

            resolved_response = client.get(
                "/api/analyze",
                query_string={
                    "keyword": "MP9 | 毛细血管",
                    "market_hash_name": market_hash_name,
                },
            )
            self.assertEqual(
                resolved_response.get_json()["data"]["template_id"],
                web_server._stable_local_template_id(market_hash_name),
            )

            favorite_payload = {
                "template_id": data["template_id"],
                "name": data["name"],
                "current_price": data["current_price"],
                "steam_price": data["steam_price"] or 0,
                "market_hash_name": data["market_hash_name"],
            }
            self.assertEqual(client.post("/api/favorites", json=favorite_payload).status_code, 200)
            self.assertTrue(client.get(f"/api/favorites/check/{template_id}").get_json()["data"])
            favorite = client.get("/api/favorites").get_json()["data"][0]
            self.assertEqual(favorite["template_id"], template_id)
            self.assertEqual(favorite["market_hash_name"], market_hash_name)
            self.assertEqual(favorite["image_url"], "/skins/mp9/capillary.webp")
            history = client.get("/api/history").get_json()["data"][0]
            self.assertEqual(history["keyword"], "MP9 | 毛细血管")
            self.assertEqual(history["market_hash_name"], market_hash_name)
            self.assertEqual(history["image_url"], "/skins/mp9/capillary.webp")
            self.assertEqual(client.delete(f"/api/favorites/{template_id}").status_code, 200)
            self.assertFalse(client.get(f"/api/favorites/check/{template_id}").get_json()["data"])
            local_favorite = client.post(
                "/api/favorites", json={**favorite_payload, "template_id": 0}
            )
            self.assertEqual(local_favorite.status_code, 200)
            local_template_id = local_favorite.get_json()["data"]["template_id"]
            self.assertEqual(
                local_template_id,
                web_server._stable_local_template_id(market_hash_name),
            )
            self.assertTrue(client.get(f"/api/favorites/check/{local_template_id}").get_json()["data"])
            self.assertEqual(client.delete(f"/api/favorites/{local_template_id}").status_code, 200)
            self.assertEqual(
                client.post("/api/favorites", json={**favorite_payload, "template_id": 999999}).status_code,
                400,
            )

    def test_local_template_id_keeps_favorites_working_without_youpin(self) -> None:
        import src.web_server as web_server

        market_hash_name = "Desert Eagle | Printstream (Factory New)"
        market = self._market_data()
        market.item_name = "沙漠之鹰 | 印花集"
        market.market_hash_name = market_hash_name

        with patch.dict(
            os.environ,
            {
                "STEAMDT_API_KEY": "test-key",
                "YOUPIN_COOKIE": "test",
                "ENABLE_YOUPIN_SOURCE": "true",
            },
            clear=False,
        ), patch("src.api.client.YouPinClient") as youpin_class, \
             patch.object(web_server, "MarketService") as service_class, \
             patch.object(web_server, "submit_background_task", side_effect=run_background_now), \
             patch.object(web_server, "_backfill_history_async"):
            youpin_class.return_value.search.side_effect = AssertionError(
                "local analysis identity must not call YouPin"
            )
            service_class.return_value.get_market_data.return_value = market
            web_server._rate_limits.clear()
            client = web_server.app.test_client()
            self.assertEqual(client.post(
                "/api/auth/register",
                json={"username": "local-favorite", "password": "test-pass"},
            ).status_code, 200)

            response = client.get("/api/analyze", query_string={
                "keyword": "沙漠之鹰 | 印花集",
                "market_hash_name": market_hash_name,
            })
            self.assertEqual(response.status_code, 200)
            data = response.get_json()["data"]
            local_template_id = web_server._stable_local_template_id(market_hash_name)
            self.assertEqual(data["template_id"], local_template_id)
            youpin_class.return_value.search.assert_not_called()

            saved = client.post("/api/favorites", json={
                "template_id": 0,
                "name": data["name"],
                "current_price": data["current_price"],
                "steam_price": data["steam_price"] or 0,
                "market_hash_name": market_hash_name,
            })
            self.assertEqual(saved.status_code, 200)
            self.assertEqual(saved.get_json()["data"]["template_id"], local_template_id)
            self.assertTrue(client.get(
                f"/api/favorites/check/{local_template_id}"
            ).get_json()["data"])

    def test_clear_history_requires_login_and_is_scoped_to_current_user(self) -> None:
        import src.web_server as web_server

        anonymous = web_server.app.test_client()
        self.assertEqual(anonymous.delete("/api/history").status_code, 401)

        first = web_server.app.test_client()
        first_user = first.post(
            "/api/auth/register",
            json={"username": "history-first", "password": "test-pass"},
        ).get_json()["data"]
        second = web_server.app.test_client()
        second_user = second.post(
            "/api/auth/register",
            json={"username": "history-second", "password": "test-pass"},
        ).get_json()["data"]
        db.add_history(first_user["id"], "AK-47 | 红线")
        db.add_history(second_user["id"], "AWP | 二西莫夫")

        response = first.delete("/api/history")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["data"]["deleted"], 1)
        self.assertEqual(first.get("/api/history").get_json()["data"], [])
        self.assertEqual(len(second.get("/api/history").get_json()["data"]), 1)

        repeat = first.delete("/api/history")
        self.assertEqual(repeat.status_code, 200)
        self.assertEqual(repeat.get_json()["data"]["deleted"], 0)

    def test_analyze_rejects_template_id_for_different_wear(self) -> None:
        import src.web_server as web_server

        with patch.dict(
            os.environ,
            {
                "STEAMDT_API_KEY": "test-key", "YOUPIN_COOKIE": "test",
                # 与同文件其它用例一致：不依赖开发机 shell 里 ENABLE_YOUPIN_SOURCE
                # 的取值，否则会绕过模板映射去真调 SteamDT 并返回 502。
                "ENABLE_YOUPIN_SOURCE": "true",
            },
            clear=False,
        ), patch("src.api.client.YouPinClient") as youpin_class:
            youpin_class.return_value.search.return_value = [
                SimpleNamespace(id=44435, commodityHashName="MP9 | Capillary (Factory New)")
            ]
            web_server._rate_limits.clear()
            response = web_server.app.test_client().get(
                "/api/analyze",
                query_string={
                    "keyword": "MP9 | 毛细血管",
                    "market_hash_name": "MP9 | Capillary (Factory New)",
                    "template_id": 1167,
                },
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("不匹配", response.get_json()["error"])

    def _market_data(self) -> MarketData:
        return MarketData(
            item_name=self.name,
            market_hash_name=self.name,
            current_price=156.8,
            lowest_price=156.8,
            listing_count=338,
            volume_24h=None,
            platform_prices=[
                {"platform": "STEAM", "sell_price": 200.0, "sell_count": 10, "bidding_price": 190.0, "bidding_count": 4}
            ],
            history=[],
            data_sources={"steamdt": "ok", "local_history": "empty", "youpin": "not_used"},
        )


if __name__ == "__main__":
    unittest.main()
