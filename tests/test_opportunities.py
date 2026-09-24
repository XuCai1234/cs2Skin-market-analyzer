"""长期市场机会榜回归测试（不访问外部 API）。"""
from __future__ import annotations

from datetime import datetime, timedelta
import os
import tempfile
import unittest

from src import db
from src.analyzer.opportunity_metrics import calculate_opportunity_metrics
from src.api.steamdt import SteamDTAPIError
from src.scheduler import OpportunityCollector
from src.services.market_service import MarketData
from src.services.opportunity_service import OpportunityService


class OpportunityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_db = db._DB_PATH
        db._DB_PATH = os.path.join(self.temp_dir.name, "opportunities.db")
        db.init_db()

    def tearDown(self) -> None:
        db._DB_PATH = self.previous_db
        self.temp_dir.cleanup()

    def _history(self, now: datetime, *, listing: bool = True) -> list[dict]:
        return [
            {
                "created_at": (now - timedelta(days=365 - day)).isoformat(sep=" "),
                "price": 140 - day * 0.1,
                "listing_count": 500 - day if listing else None,
                "source": "steamdt_kline:buff",
            }
            for day in range(366)
        ]

    def test_long_history_produces_explainable_score(self) -> None:
        now = datetime(2026, 9, 15, 12)
        metrics = calculate_opportunity_metrics(
            self._history(now),
            100,
            [
                {"platform": "BUFF", "sell_price": 100, "sell_count": 120, "bidding_price": 98, "bidding_count": 30},
                {"platform": "YOUPIN", "sell_price": 102, "sell_count": 80, "bidding_price": 97, "bidding_count": 20},
                {"platform": "C5", "sell_price": 103, "sell_count": 60, "bidding_price": 96, "bidding_count": 10},
            ],
            now=now,
        )
        self.assertGreaterEqual(metrics["confidence"], 60)
        self.assertTrue(metrics["eligible"])
        self.assertEqual(sum(metrics["components"].values()), metrics["score"])
        self.assertLessEqual(metrics["score"], 100)
        self.assertTrue(metrics["reasons"])

    def test_short_stale_history_is_not_recommended(self) -> None:
        now = datetime(2026, 9, 15, 12)
        metrics = calculate_opportunity_metrics(
            self._history(now)[-5:-1],
            100,
            [{"platform": "BUFF", "sell_price": 100, "sell_count": 1, "bidding_price": 0, "bidding_count": 0}],
            now=now,
        )
        self.assertFalse(metrics["eligible"])
        self.assertIn("历史不足", metrics["risk_tags"])
        self.assertIn("流动性偏低", metrics["risk_tags"])

    def test_mixed_platform_history_reduces_confidence(self) -> None:
        now = datetime(2026, 9, 15, 12)
        history = self._history(now)
        history[-1]["source"] = "steamdt:youPin"
        metrics = calculate_opportunity_metrics(history, 100, [], now=now)
        self.assertTrue(metrics["source_inconsistent"])
        self.assertFalse(metrics["eligible"])
        self.assertIn("历史来源不一致", metrics["risk_tags"])

    def test_candidate_pool_deduplicates_seed_and_tracked_item(self) -> None:
        db.track_item("Tracked redline", "AK-47 | Redline (Field-Tested)", "BUFF")
        candidates = OpportunityService().candidates()
        hashes = [item["market_hash_name"].casefold() for item in candidates]
        self.assertEqual(hashes.count("ak-47 | redline (field-tested)"), 1)

    def test_filters_and_api_validation(self) -> None:
        service = OpportunityService()
        market = MarketData(
            item_name="Test item",
            market_hash_name="Test | Item (Factory New)",
            current_price=100,
            lowest_price=100,
            listing_count=100,
            volume_24h=None,
            platform_prices=[{"platform": "BUFF", "sell_price": 100, "sell_count": 100, "bidding_price": 95, "bidding_count": 10}],
            history=self._history(datetime.now()),
            data_sources={"steamdt": "ok"},
            canonical_platform="BUFF",
        )
        service.cache_market(market)
        result = service.list(price_min=90, price_max=110, min_score=1)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["market_hash_name"], market.market_hash_name)

        import src.web_server as web_server
        client = web_server.app.test_client()
        self.assertEqual(client.get("/api/opportunities?category=invalid").status_code, 400)
        self.assertEqual(client.get("/api/opportunities?price_min=200&price_max=100").status_code, 400)
        response = client.get("/api/opportunities?page_size=10")
        self.assertEqual(response.status_code, 200)
        self.assertIn("candidate_count", response.get_json()["data"])

    def test_old_snapshot_recovers_chinese_name_and_real_image(self) -> None:
        market_hash_name = "★ Sport Gloves | Amphibious (Minimal Wear)"
        db.upsert_opportunity_snapshot(
            market_hash_name,
            market_hash_name,
            {"schema_version": 2, "score": 51, "confidence": 90,
             "image_url": "/empty-weapon.webp"},
        )

        item = OpportunityService().list()["items"][0]
        self.assertEqual(item["name"], "运动手套（★） | 双栖 (略有磨损)")
        self.assertEqual(item["market_hash_name"], market_hash_name)
        self.assertEqual(item["image_url"], "/skins/sport-gloves/amphibious.webp")

    def test_opportunity_collector_continues_after_failure(self) -> None:
        class SteamDT:
            def get_price_single(self, name):
                if name == "broken":
                    raise SteamDTAPIError("failed")
                return [{"platform": "BUFF", "sellPrice": 100, "sellCount": 100, "biddingPrice": 95, "biddingCount": 10}]

            def get_price_kline(self, name, **kwargs):
                now = int(datetime.now().timestamp())
                return [[now - 365 * 86400, 100, 100, 100, 100], [now, 101, 101, 101, 101]]

        class Cache:
            cached = []

            def candidates(self):
                return [
                    {"name": "broken", "market_hash_name": "broken", "template_id": 0},
                    {"name": "working", "market_hash_name": "working", "template_id": 0},
                ]

            def cache_market(self, market):
                self.cached.append(market.market_hash_name)

        collector = OpportunityCollector(SteamDT())
        collector._opportunities = Cache()
        collector._tick()
        self.assertEqual(collector._opportunities.cached, ["working"])


if __name__ == "__main__":
    unittest.main()
