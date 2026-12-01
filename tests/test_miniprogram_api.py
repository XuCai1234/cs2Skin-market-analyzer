"""小程序独立 API 回归测试（不访问外部网络）。"""
from __future__ import annotations

import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from src.api.steamdt import SteamDTAPIError
from src.services.market_service import MarketData


def run_background_now(function, *args, **kwargs) -> bool:
    function(*args, **kwargs)
    return True


class MiniprogramApiTests(unittest.TestCase):
    def setUp(self) -> None:
        import src.web_server as web_server
        import src.miniprogram_api as miniprogram_api

        web_server._rate_limits.clear()
        miniprogram_api._rate_limits.clear()
        self.client = web_server.app.test_client()

    def _market(self) -> MarketData:
        return MarketData(
            item_name="AK-47 | 红线 (久经沙场)",
            market_hash_name="AK-47 | Redline (Field-Tested)",
            current_price=150.0,
            lowest_price=150.0,
            listing_count=20,
            volume_24h=8,
            platform_prices=[
                {
                    "platform": "STEAM",
                    "sell_price": 200.0,
                    "sell_count": 20,
                    "bidding_price": 180.0,
                    "bidding_count": 5,
                }
            ],
            history=[],
            data_sources={"steamdt": "ok", "local_history": "empty"},
        )

    def test_empty_suggestion_and_invalid_parameters(self) -> None:
        self.assertEqual(
            self.client.get("/api/mp/v1/suggest?keyword=").get_json()["data"], []
        )
        self.assertEqual(self.client.get("/api/mp/v1/analyze").status_code, 400)
        self.assertEqual(
            self.client.get("/api/mp/v1/analyze?keyword=AK&template_id=x").status_code,
            400,
        )
        self.assertEqual(
            self.client.get("/api/mp/v1/opportunities?category=invalid").status_code,
            400,
        )
        self.assertEqual(
            self.client.get("/api/mp/v1/opportunities?page_size=51").status_code,
            400,
        )

    def test_suggestion_prefers_local_catalog_before_optional_youpin(self) -> None:
        with patch.dict(
            os.environ,
            {"YOUPIN_COOKIE": "test", "ENABLE_YOUPIN_SOURCE": "true"},
            clear=False,
        ), patch("src.api.client.YouPinClient") as client_class:
            client_class.return_value.search.side_effect = AssertionError(
                "local match must not call YouPin"
            )
            response = self.client.get(
                "/api/mp/v1/suggest", query_string={"keyword": "M4A4 | 皇帝"}
            )

        self.assertEqual(response.status_code, 200)
        client_class.return_value.search.assert_not_called()
        self.assertEqual(response.get_json()["data"][0]["name"], "M4A4 | 皇帝")

    def test_analyze_success_does_not_add_web_session_behavior(self) -> None:
        import src.miniprogram_api as api

        market = self._market()
        with patch.dict(os.environ, {"STEAMDT_API_KEY": "test-key"}, clear=True), \
             patch.object(api, "MarketService") as service_class, \
             patch.object(api, "submit_background_task", side_effect=run_background_now), \
             patch.object(api, "_schedule_history_backfill", return_value={"status": "queued"}), \
             patch.object(api, "OpportunityService") as opportunity_class:
            service_class.return_value.get_market_data.return_value = market
            response = self.client.get(
                "/api/mp/v1/analyze",
                query_string={
                    "keyword": market.item_name,
                    "market_hash_name": market.market_hash_name,
                },
            )
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["market_hash_name"], market.market_hash_name)
        self.assertEqual(body["data"]["discount_rate"], 0.25)
        self.assertEqual(body["data"]["history_sync"]["status"], "queued")
        self.assertNotIn("ai_report", body["data"])
        opportunity_class.return_value.cache_market.assert_called_once()

    def test_sparse_history_queues_once_and_status_is_visible(self) -> None:
        import src.miniprogram_api as api

        market = self._market()
        queued = {
            "status": "queued", "available_days": 2, "expected_points": None,
            "inserted_points": 0, "error_message": None,
        }
        running = {**queued, "status": "running", "started_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")}
        with patch.object(api, "get_price_history_day_count", return_value=2), \
             patch.object(api, "get_listing_history_day_count", return_value=1), \
             patch.object(api, "get_hourly_price_history_count", return_value=0), \
             patch.object(api, "get_history_backfill_job", side_effect=[None, running, running]), \
             patch.object(api, "queue_history_backfill", return_value=queued) as queue, \
             patch.object(api, "claim_history_backfill", return_value=running) as claim, \
             patch.object(api.history_sync, "submit", return_value=True) as submit, \
             patch.object(api.history_sync, "get_latest_synchronized_history_at", return_value=None):
            first = api._schedule_history_backfill(market, "test-key")
            second = api._schedule_history_backfill(market, "test-key")
            response = self.client.get(
                "/api/mp/v1/history-sync", query_string={"market_hash_name": market.market_hash_name}
            )
        self.assertEqual(first["status"], "running")
        self.assertEqual(second["status"], "running")
        self.assertEqual(response.get_json()["data"]["status"], "running")
        queue.assert_called_once()
        claim.assert_called_once()
        submit.assert_called_once()

    def test_backfill_worker_records_completion(self) -> None:
        import src.miniprogram_api as api

        market = self._market()
        with patch.object(api, "claim_history_backfill", return_value={"status": "running"}), \
             patch.object(api, "SteamDTClient"), \
             patch.object(api, "SteamDTWebTrendClient"), \
             patch.object(api, "MarketService") as service_class, \
             patch.object(api, "get_price_history_day_count", return_value=120), \
             patch.object(api, "update_history_backfill_job") as update:
            service_class.return_value.backfill_year_history.return_value = 120
            api._backfill_miniprogram_history(
                market.item_name, market.market_hash_name, "test-key", "STEAM"
            )
        self.assertEqual(update.call_args.kwargs["status"], "completed")
        self.assertEqual(update.call_args.kwargs["inserted_points"], 120)

    def test_failed_backfill_observes_retry_cooldown(self) -> None:
        import src.miniprogram_api as api

        failed = {
            "status": "failed", "available_days": 2, "expected_points": None,
            "inserted_points": 0, "error_message": "历史数据源暂不可用",
            "finished_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        }
        with patch.object(api, "get_price_history_day_count", return_value=2), \
             patch.object(api, "get_listing_history_day_count", return_value=1), \
             patch.object(api, "get_history_backfill_job", return_value=failed), \
             patch.object(api, "queue_history_backfill") as queue:
            status = api._schedule_history_backfill(self._market(), "test-key")
        self.assertEqual(status["status"], "failed")
        queue.assert_not_called()

    def test_analyze_upstream_error_is_isolated(self) -> None:
        import src.miniprogram_api as api

        with patch.dict(os.environ, {"STEAMDT_API_KEY": "test-key"}, clear=True), \
             patch.object(api, "MarketService") as service_class, \
             patch.object(api, "get_price_history", return_value=[]):
            service_class.return_value.get_market_data.side_effect = SteamDTAPIError("down")
            response = self.client.get("/api/mp/v1/analyze?keyword=AK")
        self.assertEqual(response.status_code, 502)
        self.assertFalse(response.get_json()["success"])

    def test_analyze_uses_labeled_local_history_when_upstream_fails(self) -> None:
        import src.miniprogram_api as api

        history = [{
            "item_name": "AK-47 | 红线",
            "market_hash_name": "AK-47 | Redline (Field-Tested)",
            "price": 150.0,
            "lowest_price": 148.0,
            "listing_count": 20,
            "volume": 8,
            "source": "steamdt:test",
            "created_at": "2026-10-04 05:00:00",
        }]
        with patch.dict(os.environ, {"STEAMDT_API_KEY": "test-key"}, clear=True), \
             patch.object(api, "MarketService") as service_class, \
             patch.object(api, "get_price_history", return_value=history):
            service_class.return_value.get_market_data.side_effect = SteamDTAPIError("down")
            response = self.client.get(
                "/api/mp/v1/analyze",
                query_string={"keyword": "AK-47 | 红线", "market_hash_name": history[0]["market_hash_name"]},
            )
        body = response.get_json()["data"]
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["data_status"], "cached")
        self.assertEqual(body["as_of"], history[0]["created_at"])
        self.assertEqual(body["current_price"], 150.0)
        self.assertEqual(body["trend_data"][0]["listing_count"], 20)
        self.assertEqual(body["platform_prices"], [])
        self.assertEqual(body["suggestion"], "等待实时行情")

    def test_opportunity_query_and_empty_result(self) -> None:
        import src.miniprogram_api as api

        empty = {
            "as_of": None,
            "candidate_count": 0,
            "valid_count": 0,
            "total": 0,
            "page": 1,
            "page_size": 12,
            "freshness": "empty",
            "items": [],
        }
        with patch.object(api, "OpportunityService") as service_class:
            service_class.CATEGORIES = {"overall", "undervalued", "supply", "stable"}
            service_class.SORTS = {"score", "confidence", "price_asc", "price_desc", "updated"}
            service_class.return_value.list.return_value = empty
            response = self.client.get("/api/mp/v1/opportunities?page_size=12")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["data"], empty)

    def test_miniprogram_rate_limit(self) -> None:
        import src.miniprogram_api as api

        with patch.object(api, "_RATE_LIMIT", 1):
            self.assertEqual(self.client.get("/api/mp/v1/suggest?keyword=").status_code, 200)
            response = self.client.get("/api/mp/v1/suggest?keyword=")
        self.assertEqual(response.status_code, 429)
        self.assertFalse(response.get_json()["success"])

    def test_existing_web_routes_remain_registered(self) -> None:
        rules = {rule.rule for rule in self.client.application.url_map.iter_rules()}
        self.assertIn("/api/analyze", rules)
        self.assertIn("/api/suggest", rules)
        self.assertIn("/api/opportunities", rules)
        self.assertIn("/api/mp/v1/analyze", rules)


if __name__ == "__main__":
    unittest.main()
