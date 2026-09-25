import unittest

from src.steamdt_mcp import build_market_depth


class MarketDepthTests(unittest.TestCase):
    def test_build_market_depth_preserves_snapshot_semantics(self) -> None:
        result = build_market_depth(
            "AK-47 | Redline (Field-Tested)",
            [
                {
                    "platform": "BUFF",
                    "platformItemId": "123",
                    "sellPrice": 100,
                    "sellCount": 25,
                    "biddingPrice": 95,
                    "biddingCount": 8,
                    "updateTime": 1_700_000_000,
                }
            ],
        )

        self.assertEqual(result["dataType"], "order_book_snapshot")
        self.assertIs(result["isTransactionVolume"], False)
        self.assertEqual(
            result["platforms"],
            [
                {
                    "platform": "BUFF",
                    "platformItemId": "123",
                    "sellPrice": 100.0,
                    "sellCount": 25,
                    "biddingPrice": 95.0,
                    "biddingCount": 8,
                    "spread": 5.0,
                    "spreadPctOfAsk": 5.0,
                    "updateTime": 1_700_000_000,
                }
            ],
        )

    def test_build_market_depth_filters_platform_case_insensitively(self) -> None:
        result = build_market_depth(
            "item",
            [
                {"platform": "BUFF", "sellCount": 3},
                {"platform": "YOUPIN", "sellCount": 4},
            ],
            "youpin",
        )

        self.assertEqual([row["platform"] for row in result["platforms"]], ["YOUPIN"])
        self.assertEqual(result["platforms"][0]["sellCount"], 4)


if __name__ == "__main__":
    unittest.main()
