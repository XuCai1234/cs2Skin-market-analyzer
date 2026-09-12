"""V5 核心数据链回归测试（不访问真实外部 API）。"""
from __future__ import annotations

from datetime import datetime, timedelta
import os
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import requests

from src import db
from src.ai import analyzer as ai_analyzer
from src.ai.analyzer import AIAnalyzer, _clean_report_content
from src.analyzer.market_metrics import calculate_market_metrics
from src.api.steamdt import SteamDTAPIError
from src.scheduler import PriceCollector
from src.services.item_resolver import (
    SteamMarketNameResolver,
    resolve_common_chinese_name,
    suggest_common_chinese_items,
)
from src.services.market_service import MarketData, MarketService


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
        self.name = "AK-47 | Redline (Field-Tested)"

    def tearDown(self) -> None:
        db._DB_PATH = self._previous_db_path
        self._temp_dir.cleanup()

    def test_first_and_repeat_search_track_only_once(self) -> None:
        service = MarketService(FakeSteamDT())
        first = service.fetch_and_track(self.name)
        second = service.fetch_and_track(self.name)

        self.assertEqual(len(db.get_tracked_items()), 1)
        self.assertEqual(first.current_price, 156.8)
        self.assertTrue(second.history)

    def test_kline_backfill_writes_historical_close_prices(self) -> None:
        service = MarketService(FakeSteamDT())
        inserted = service.backfill_year_history(self.name, self.name)
        history = db.get_price_history(self.name, days=2000)
        self.assertEqual(inserted, 2)
        self.assertEqual([row["price"] for row in history], [101.0, 111.0])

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

    def test_cookie_free_v5_api_and_steamdt_error(self) -> None:
        import src.web_server as web_server

        with patch.dict(os.environ, {"STEAMDT_API_KEY": "test-key"}, clear=True), \
             patch.object(ai_analyzer, "_read_windows_user_env", return_value=""), \
            patch.object(web_server, "AIAnalyzer") as ai_analyzer_class, \
            patch.object(web_server, "MarketService") as service_class, \
            patch.object(web_server, "SteamMarketNameResolver") as resolver_class, \
            patch.object(web_server, "_backfill_history_async"):
            service_class.return_value.fetch_and_track.return_value = self._market_data()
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
            ai_analyzer_class.assert_not_called()

            ai_analyzer_class.return_value.analyze.return_value.to_dict.return_value = {
                "status": "ok", "content": "简短报告", "provider": "deepseek", "error": None
            }
            ai_response = client.get(f"/api/analyze?keyword={self.name}&include_ai=true")
            self.assertEqual(ai_response.get_json()["data"]["ai_report"]["status"], "ok")
            ai_analyzer_class.return_value.analyze.assert_called_once()

            suggestion = client.get("/api/suggest?keyword=AK")
            self.assertTrue(suggestion.get_json()["success"])

            service_class.return_value.fetch_and_track.side_effect = SteamDTAPIError("unavailable")
            error_response = client.get(f"/api/analyze?keyword={self.name}")
            self.assertEqual(error_response.status_code, 502)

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

    def test_chinese_suggestions_prefer_optional_youpin_and_hide_english_name(self) -> None:
        import src.web_server as web_server

        template = SimpleNamespace(
            id=1,
            commodityName="AK-47 | 红线 (略有磨损)",
            current_price=156.8,
            steam_price=200.0,
            commodityHashName="AK-47 | Redline (Minimal Wear)",
            onSaleCount=328,
            onLeaseCount=4,
        )
        with patch.dict(
            os.environ,
            {"YOUPIN_COOKIE": "test", "ENABLE_YOUPIN_SOURCE": "true"},
            clear=False,
        ), patch("src.api.client.YouPinClient") as client_class:
            client_class.return_value.search.return_value = [template]
            web_server._rate_limits.clear()
            body = web_server.app.test_client().get("/api/suggest?keyword=%E7%BA%A2%E7%BA%BF").get_json()
        self.assertTrue(body["success"])
        self.assertEqual(body["data"][0]["name"], "AK-47 | 红线")
        self.assertEqual(body["data"][0]["hash_name"], "AK-47 | Redline (Minimal Wear)")
        self.assertEqual(body["data"][0]["wear_options"][0]["name"], "略有磨损")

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
