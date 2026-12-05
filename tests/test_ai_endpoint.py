"""登录 AI 接口、每日额度、缓存和个人 Key 回归测试。"""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from src import db
from src.services.market_service import MarketData


class AIEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._previous_db_path = db._DB_PATH
        db._DB_PATH = os.path.join(self._temp_dir.name, "ai-endpoint.db")
        db.init_db()
        self.user = db.create_user("ai-user", "unused-hash")
        from src import web_server

        web_server.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.web_server = web_server
        self.client = web_server.app.test_client()
        with self.client.session_transaction() as session:
            session["user_id"] = self.user["id"]

    def tearDown(self) -> None:
        db._DB_PATH = self._previous_db_path
        self._temp_dir.cleanup()

    @staticmethod
    def _context(price: float) -> dict:
        market = MarketData(
            item_name="AK-47 | 红线 (久经沙场)",
            market_hash_name="AK-47 | Redline (Field-Tested)",
            current_price=price,
            lowest_price=price,
            listing_count=10,
            volume_24h=None,
            platform_prices=[{
                "platform": "STEAM", "sell_price": price + 20, "sell_count": 4,
                "bidding_price": price, "bidding_count": 2,
            }],
            history=[],
            data_sources={"steamdt": "ok"},
        )
        return {"market_data": market.to_dict(), "metrics": {"quant_score": 60}}

    def test_anonymous_request_uses_ip_quota(self) -> None:
        first_context = self.web_server._ai_access_store.save_context(self._context(100))
        second_context = self.web_server._ai_access_store.save_context(self._context(101))
        report = {"status": "ok", "content": "报告", "provider": "deepseek", "error": None}

        with patch.dict(os.environ, {
            "AI_ANON_DAILY_LIMIT": "1",
            "AI_ANON_RATE_LIMIT_PER_MINUTE": "10",
        }, clear=False), patch.object(self.web_server, "AIAnalyzer") as analyzer_class:
            analyzer_class.return_value.analyze.return_value.to_dict.return_value = report
            anonymous = self.web_server.app.test_client()

            first = anonymous.post("/api/ai-analysis", json={"context_id": first_context})
            self.assertEqual(first.status_code, 200)
            self.assertEqual(first.get_json()["data"]["quota"]["daily_limit"], 1)
            self.assertFalse(first.get_json()["data"]["using_personal_key"])

            exhausted = anonymous.post("/api/ai-analysis", json={"context_id": second_context})
            self.assertEqual(exhausted.status_code, 429)
            self.assertEqual(exhausted.get_json()["error_code"], "ai_quota_exceeded")

    def test_daily_quota_cache_and_personal_key_fallback(self) -> None:
        first_context = self.web_server._ai_access_store.save_context(self._context(100))
        second_context = self.web_server._ai_access_store.save_context(self._context(101))
        report = {"status": "ok", "content": "报告", "provider": "deepseek", "error": None}

        with patch.dict(os.environ, {
            "AI_DAILY_LIMIT": "1",
            "AI_RATE_LIMIT_PER_MINUTE": "10",
            "AI_MAX_CONCURRENCY": "2",
        }, clear=False), patch.object(self.web_server, "AIAnalyzer") as analyzer_class:
            analyzer_class.return_value.analyze.return_value.to_dict.return_value = report

            first = self.client.post("/api/ai-analysis", json={"context_id": first_context})
            self.assertEqual(first.status_code, 200)
            self.assertEqual(first.get_json()["data"]["quota"]["remaining"], 0)
            analyzer_class.assert_called_with(api_key=None)

            cached = self.client.post("/api/ai-analysis", json={"context_id": first_context})
            self.assertEqual(cached.status_code, 200)
            self.assertTrue(cached.get_json()["data"]["cached"])

            exhausted = self.client.post("/api/ai-analysis", json={"context_id": second_context})
            self.assertEqual(exhausted.status_code, 429)
            self.assertEqual(exhausted.get_json()["error_code"], "ai_quota_exceeded")

            personal = self.client.post(
                "/api/ai-analysis",
                json={"context_id": second_context},
                headers={"X-DeepSeek-Api-Key": "sk-personal-test"},
            )
            self.assertEqual(personal.status_code, 200)
            self.assertTrue(personal.get_json()["data"]["using_personal_key"])
            analyzer_class.assert_called_with(api_key="sk-personal-test")

    def test_failed_shared_call_refunds_quota(self) -> None:
        context_id = self.web_server._ai_access_store.save_context(self._context(200))
        failed = {"status": "failed", "content": None, "provider": "deepseek", "error": "失败"}
        with patch.dict(os.environ, {"AI_DAILY_LIMIT": "1", "AI_RATE_LIMIT_PER_MINUTE": "10"}, clear=False), \
             patch.object(self.web_server, "AIAnalyzer") as analyzer_class:
            analyzer_class.return_value.analyze.return_value.to_dict.return_value = failed
            response = self.client.post("/api/ai-analysis", json={"context_id": context_id})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["data"]["quota"]["remaining"], 1)


if __name__ == "__main__":
    unittest.main()
