"""统一 Web 与小程序的搜索建议流程。"""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
import logging
import os
import threading
import time
from typing import Any

from src.services.item_resolver import (
    ResolvedItem,
    SteamMarketNameResolver,
    display_item_name,
    resolve_common_chinese_name,
    resolve_item_image,
    suggest_common_chinese_items,
)


logger = logging.getLogger(__name__)
_REMOTE_TIMEOUT = (0.5, 1.0)
_CACHE_MAX_ENTRIES = 256
_POSITIVE_CACHE_TTL_SECONDS = 300.0
_NEGATIVE_CACHE_TTL_SECONDS = 30.0
_suggestion_cache: OrderedDict[
    tuple[str, int, bool], tuple[float, list[dict[str, Any]]]
] = OrderedDict()
_suggestion_cache_lock = threading.Lock()


def get_suggestions(keyword: str, *, limit: int = 30) -> list[dict[str, Any]]:
    """本地目录优先，外部搜索源只作为回退。"""
    started_at = time.monotonic()
    cache_key = (_normalize_keyword(keyword), limit, youpin_source_enabled())
    cached = _get_cached_suggestions(cache_key)
    if cached is not None:
        _log_suggestion_timing(started_at, source="cache", cache_hit=True)
        return cached

    local_item = resolve_common_chinese_name(keyword)
    resolved = [local_item] if local_item else suggest_common_chinese_items(keyword, limit=limit)
    if local_item:
        # 精确命中某个磨损时，把同饰品的其它磨损一并带出来，
        # 否则前端只拿到 1 个磨损选项，页面上的磨损切换条会消失。
        base_name, _wear = split_wear_name(
            display_item_name(local_item.market_hash_name, local_item.name)
        )
        siblings = suggest_common_chinese_items(base_name, limit=limit)
        if len(siblings) > 1:
            if not any(
                item.market_hash_name == local_item.market_hash_name for item in siblings
            ):
                siblings.append(local_item)
            resolved = siblings
    if resolved:
        result = group_suggestions([_resolved_item_payload(item) for item in resolved])
        _cache_suggestions(cache_key, result)
        _log_suggestion_timing(started_at, source="local", cache_hit=False)
        return result

    source = "steam"
    if contains_chinese(keyword) and youpin_source_enabled():
        from src.api.client import YouPinClient

        try:
            # 搜索建议不是核心链路，失败时应快速回退到 Steam 公开搜索。
            templates = YouPinClient(timeout=_REMOTE_TIMEOUT, max_retries=0).search(keyword)
        except Exception:
            logger.warning("Optional YouPin suggestion source failed", exc_info=True)
            templates = []
        if templates:
            result = group_suggestions([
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
            _cache_suggestions(cache_key, result)
            _log_suggestion_timing(started_at, source="youpin", cache_hit=False)
            return result
        source = "youpin+steam"

    try:
        resolved = SteamMarketNameResolver(timeout=_REMOTE_TIMEOUT).search(
            keyword, limit=min(limit, 20)
        )
    except Exception:
        logger.warning("Optional Steam suggestion source failed", exc_info=True)
        resolved = []
    result = group_suggestions([_resolved_item_payload(item) for item in resolved])
    _cache_suggestions(cache_key, result)
    _log_suggestion_timing(started_at, source=source, cache_hit=False)
    return result


def group_suggestions(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """将同一饰品的多个磨损合并为一项。"""
    grouped: dict[str, dict[str, Any]] = {}
    for item in items:
        name = display_item_name(
            str(item.get("hash_name") or item.get("name") or ""),
            str(item.get("name") or ""),
        )
        base_name, wear_name = split_wear_name(name)
        priority = _wear_priority(wear_name)
        group = grouped.get(base_name)
        if group is None:
            group = {**item, "name": base_name, "wear_options": [], "_priority": priority}
            grouped[base_name] = group
        elif priority < int(group["_priority"]):
            wear_options = group["wear_options"]
            group.clear()
            group.update({**item, "name": base_name, "wear_options": wear_options, "_priority": priority})
        group["wear_options"].append({
            "name": wear_name or "默认",
            "id": int(item.get("id") or 0),
            "hash_name": str(item.get("hash_name") or ""),
            "image_url": item.get("image_url") or resolve_item_image(
                item.get("hash_name"), item.get("name")
            ),
        })
    for group in grouped.values():
        group.pop("_priority", None)
    return list(grouped.values())


def split_wear_name(name: str) -> tuple[str, str]:
    if name.endswith(")") and " (" in name:
        base_name, wear = name.rsplit(" (", 1)
        return base_name, wear[:-1]
    return name, ""


def prefer_resolved_item(items: list[ResolvedItem]) -> ResolvedItem | None:
    """为未指定磨损的分析选择确定且通常更有流动性的默认项。"""
    return min(
        items,
        key=lambda item: _wear_priority(split_wear_name(item.name)[1]),
        default=None,
    )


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


def clear_suggestion_cache() -> None:
    with _suggestion_cache_lock:
        _suggestion_cache.clear()


def _get_cached_suggestions(
    key: tuple[str, int, bool],
) -> list[dict[str, Any]] | None:
    now = time.monotonic()
    with _suggestion_cache_lock:
        cached = _suggestion_cache.get(key)
        if cached is None:
            return None
        cached_at, value = cached
        ttl = _POSITIVE_CACHE_TTL_SECONDS if value else _NEGATIVE_CACHE_TTL_SECONDS
        if now - cached_at >= ttl:
            _suggestion_cache.pop(key, None)
            return None
        _suggestion_cache.move_to_end(key)
        return deepcopy(value)


def _cache_suggestions(
    key: tuple[str, int, bool], value: list[dict[str, Any]]
) -> None:
    with _suggestion_cache_lock:
        _suggestion_cache[key] = (time.monotonic(), deepcopy(value))
        _suggestion_cache.move_to_end(key)
        while len(_suggestion_cache) > _CACHE_MAX_ENTRIES:
            _suggestion_cache.popitem(last=False)


def _normalize_keyword(value: str) -> str:
    return " ".join(value.casefold().split())


def _wear_priority(value: str) -> int:
    normalized = value.casefold()
    priorities = (
        (("field-tested", "久经沙场"), 0),
        (("minimal wear", "略有磨损"), 1),
        (("factory new", "崭新出厂"), 2),
        (("well-worn", "破损不堪"), 3),
        (("battle-scarred", "战痕累累"), 4),
    )
    for names, priority in priorities:
        if any(name in normalized for name in names):
            return priority
    return 5


def _log_suggestion_timing(started_at: float, *, source: str, cache_hit: bool) -> None:
    duration_ms = (time.monotonic() - started_at) * 1000
    log = logger.warning if duration_ms >= 500 else logger.debug
    log(
        "Suggestion completed source=%s cache_hit=%s duration_ms=%.1f",
        source,
        cache_hit,
        duration_ms,
    )
