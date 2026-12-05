"""磨损无报价时的回退候选与接口回退测试。"""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from src import db
from src.services.market_service import MarketData


def _market_data(hash_name: str, wear_name: str, price: float | None) -> MarketData:
    return MarketData(
        item_name=f"M4A4 | 吞天巨蛇 ({wear_name})",
        market_hash_name=hash_name,
        current_price=price,
        lowest_price=price,
        listing_count=10 if price else 0,
        volume_24h=None,
        platform_prices=[{
            "platform": "STEAM",
            "sell_price": (price or 0) + 20,
            "sell_count": 3,
            "bidding_price": price,
            "bidding_count": 2,
        }],
        history=[],
        data_sources={"steamdt": "ok", "local_history": "empty", "youpin": "not_used"},
    )


class WearFallbackTests(unittest.TestCase):
    def test_field_tested_is_preferred_and_requested_wear_excluded(self) -> None:
        from src.web_server import _wear_fallback_candidates

        items = _wear_fallback_candidates(
            "M4A4 | 吞天巨蛇 (战痕累累)",
            "M4A4 | Falak (Battle-Scarred)",
        )
        hashes = [item.market_hash_name for item in items]

        self.assertTrue(hashes)
        self.assertEqual(hashes[0], "M4A4 | Falak (Field-Tested)")
        self.assertNotIn("M4A4 | Falak (Battle-Scarred)", hashes)


class WearFallbackEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._previous_db_path = db._DB_PATH
        db._DB_PATH = os.path.join(self._temp_dir.name, "wear-fallback.db")
        db.init_db()
        import src.web_server as web_server

        self.web_server = web_server
        web_server.app.config.update(TESTING=True)
        web_server._rate_limits.clear()

    def tearDown(self) -> None:
        db._DB_PATH = self._previous_db_path
        self._temp_dir.cleanup()

    def test_no_quote_wear_falls_back_to_field_tested(self) -> None:
        requested = "M4A4 | Falak (Battle-Scarred)"
        fallback = "M4A4 | Falak (Field-Tested)"
        with patch.dict(os.environ, {
            "STEAMDT_API_KEY": "test-key",
            "ENABLE_YOUPIN_SOURCE": "false",
            "YOUPIN_COOKIE": "",
            "YOUPIN_TOKEN": "",
        }, clear=False), patch.object(self.web_server, "MarketService") as service_class, \
             patch.object(self.web_server, "submit_background_task", side_effect=lambda *args, **kwargs: None), \
             patch.object(self.web_server, "_backfill_history_async"):
            service_class.return_value.get_market_data.side_effect = [
                _market_data(requested, "战痕累累", None),
                _market_data(fallback, "久经沙场", 129.99),
            ]
            response = self.web_server.app.test_client().get(
                "/api/analyze",
                query_string={"keyword": "M4A4 | 吞天巨蛇", "market_hash_name": requested},
            )

        self.assertEqual(response.status_code, 200)
        data = response.get_json()["data"]
        self.assertEqual(data["market_hash_name"], fallback)
        self.assertEqual(data["current_price"], 129.99)
        self.assertEqual(data["wear_fallback"], {"from": requested, "to": fallback})


if __name__ == "__main__":
    unittest.main()
