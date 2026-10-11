"""搜索别名与暗金/纪念品变体的回归测试（只读本地目录，不访问外部 API）。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from src.services.item_resolver import (
    localize_market_hash_name,
    resolve_common_chinese_name,
    suggest_common_chinese_items,
)
from src.services.suggestion_service import clear_suggestion_cache, get_suggestions


ROOT = Path(__file__).resolve().parents[1]


class ItemSearchAliasTests(unittest.TestCase):
    """对齐用户截图里那几条查询：中英混写、省略武器词、暗金/纪念品。"""

    def setUp(self) -> None:
        clear_suggestion_cache()

    def _names(self, keyword: str, limit: int = 30) -> list[str]:
        return [item.name for item in suggest_common_chinese_items(keyword, limit=limit)]

    def test_screenshot_queries_return_official_chinese_names(self) -> None:
        cases = {
            "AWP | Containment Breach": "AWP | 冲出重围 (久经沙场)",
            "驾驶员手套 | 帝国格子（久经沙场）Driver Imperial Plaid":
                "驾驶手套（★） | 蓝紫格子 (久经沙场)",
            "裂痕手套 | 翡翠（久经沙场）Broken Fang Jade":
                "狂牙手套（★） | 翡翠 (久经沙场)",
        }
        for keyword, expected in cases.items():
            with self.subTest(keyword=keyword):
                self.assertIn(expected, self._names(keyword))

    def test_omitted_weapon_word_still_matches(self) -> None:
        self.assertEqual(
            self._names("Driver Imperial Plaid")[0],
            "驾驶手套（★） | 蓝紫格子 (崭新出厂)",
        )
        self.assertEqual(
            self._names("Broken Fang Jade")[0],
            "狂牙手套（★） | 翡翠 (崭新出厂)",
        )

    def test_curated_alias_and_traditional_forms(self) -> None:
        expected = "驾驶手套（★） | 蓝紫格子 (崭新出厂)"
        for keyword in ("帝国格子", "帝国格纹", "帝國格紋"):
            with self.subTest(keyword=keyword):
                self.assertEqual(self._names(keyword)[0], expected)

        self.assertEqual(
            self._names("紫翎")[0],
            "驾驶手套（★） | 蓝紫点子 (崭新出厂)",
        )
        # 武器别名（繁中/直译写法）只命中对应武器，不会串到别的饰品。
        self.assertTrue(all("驾驶手套" in name for name in self._names("驾驶员手套")))
        self.assertTrue(all("狂牙手套" in name for name in self._names("裂痕手套")))

    def test_wear_aliases_resolve_single_item(self) -> None:
        resolved = resolve_common_chinese_name("AWP 黑色魅影 略磨")
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.market_hash_name, "AWP | Neo-Noir (Minimal Wear)")

        resolved = resolve_common_chinese_name("AK-47 红线 酒精")
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.market_hash_name, "AK-47 | Redline (Field-Tested)")

    def test_stattrak_modifier_returns_variants_with_official_names(self) -> None:
        items = suggest_common_chinese_items("AWP | 暗金 Neo-Noir", limit=30)
        self.assertEqual(
            {item.market_hash_name for item in items},
            {f"StatTrak™ AWP | Neo-Noir ({wear})" for wear in (
                "Factory New", "Minimal Wear", "Field-Tested", "Well-Worn", "Battle-Scarred"
            )},
        )
        self.assertEqual(
            [item.name for item in items],
            [f"AWP（StatTrak™） | 黑色魅影 ({wear})" for wear in (
                "崭新出厂", "略有磨损", "久经沙场", "破损不堪", "战痕累累"
            )],
        )

        resolved = resolve_common_chinese_name("暗金 AWP | 黑色魅影 久经沙场")
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.market_hash_name, "StatTrak™ AWP | Neo-Noir (Field-Tested)")
        self.assertEqual(resolved.name, "AWP（StatTrak™） | 黑色魅影 (久经沙场)")

    def test_stattrak_is_not_invented_for_unsupported_items(self) -> None:
        # 手套没有暗金版本，只能回退到基础款，不能造出 StatTrak 手套。
        items = suggest_common_chinese_items("暗金 驾驶手套 蓝紫格子", limit=30)
        self.assertTrue(items)
        self.assertTrue(all(item.market_hash_name.startswith("★ Driver Gloves") for item in items))

    def test_souvenir_only_for_real_souvenir_packages(self) -> None:
        items = suggest_common_chinese_items("纪念品 AK-47 | 安全网", limit=30)
        self.assertEqual(
            {item.market_hash_name for item in items},
            {f"Souvenir AK-47 | Safety Net ({wear})" for wear in (
                "Factory New", "Minimal Wear", "Field-Tested", "Well-Worn", "Battle-Scarred"
            )},
        )
        self.assertEqual(
            items[0].name,
            "AK-47（纪念品） | 安全网 (崭新出厂)",
        )

        # AWP | 冲出重围 没有纪念品版本，必须回退到基础款而不是编造。
        fallback = suggest_common_chinese_items("纪念品 AWP | 冲出重围", limit=30)
        self.assertTrue(fallback)
        self.assertTrue(all("纪念品" not in item.name for item in fallback))

    def test_grouped_suggestions_keep_official_name_and_wear(self) -> None:
        with patch.dict(os.environ, {"ENABLE_YOUPIN_SOURCE": "false"}, clear=False):
            suggestions = get_suggestions(
                "驾驶员手套 | 帝国格子（久经沙场）Driver Imperial Plaid"
            )
        self.assertEqual(len(suggestions), 1)
        self.assertEqual(suggestions[0]["name"], "驾驶手套（★） | 蓝紫格子")
        self.assertEqual(
            [wear["hash_name"] for wear in suggestions[0]["wear_options"]],
            ["★ Driver Gloves | Imperial Plaid (Field-Tested)"],
        )

    def test_existing_local_search_behaviour_is_unchanged(self) -> None:
        redline = suggest_common_chinese_items("红线")
        self.assertGreaterEqual(len(redline), 1)
        self.assertTrue(all("红线" in item.name for item in redline))

        with_pipe = suggest_common_chinese_items("M4A4 | 皇帝")
        without_pipe = suggest_common_chinese_items("M4A4皇帝")
        self.assertEqual(with_pipe, without_pipe)
        self.assertEqual(len(with_pipe), 5)
        self.assertEqual(with_pipe[0].market_hash_name, "M4A4 | The Emperor (Factory New)")

        self.assertEqual(
            localize_market_hash_name("StatTrak™ AWP | Capillary (Field-Tested)"),
            "AWP（StatTrak™） | 毛细血管 (久经沙场)",
        )

    def test_alias_and_variant_resources_match_the_catalog(self) -> None:
        catalog = json.loads(
            (ROOT / "resources" / "cs2_item_catalog.json").read_text(encoding="utf-8")
        )
        by_id = {str(item.get("source_id")): item for item in catalog}
        variants = json.loads(
            (ROOT / "resources" / "cs2_item_variants.json").read_text(encoding="utf-8")
        )
        for kind in ("stattrak", "souvenir"):
            for source_id in variants[kind]:
                with self.subTest(kind=kind, source_id=source_id):
                    self.assertIn(source_id, by_id)

        aliases = json.loads(
            (ROOT / "resources" / "cs2_item_aliases.json").read_text(encoding="utf-8")
        )
        weapon_keys = {item["weapon"] for item in by_id.values()}
        for row in aliases["weapons"]:
            self.assertIn(row["weapon"], weapon_keys)
        for row in aliases["skins"]:
            with self.subTest(alias=row["alias"]):
                self.assertTrue(any(
                    item["weapon"] == row["weapon"]
                    and item["market_skin_en"] == row["skin_en"]
                    for item in by_id.values()
                ))


if __name__ == "__main__":
    unittest.main()
