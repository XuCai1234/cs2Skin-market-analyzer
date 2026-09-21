"""统一 Web 与小程序的搜索建议流程。"""
from __future__ import annotations

import logging
import os
from typing import Any

from src.services.item_resolver import (
    ResolvedItem,
    SteamMarketNameResolver,
    resolve_common_chinese_name,
    resolve_item_image,
    suggest_common_chinese_items,
)


logger = logging.getLogger(__name__)


def get_suggestions(keyword: str, *, limit: int = 30) -> list[dict[str, Any]]:
    """本地目录优先，外部搜索源只作为回退。"""
    local_item = resolve_common_chinese_name(keyword)
    resolved = [local_item] if local_item else suggest_common_chinese_items(keyword, limit=limit)
    if resolved:
        return group_suggestions([_resolved_item_payload(item) for item in resolved])

    if contains_chinese(keyword) and youpin_source_enabled():
        from src.api.client import YouPinClient

        try:
            # 搜索建议不是核心链路，失败时应快速回退到 Steam 公开搜索。
            templates = YouPinClient(timeout=5, max_retries=0).search(keyword)
        except Exception:
            logger.exception("Optional YouPin suggestion source failed")
            templates = []
        if templates:
            return group_suggestions([
                {
                    "id": template.id,
                    "name": template.commodityName,
                    "price": float(template.current_price),
                    "steam_price": float(template.steam_price),
                    "hash_name": template.commodityHashName,
                    "image_url": resolve_item_image(
                        template.commodityHashName, template.commodityName
                    ),
                    "on_sale_count": template.onSaleCount,
                    "on_lease_count": template.onLeaseCount,
                }
                for template in templates
            ])

    resolved = SteamMarketNameResolver().search(keyword, limit=min(limit, 20))
    return group_suggestions([_resolved_item_payload(item) for item in resolved])


def group_suggestions(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """将同一饰品的多个磨损合并为一项。"""
    grouped: dict[str, dict[str, Any]] = {}
    for item in items:
        name = str(item.get("name", ""))
        base_name, wear_name = split_wear_name(name)
        group = grouped.setdefault(
            base_name,
            {**item, "name": base_name, "wear_options": []},
        )
        group["wear_options"].append({
            "name": wear_name or "默认",
            "id": int(item.get("id") or 0),
            "hash_name": str(item.get("hash_name") or ""),
            "image_url": item.get("image_url") or resolve_item_image(
                item.get("hash_name"), item.get("name")
            ),
        })
    return list(grouped.values())


def split_wear_name(name: str) -> tuple[str, str]:
    if name.endswith(")") and " (" in name:
        base_name, wear = name.rsplit(" (", 1)
        return base_name, wear[:-1]
    return name, ""


def youpin_source_enabled() -> bool:
    return (
        os.environ.get("ENABLE_YOUPIN_SOURCE", "true").lower() == "true"
        and bool(os.environ.get("YOUPIN_COOKIE") or os.environ.get("YOUPIN_TOKEN"))
    )


def contains_chinese(value: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in value)


def _resolved_item_payload(item: ResolvedItem) -> dict[str, Any]:
    return {
        "id": 0,
        "name": item.name,
        "price": 0,
        "steam_price": 0,
        "hash_name": item.market_hash_name,
        "image_url": resolve_item_image(item.market_hash_name, item.name),
        # 本地目录没有实时库存，null 比“0 在售”更准确。
        "on_sale_count": None,
        "on_lease_count": None,
    }
