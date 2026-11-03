from __future__ import annotations

import unittest
from dataclasses import replace

from src.ai.analyzer import AIAnalyzer, _clean_report_content
from src.services.market_service import MarketData
from src.services.trade_recommendation import build_trade_recommendation


class _SuccessfulResponse:
    status_code = 200

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"choices": [{"message": {"content": "整体保持观望。\n风险仍需留意。"}}]}


class _SuccessfulSession:
    def __init__(self) -> None:
        self.request_json = None

    def post(self, *args, **kwargs) -> _SuccessfulResponse:
        self.request_json = kwargs["json"]
        return _SuccessfulResponse()


class TradeRecommendationTests(unittest.TestCase):
    @staticmethod
    def _market_data() -> MarketData:
        return MarketData(
            item_name="test",
            market_hash_name="test",
            current_price=100,
            lowest_price=100,
            listing_count=2,
            volume_24h=None,
            platform_prices=[
                {"platform": "YOUPIN", "sell_price": 100, "sell_count": 2,
                 "bidding_price": 95, "bidding_count": 1},
            ],
            history=[],
            data_sources={"steamdt": "ok"},
        )

    def test_buy_uses_lowest_current_listing(self) -> None:
        result = build_trade_recommendation([
            {"platform": "BUFF", "sell_price": 100, "bidding_price": 90, "bidding_count": 2},
            {"platform": "YOUPIN", "sell_price": 98.5, "bidding_price": 92, "bidding_count": 3},
        ])

        self.assertIsNotNone(result.buy)
        self.assertEqual(result.buy.platform, "YOUPIN")
        self.assertEqual(str(result.buy.cost), "98.5")

    def test_sell_compares_cash_after_trade_and_withdrawal_fees(self) -> None:
        result = build_trade_recommendation([
            {"platform": "YOUPIN", "sell_price": 110, "bidding_price": 100, "bidding_count": 2},
            {"platform": "C5GAME", "sell_price": 111, "bidding_price": 101, "bidding_count": 3},
        ])

        self.assertIsNotNone(result.sell)
        self.assertEqual(result.sell.platform, "C5GAME")
        self.assertEqual(str(result.sell.seller_fee), "1.01")
        self.assertEqual(str(result.sell.withdrawal_fee), "1")
        self.assertEqual(str(result.sell.cash_net), "98.99")

    def test_unverified_platform_and_steam_are_not_ranked_for_cash_sale(self) -> None:
        result = build_trade_recommendation([
            {"platform": "BUFF", "sell_price": 100, "bidding_price": 99, "bidding_count": 2},
            {"platform": "STEAM", "sell_price": 130, "bidding_price": 120, "bidding_count": 4},
        ])

        self.assertIsNone(result.sell)
        self.assertEqual(result.unverified_sell_platforms, ["BUFF"])
        self.assertEqual(result.non_withdrawable_sell_platforms, ["STEAM"])
        text = result.to_report_text()
        self.assertIn("官方费率未核实", text)
        self.assertIn("余额不可提现", text)

    def test_bid_without_quantity_is_not_treated_as_immediately_sellable(self) -> None:
        result = build_trade_recommendation([
            {"platform": "YOUPIN", "sell_price": 100, "bidding_price": 95, "bidding_count": 0},
        ])

        self.assertIsNone(result.sell)

    def test_invalid_crossed_bid_is_excluded_and_reported(self) -> None:
        result = build_trade_recommendation([
            {"platform": "YOUPIN", "sell_price": 705, "bidding_price": 695,
             "bidding_count": 2, "bid_valid": True},
            {"platform": "C5", "sell_price": 720, "bidding_price": 790,
             "bidding_count": 3, "bid_valid": False,
             "validation_flags": ["inverted_own_book", "crossed_market"]},
        ])

        self.assertEqual(result.sell.platform, "悠悠有品")
        self.assertIn("C5 求购价高于有效挂售价", result.validation_warnings)
        self.assertIn("数据校验", result.to_report_text())

    def test_ai_report_appends_deterministic_platform_advice(self) -> None:
        session = _SuccessfulSession()
        report = AIAnalyzer(api_key="test", session=session).analyze(self._market_data(), {})

        self.assertEqual(report.status, "ok")
        self.assertIn("买入优先 YOUPIN", report.content)
        self.assertIn("立即卖出并提现优先 悠悠有品", report.content)
        self.assertIn("支付渠道或充值费", report.content)
        self.assertEqual(session.request_json["max_tokens"], 750)
        self.assertIn("300至500字", session.request_json["messages"][0]["content"])
        self.assertIn("幽默", session.request_json["messages"][0]["content"])
        self.assertIn("quant_score", session.request_json["messages"][1]["content"])
        for missing_hint in ("数据口径", "暂无", "缺失", "无法估算", "不可用"):
            self.assertNotIn(missing_hint, report.content)

    def test_data_note_only_describes_existing_values(self) -> None:
        market = replace(
            self._market_data(),
            transaction_count_24h=54,
            transaction_amount_24h=56616.84,
            transaction_observed_hours=23,
            liquidity={"slippage": 0.0123},
            platform_prices=[
                {"platform": "BUFF", "sell_price": 100, "data_age_seconds": 44},
                {"platform": "C5", "sell_price": 110, "data_age_seconds": 4733},
            ],
        )

        note = AIAnalyzer._build_data_note(market)

        self.assertIn("数据口径", note)
        self.assertIn("44 至 4733 秒", note)
        self.assertIn("推算成交 54 笔", note)
        self.assertIn("推算成交额约 ¥56616.84", note)
        self.assertIn("滑点已计算", note)
        self.assertNotIn("暂无", note)
        self.assertNotIn("缺失", note)
        self.assertNotIn("不可用", note)

    def test_data_note_is_empty_when_nothing_is_available(self) -> None:
        self.assertEqual(AIAnalyzer._build_data_note(self._market_data()), "")

    def test_prompt_drops_missing_fields_instead_of_sending_null(self) -> None:
        prompt = AIAnalyzer._build_prompt(
            self._market_data(),
            {"data_insufficient": True, "insufficient_windows": [7], "quant_score": 67},
        )

        self.assertNotIn("null", prompt)
        self.assertNotIn("volume_24h", prompt)
        self.assertNotIn("transaction_observed_hours", prompt)
        self.assertNotIn("transaction_data_note", prompt)
        self.assertNotIn("data_insufficient", prompt)
        self.assertNotIn("insufficient_windows", prompt)
        self.assertIn("quant_score", prompt)

    def test_platform_advice_is_empty_when_no_usable_quote(self) -> None:
        result = build_trade_recommendation([
            {"platform": "YOUPIN", "sell_price": None, "bidding_price": None, "bidding_count": 0},
        ])

        self.assertEqual(result.to_report_text(), "")

    def test_ai_style_prompt_and_platform_advice_variants(self) -> None:
        length_expectations = {
            "concise": (400, "120至200字"),
            "detailed": (750, "300至500字"),
        }
        perspective_expectations = {
            "balanced": "采用综合视角",
            "buyer": "采用买家视角",
            "seller": "采用卖家视角",
        }

        for length, (max_tokens, length_text) in length_expectations.items():
            for perspective, perspective_text in perspective_expectations.items():
                with self.subTest(length=length, perspective=perspective):
                    session = _SuccessfulSession()
                    report = AIAnalyzer(api_key="test", session=session).analyze(
                        self._market_data(), {}, length=length, perspective=perspective
                    )
                    system_prompt = session.request_json["messages"][0]["content"]
                    self.assertEqual(session.request_json["max_tokens"], max_tokens)
                    self.assertIn(length_text, system_prompt)
                    self.assertIn(perspective_text, system_prompt)
                    self.assertEqual("买入优先" in report.content, perspective != "seller")
                    self.assertEqual("立即卖出" in report.content, perspective != "buyer")

    def test_detailed_ai_content_can_exceed_old_short_limit(self) -> None:
        content = "这是一段用于验证详细报告长度的完整说明。" * 12

        cleaned = _clean_report_content(content, max_length=600)

        self.assertGreater(len(cleaned), 160)
        self.assertLessEqual(len(cleaned), 600)


if __name__ == "__main__":
    unittest.main()
