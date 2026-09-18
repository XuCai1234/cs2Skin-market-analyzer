"""微信小程序专用的版本化只读 API。

该 Blueprint 不依赖 Flask Session，不复用或改变 Web 端路由的请求/响应语义。
"""
from __future__ import annotations

import math
import os
import time
from typing import Any

from flask import Blueprint, jsonify, request

from src.analyzer.market_metrics import calculate_market_metrics
from src.api.steamdt import SteamDTAPIError, SteamDTClient
from src.services.item_resolver import (
    SteamMarketNameResolver,
    localize_market_hash_name,
    resolve_common_chinese_name,
    resolve_item_image,
    suggest_common_chinese_items,
)
from src.services.market_service import MarketData, MarketService
from src.services.opportunity_service import OpportunityService


mp_bp = Blueprint("miniprogram", __name__, url_prefix="/api/mp/v1")

_rate_limits: dict[str, tuple[float, int]] = {}
_RATE_LIMIT = 30
_RATE_WINDOW_SECONDS = 60


@mp_bp.before_request
def _rate_limit():
    """小程序 API 独立限流，避免与 Web 端的全局计数器耦合。"""
    now = time.time()
    key = request.remote_addr or "unknown"
    start, count = _rate_limits.get(key, (now, 0))
    if now - start >= _RATE_WINDOW_SECONDS:
        start, count = now, 0
    if count >= _RATE_LIMIT:
        return _error("请求过于频繁，请稍后再试", 429)
    _rate_limits[key] = (start, count + 1)
    return None


@mp_bp.get("/suggest")
def suggest():
    keyword = request.args.get("keyword", "").strip()
    if not keyword:
        return _success([])
    if len(keyword) > 200:
        return _error("饰品名称过长", 400)

    try:
        items: list[dict[str, Any]] = []
        if _contains_chinese(keyword) and _youpin_source_enabled():
            from src.api.client import YouPinClient

            templates = YouPinClient().search(keyword)
            items = [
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
            ]
        if not items:
            local_item = resolve_common_chinese_name(keyword)
            resolved = [local_item] if local_item else suggest_common_chinese_items(keyword, limit=30)
            if not resolved:
                resolved = SteamMarketNameResolver().search(keyword)
            items = [
                {
                    "id": 0,
                    "name": item.name,
                    "price": 0,
                    "steam_price": 0,
                    "hash_name": item.market_hash_name,
                    "image_url": resolve_item_image(item.market_hash_name, item.name),
                    "on_sale_count": None,
                    "on_lease_count": None,
                }
                for item in resolved
            ]
        return _success(_group_suggestions(items))
    except Exception:
        # 搜索建议是辅助能力，上游不可用时返回空列表。
        return _success([])


@mp_bp.get("/analyze")
def analyze():
    keyword = request.args.get("keyword", "").strip()
    if not keyword:
        return _error("请输入饰品名称", 400)
    if len(keyword) > 200:
        return _error("饰品名称过长", 400)

    market_hash_name = request.args.get("market_hash_name", "").strip()
    if len(market_hash_name) > 200:
        return _error("商品标识过长", 400)
    try:
        template_id = _optional_positive_int("template_id")
    except ValueError as exc:
        return _error(str(exc), 400)

    steamdt_key = os.environ.get("STEAMDT_API_KEY", "")
    if not steamdt_key:
        return _error("行情服务未配置", 503)

    try:
        resolved = None
        if market_hash_name:
            from src.services.item_resolver import ResolvedItem

            resolved = ResolvedItem(keyword, market_hash_name)
        if resolved is None:
            resolved = resolve_common_chinese_name(keyword)
        if resolved is None:
            try:
                resolved = SteamMarketNameResolver().resolve(keyword)
            except Exception:
                resolved = None

        item_name = resolved.name if resolved else localize_market_hash_name(keyword)
        hash_name = resolved.market_hash_name if resolved else keyword
        resolved_template_id = _resolve_template_id(hash_name, template_id)
        market = MarketService(SteamDTClient(steamdt_key)).fetch_and_track(
            item_name, hash_name, history_days=365
        )
        market.template_id = resolved_template_id
        if resolved_template_id > 0:
            market.data_sources["youpin"] = "ok"
        if market.current_price is None:
            return _error(f"未返回有效行情: {keyword}", 404)

        metrics = calculate_market_metrics(market.history, market.current_price)
        try:
            OpportunityService().cache_market(market)
        except Exception:
            pass
        return _success(_serialize_analysis(market, metrics))
    except SteamDTAPIError as exc:
        return _error(f"行情获取失败: {exc}", 502)
    except TemplateMappingError as exc:
        return _error(str(exc), 400)
    except ValueError as exc:
        return _error(str(exc), 404)
    except Exception:
        return _error("分析服务暂不可用，请稍后重试", 500)


