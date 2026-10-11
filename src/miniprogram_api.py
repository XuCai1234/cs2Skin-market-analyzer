"""微信小程序专用的版本化只读 API。

该 Blueprint 不依赖 Flask Session，不复用或改变 Web 端路由的请求/响应语义。
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import logging
import math
import os
from threading import Lock
import time
from typing import Any

from flask import Blueprint, jsonify, request

from src.analyzer.market_metrics import calculate_market_metrics
from src.api.steamdt import SteamDTAPIError, SteamDTClient, create_interactive_client
from src.api.steamdt_web import SteamDTWebTrendClient
from src.db import (
    claim_history_backfill,
    get_history_backfill_job,
    get_latest_synchronized_history_at,
    get_listing_history_day_count,
    get_price_history,
    get_price_history_day_count,
    queue_history_backfill,
    update_history_backfill_job,
)
from src.services.item_resolver import (
    SteamMarketNameResolver,
    display_item_name,
    localize_market_hash_name,
    resolve_common_chinese_name,
    resolve_item_image,
)
from src.services.market_service import MarketData, MarketService
from src.services.background_tasks import submit_background_task, submit_history_backfill_task
from src.services.opportunity_service import OpportunityService
from src.services.suggestion_service import get_suggestions, youpin_source_enabled


mp_bp = Blueprint("miniprogram", __name__, url_prefix="/api/mp/v1")
logger = logging.getLogger(__name__)
_HISTORY_MIN_DAYS = 180
_HISTORY_SYNC_VERSION = 3
_FAILED_RETRY_DELAY = timedelta(hours=1)
# 与 src/web_server.py 的 _SYNCHRONIZED_TAIL_FRESH_AFTER / _DEGRADED_SYNC_RETRY_AFTER
# 保持一致：同步口径按小时出点，落盘尾部落后说明退化成单平台价格 K 线。
_SYNCHRONIZED_TAIL_FRESH_AFTER = timedelta(hours=3)
_DEGRADED_SYNC_RETRY_AFTER = timedelta(hours=1)


def _synchronized_tail_is_fresh(
    synchronized_latest_at: str | None, *, now: datetime | None = None
) -> bool | None:
    """落盘的同步历史是否覆盖到最新；没有数据或时间损坏时返回 None。"""
    if not synchronized_latest_at:
        return None
    try:
        latest = datetime.strptime(
            str(synchronized_latest_at), "%Y-%m-%d %H:%M:%S",
        ).replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return (now or datetime.now(timezone.utc)) - latest <= _SYNCHRONIZED_TAIL_FRESH_AFTER


def _degraded_sync_should_retry(job: dict[str, Any] | None, *, now: datetime | None = None) -> bool:
    """任务「完成」但同步线没覆盖尾部，且已过重试冷却。"""
    if not job or job.get("status") != "completed":
        return False
    finished_at = job.get("finished_at")
    if not finished_at:
        return False
    try:
        finished = datetime.fromisoformat(str(finished_at)).replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return (now or datetime.now(timezone.utc)) - finished >= _DEGRADED_SYNC_RETRY_AFTER

_rate_limits: dict[str, tuple[float, int]] = {}
_rate_limits_lock = Lock()
_RATE_LIMIT = 30
_RATE_WINDOW_SECONDS = 60


@mp_bp.before_request
def _rate_limit():
    """小程序 API 独立限流，避免与 Web 端的全局计数器耦合。"""
    now = time.time()
    key = request.remote_addr or "unknown"
    with _rate_limits_lock:
        start, count = _rate_limits.get(key, (now, 0))
        if now - start >= _RATE_WINDOW_SECONDS:
            start, count = now, 0
        if count >= _RATE_LIMIT:
            return _error("请求过于频繁，请稍后再试", 429)
        _rate_limits[key] = (start, count + 1)
    return None


def _persist_miniprogram_market(market: MarketData) -> None:
    MarketService.persist_market_data(market, template_id=market.template_id)
    try:
        OpportunityService().cache_market(market)
    except Exception:
        pass


def _history_sync_payload(job: dict[str, Any] | None) -> dict[str, Any]:
    if not job:
        return {"status": "not_requested", "available_days": 0, "expected_points": None, "inserted_points": 0, "error": None}
    return {
        "status": job["status"],
        "available_days": min(int(job.get("available_days") or 0), 365),
        "expected_points": job.get("expected_points"),
        "inserted_points": int(job.get("inserted_points") or 0),
        "error": job.get("error_message"),
    }


def _backfill_miniprogram_history(
    item_name: str, market_hash_name: str, steamdt_key: str, preferred_platform: str | None,
) -> None:
    try:
        def progress(expected_points: int, inserted_points: int) -> None:
            update_history_backfill_job(
                market_hash_name,
                available_days=get_price_history_day_count(market_hash_name),
                expected_points=expected_points,
                inserted_points=inserted_points,
            )

        inserted = MarketService(
            SteamDTClient(steamdt_key),
            web_trend_client=SteamDTWebTrendClient(),
        ).backfill_year_history(
            item_name, market_hash_name, progress=progress, preferred_platform=preferred_platform,
        )
        update_history_backfill_job(
            market_hash_name,
            status="completed",
            available_days=get_price_history_day_count(market_hash_name),
            inserted_points=int(inserted or 0),
            sync_version=_HISTORY_SYNC_VERSION,
            finished=True,
        )
    except Exception:
        logger.exception("Mini program history backfill failed for market_hash_name=%s", market_hash_name)
        update_history_backfill_job(
            market_hash_name, status="failed", error_message="历史数据源暂不可用，请稍后重试", finished=True,
        )


def _schedule_history_backfill(market: MarketData, steamdt_key: str) -> dict[str, Any]:
    hash_name = market.market_hash_name
    price_days = get_price_history_day_count(hash_name)
    listing_days = get_listing_history_day_count(hash_name)
    job = get_history_backfill_job(hash_name)
    synchronized_latest_at = get_latest_synchronized_history_at(hash_name)
    # 本地历史够长也要看落盘的同步线是否覆盖尾部：否则退化成单平台价格 K 线的
    # 任务会被当成健康任务，永远不自动修复。
    if price_days >= _HISTORY_MIN_DAYS and listing_days >= _HISTORY_MIN_DAYS and \
            _synchronized_tail_is_fresh(synchronized_latest_at) is True:
        return _history_sync_payload(job)

    retry = bool(
        job and job["status"] == "completed"
        and (
            int(job.get("sync_version") or 0) < _HISTORY_SYNC_VERSION
            or (
                _synchronized_tail_is_fresh(synchronized_latest_at) is not True
                and _degraded_sync_should_retry(job)
            )
        )
    )
    if job and job["status"] == "running":
        try:
            started = datetime.fromisoformat(str(job.get("started_at"))).replace(tzinfo=timezone.utc)
            retry = datetime.now(timezone.utc) - started >= timedelta(hours=1)
        except ValueError:
            retry = True
        if not retry:
            return _history_sync_payload(job)
    if job and job["status"] == "failed":
        finished_at = job.get("finished_at")
        try:
            finished = datetime.fromisoformat(str(finished_at)).replace(tzinfo=timezone.utc)
        except ValueError:
            finished = datetime.min.replace(tzinfo=timezone.utc)
        retry = datetime.now(timezone.utc) - finished >= _FAILED_RETRY_DELAY
    if job and job["status"] in ("completed", "failed") and not retry:
        return _history_sync_payload(job)

    if job is None or retry:
        job = queue_history_backfill(market.item_name, hash_name, price_days, retry=retry)
    if job["status"] != "queued":
        return _history_sync_payload(job)
    claimed = claim_history_backfill(hash_name)
    if claimed is None:
        return _history_sync_payload(get_history_backfill_job(hash_name))
    submitted = submit_history_backfill_task(
        _backfill_miniprogram_history,
        market.item_name,
        hash_name,
        steamdt_key,
        MarketService.primary_platform(market.platform_prices),
    )
    if not submitted:
        update_history_backfill_job(
            hash_name, status="failed", error_message="历史回填繁忙，请稍后重试", finished=True,
        )
        return _history_sync_payload(get_history_backfill_job(hash_name))
    return _history_sync_payload(claimed)


@mp_bp.get("/suggest")
def suggest():
    keyword = request.args.get("keyword", "").strip()
    if not keyword:
        return _success([])
    if len(keyword) > 200:
        return _error("饰品名称过长", 400)

    try:
        return _success(get_suggestions(keyword))
    except Exception:
        # 搜索建议是辅助能力，上游不可用时返回空列表。
        return _success([])


@mp_bp.get("/history-sync")
def history_sync():
    market_hash_name = request.args.get("market_hash_name", "").strip()
    if not market_hash_name or len(market_hash_name) > 200:
        return _error("商品标识不正确", 400)
    return _success(_history_sync_payload(get_history_backfill_job(market_hash_name)))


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
                resolved = SteamMarketNameResolver(timeout=(0.5, 1.0)).resolve(keyword)
            except Exception:
                resolved = None

        item_name = resolved.name if resolved else localize_market_hash_name(keyword)
        hash_name = resolved.market_hash_name if resolved else keyword
        resolved_template_id = _resolve_template_id(hash_name, template_id)
        market = MarketService(create_interactive_client(steamdt_key)).get_market_data(
            item_name, hash_name, history_days=365
        )
        market.template_id = resolved_template_id
        if resolved_template_id > 0:
            market.data_sources["youpin"] = "ok"
        if market.current_price is None:
            return _error(f"未返回有效行情: {keyword}", 404)

        MarketService.include_current_snapshot(market)
        metrics = calculate_market_metrics(market.history, market.current_price)
        submit_background_task(_persist_miniprogram_market, deepcopy(market))
        data = _serialize_analysis(market, metrics)
        try:
            data["history_sync"] = _schedule_history_backfill(market, steamdt_key)
        except Exception:
            logger.exception("Failed to schedule mini program history backfill for market_hash_name=%s", hash_name)
            data["history_sync"] = _history_sync_payload(None)
        return _success(data)
    except SteamDTAPIError as exc:
        cached = _cached_analysis(keyword, market_hash_name or keyword, template_id or 0)
        if cached is not None:
            return _success(cached)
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


def _cached_analysis(name: str, market_hash_name: str, template_id: int) -> dict[str, Any] | None:
    """Use labeled local history when the live quote service times out."""
    history = get_price_history(market_hash_name, days=366)
    if not history:
        return None
    latest = history[-1]
    try:
        price = float(latest["price"])
    except (KeyError, TypeError, ValueError):
        return None
    if not math.isfinite(price) or price <= 0:
        return None
    market = MarketData(
        item_name=latest.get("item_name") or name,
        market_hash_name=market_hash_name,
        current_price=price,
        lowest_price=latest.get("lowest_price"),
        listing_count=latest.get("listing_count"),
        volume_24h=latest.get("volume"),
        platform_prices=[],
        history=history,
        data_sources={"steamdt": "unavailable", "local_history": "cached"},
        template_id=template_id,
    )
    result = _serialize_analysis(market, calculate_market_metrics(history, price))
    result.update({
        "data_status": "cached",
        "as_of": latest["created_at"],
        "risk_level": "未知",
        "suggestion": "等待实时行情",
        "quant_score": None,
        "history_sync": _history_sync_payload(get_history_backfill_job(market_hash_name)),
    })
    return result


def _resolve_template_id(market_hash_name: str, requested_id: int | None) -> int:
    if not youpin_source_enabled():
        return 0
    from src.api.client import YouPinClient

    try:
        templates = YouPinClient(timeout=(0.5, 1.0), max_retries=0).search(market_hash_name)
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
        "data_status": "live",
        "as_of": None,
        "name": display_item_name(market.market_hash_name, market.item_name),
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
                "listing_count": row.get("listing_count"),
                "volume": row.get("volume"),
                "source": row.get("source", ""),
            }
            for row in market.history
        ],
    }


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


def _success(data: Any):
    return jsonify({"success": True, "data": data})


def _error(message: str, status: int):
    return jsonify({"success": False, "error": message}), status