@mp_bp.get("/opportunities")
def opportunities():
    category = request.args.get("category", "overall").strip().lower()
    sort = request.args.get("sort", "score").strip().lower()
    if category not in OpportunityService.CATEGORIES:
        return _error("category 参数不正确", 400)
    if sort not in OpportunityService.SORTS:
        return _error("sort 参数不正确", 400)
    try:
        price_min = _optional_float("price_min", minimum=0)
        price_max = _optional_float("price_max", minimum=0)
        if price_min is not None and price_max is not None and price_min > price_max:
            raise ValueError("最低价格不能高于最高价格")
        data = OpportunityService().list(
            category=category,
            price_min=price_min,
            price_max=price_max,
            min_score=_bounded_int("min_score", 0, 0, 100),
            min_confidence=_bounded_int("min_confidence", 0, 0, 100),
            sort=sort,
            page=_bounded_int("page", 1, 1, 10000),
            page_size=_bounded_int("page_size", 20, 1, 50),
        )
        return _success(data)
    except ValueError as exc:
        return _error(str(exc), 400)
    except Exception:
        return _error("市场机会服务暂不可用", 500)


class TemplateMappingError(ValueError):
    pass


def _resolve_template_id(market_hash_name: str, requested_id: int | None) -> int:
    if not _youpin_source_enabled():
        return 0
    from src.api.client import YouPinClient

    try:
        templates = YouPinClient().search(market_hash_name)
    except Exception:
        return 0
    normalized = " ".join(market_hash_name.casefold().split())
    exact = [
        template
        for template in templates
        if " ".join(template.commodityHashName.casefold().split()) == normalized
    ]
    if requested_id is not None:
        if any(template.id == requested_id for template in exact):
            return requested_id
        raise TemplateMappingError("template_id 不存在或与当前磨损商品不匹配")
    return exact[0].id if exact else 0


def _serialize_analysis(market: MarketData, metrics: dict[str, Any]) -> dict[str, Any]:
    steam_price = next(
        (
            float(row["sell_price"])
            for row in market.platform_prices
            if str(row.get("platform", "")).casefold() == "steam"
        ),
        None,
    )
    current_price = float(market.current_price or 0)
    discount_rate = (
        1 - current_price / steam_price
        if steam_price is not None and steam_price > 0
        else None
    )
    volatility_pct = metrics.get("volatility_7d")
    quant_score = metrics.get("quant_score")
    if volatility_pct is not None and volatility_pct >= 15:
        risk_level, suggestion = "高", "不建议买入"
    elif quant_score is not None and quant_score >= 70:
        risk_level, suggestion = "低", "适合入手"
    else:
        risk_level, suggestion = "中", "观望"
    buy_count = sum(int(row.get("bidding_count") or 0) for row in market.platform_prices)
    sell_count = int(market.listing_count or 0)
    return {
        "name": market.item_name,
        "market_hash_name": market.market_hash_name,
        "image_url": resolve_item_image(market.market_hash_name, market.item_name),
        "template_id": market.template_id,
        "current_price": current_price,
        "steam_price": steam_price,
        "lowest_price": market.lowest_price,
        "discount_rate": discount_rate,
        "avg_price_7d": metrics.get("avg_price_7d"),
        "avg_price_30d": metrics.get("avg_price_30d"),
        "change_7d": _ratio(metrics.get("price_change_7d")),
        "change_30d": _ratio(metrics.get("price_change_30d")),
        "volatility": _ratio(volatility_pct),
        "sell_count": sell_count,
        "buy_count": buy_count,
        "supply_demand_ratio": round(sell_count / buy_count, 2) if buy_count else None,
        "risk_level": risk_level,
        "suggestion": suggestion,
        "quant_score": quant_score,
        "volume_24h": market.volume_24h,
        "metrics": metrics,
        "platform_prices": market.platform_prices,
        "trend_data": [
            {
                "localDate": row["created_at"],
                "price": row["price"],
                "volume": row.get("volume"),
                "source": row.get("source", ""),
            }
            for row in market.history
        ],
    }


def _group_suggestions(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for item in items:
        name = str(item.get("name", ""))
        base_name, wear = _split_wear(name)
        group = grouped.setdefault(
            base_name,
            {**item, "name": base_name, "wear_options": []},
        )
        group["wear_options"].append(
            {
                "name": wear or "默认",
                "id": int(item.get("id") or 0),
                "hash_name": str(item.get("hash_name") or ""),
                "image_url": item.get("image_url"),
            }
        )
    return list(grouped.values())


def _split_wear(name: str) -> tuple[str, str]:
    if name.endswith(")") and " (" in name:
        base, wear = name.rsplit(" (", 1)
        return base, wear[:-1]
    return name, ""


def _optional_positive_int(name: str) -> int | None:
    raw = request.args.get(name, "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} 格式不正确") from exc
    if value <= 0:
        raise ValueError(f"{name} 必须为正整数")
    return value


def _optional_float(name: str, *, minimum: float) -> float | None:
    raw = request.args.get(name, "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} 参数不正确") from exc
    if not math.isfinite(value) or value < minimum:
        raise ValueError(f"{name} 参数不正确")
    return value


def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = request.args.get(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError as exc:
        raise ValueError(f"{name} 参数不正确") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} 参数不正确")
    return value


def _ratio(value: float | None) -> float | None:
    return round(value / 100, 6) if value is not None else None


def _contains_chinese(value: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in value)


def _youpin_source_enabled() -> bool:
    return (
        os.environ.get("ENABLE_YOUPIN_SOURCE", "true").lower() == "true"
        and bool(os.environ.get("YOUPIN_COOKIE") or os.environ.get("YOUPIN_TOKEN"))
    )


def _success(data: Any):
    return jsonify({"success": True, "data": data})


def _error(message: str, status: int):
    return jsonify({"success": False, "error": message}), status
