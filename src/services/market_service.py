"""统一 SteamDT 当前行情与本地历史行情。"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import logging
import os
import threading
import time
from typing import Any, Callable

from src.api.steamdt import SteamDTAPIError, SteamDTClient
from src.api.steamdt_web import SteamDTWebTrendClient, SteamDTWebTrendError
from src.db import (
    add_hourly_price_history_batch,
    add_price_history,
    get_hourly_transaction_summary,
    get_price_history,
    get_tracked_item,
    mark_tracked_item_updated,
    track_item,
    upsert_synchronized_price_history_batch,
)
from src.services.history_service import HistoryService


logger = logging.getLogger(__name__)


@dataclass
class MarketData:
    """供后续指标与 AI 层使用的统一市场数据，不暴露 SteamDT 原始响应。"""

    item_name: str
    market_hash_name: str
    current_price: float | None
    lowest_price: float | None
    listing_count: int | None
    volume_24h: float | None
    platform_prices: list[dict[str, Any]]
    history: list[dict]
    data_sources: dict[str, str]
    transaction_count_24h: int | None = None
    transaction_amount_24h: float | None = None
    transaction_observed_hours: int = 0
    transaction_as_of: str | None = None
    liquidity: dict[str, Any] | None = None
    template_id: int = 0
    canonical_platform: str | None = None
    canonical_price: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class MarketService:
    """V5 市场数据入口：SteamDT 实时数据 + SQLite 本地历史。"""

    _PRICE_CACHE_MAX_ENTRIES = 256
    _price_cache: OrderedDict[tuple[str, str], tuple[float, list[dict[str, Any]]]] = OrderedDict()
    _price_cache_lock = threading.Lock()
    _price_inflight: dict[tuple[str, str], threading.Event] = {}

    def __init__(
        self,
        steamdt_client: SteamDTClient,
        history_service: HistoryService | None = None,
        web_trend_client: SteamDTWebTrendClient | None = None,
    ) -> None:
        self._steamdt = steamdt_client
        self._history = history_service or HistoryService()
        self._web_trend = web_trend_client

    def get_market_data(
        self,
        item_name: str,
        market_hash_name: str | None = None,
        *,
        history_days: int = 30,
    ) -> MarketData:
        """查询并合并实时行情和本地历史。

        SteamDT 失败会向调用者抛出其明确错误；本地历史为空是合法状态。
        """
        hash_name = (market_hash_name or item_name).strip()
        if not hash_name:
            raise ValueError("market_hash_name 不能为空")

        listings = self._get_listings(hash_name)
        history = self._history.get_history(hash_name, days=history_days)

        tracked = get_tracked_item(hash_name)
        primary_platform = (tracked or {}).get("canonical_platform") or self.primary_platform(listings)
        canonical_listing = next(
            (row for row in listings if str(row.get("platform") or "").casefold() == str(primary_platform or "").casefold()),
            None,
        )
        valid_asks = [listing for listing in listings if listing.get("ask_valid", True)]
        prices = [listing["sell_price"] for listing in valid_asks]
        # 在售总量按全部平台统计：过期只影响报价有效性，不应让挂单量凭空变少
        counts = [listing["sell_count"] for listing in listings]
        current_price = min(prices) if prices else None
        canonical_price = (
            canonical_listing["sell_price"]
            if canonical_listing and canonical_listing.get("ask_valid", True)
            else None
        )
        transactions = get_hourly_transaction_summary(hash_name) or {}
        return MarketData(
            item_name=item_name,
            market_hash_name=hash_name,
            current_price=current_price,
            lowest_price=min(prices) if prices else None,
            listing_count=sum(counts) if counts else None,
            volume_24h=None,
            platform_prices=listings,
            history=history,
            data_sources={
                "steamdt": "ok",
                "local_history": "ok" if history else "empty",
                "transactions": "steamdt_estimated" if transactions else "unavailable",
                "youpin": "not_used",
            },
            transaction_count_24h=(
                int(transactions["transaction_count"])
                if transactions.get("transaction_count") is not None else None
            ),
            transaction_amount_24h=(
                round(float(transactions["transaction_amount"]), 2)
                if transactions.get("transaction_amount") is not None else None
            ),
            transaction_observed_hours=int(transactions.get("observed_hours") or 0),
            transaction_as_of=transactions.get("as_of"),
            liquidity=self._build_liquidity_snapshot(listings),
            canonical_platform=primary_platform,
            canonical_price=canonical_price,
        )

    def _get_listings(self, market_hash_name: str) -> list[dict[str, Any]]:
        namespace = getattr(self._steamdt, "cache_namespace", None)
        ttl = self._price_cache_ttl_seconds()
        if not namespace or ttl <= 0:
            return self._normalize_listings(self._steamdt.get_price_single(market_hash_name))

        key = (str(namespace), market_hash_name)
        while True:
            now = time.monotonic()
            with self._price_cache_lock:
                cached = self._price_cache.get(key)
                if cached and now - cached[0] < ttl:
                    self._price_cache.move_to_end(key)
                    return [dict(row) for row in cached[1]]
                self._price_cache.pop(key, None)
                inflight = self._price_inflight.get(key)
                if inflight is None:
                    inflight = threading.Event()
                    self._price_inflight[key] = inflight
                    owns_request = True
                else:
                    owns_request = False

            if owns_request:
                break
            wait_seconds = float(
                getattr(self._steamdt, "request_deadline_seconds", 30.0)
            ) + 1.0
            if not inflight.wait(timeout=wait_seconds):
                raise SteamDTAPIError("等待并发行情请求超时")

        try:
            listings = self._normalize_listings(
                self._steamdt.get_price_single(market_hash_name)
            )
            fetched_at = time.monotonic()
            with self._price_cache_lock:
                self._price_cache[key] = (fetched_at, [dict(row) for row in listings])
                self._price_cache.move_to_end(key)
                while len(self._price_cache) > self._PRICE_CACHE_MAX_ENTRIES:
                    self._price_cache.popitem(last=False)
            return listings
        finally:
            with self._price_cache_lock:
                completed = self._price_inflight.pop(key, None)
                if completed is not None:
                    completed.set()

    @staticmethod
    def _price_cache_ttl_seconds() -> float:
        try:
            return max(float(os.environ.get("STEAMDT_PRICE_CACHE_TTL_SECONDS", "30")), 0.0)
        except ValueError:
            return 30.0

    @classmethod
    def clear_price_cache(cls) -> None:
        """清空进程内价格缓存，供测试和显式失效使用。"""
        with cls._price_cache_lock:
            cls._price_cache.clear()
            for event in cls._price_inflight.values():
                event.set()
            cls._price_inflight.clear()

    @staticmethod
    def persist_market_data(data: MarketData, *, template_id: int = 0) -> None:
        """持久化监控和当前快照；交互接口可将其放到后台执行。"""
        tracked = track_item(
            data.item_name,
            data.market_hash_name,
            data.canonical_platform,
            template_id,
        )
        data.canonical_platform = tracked.get("canonical_platform") or data.canonical_platform
        history_price = data.canonical_price
        if history_price is None:
            return
        add_price_history(
            data.item_name,
            data.market_hash_name,
            history_price,
            lowest_price=data.lowest_price,
            listing_count=data.listing_count,
            volume=data.volume_24h,
            source=f"steamdt:{str(data.canonical_platform or 'unknown').casefold()}",
        )
        mark_tracked_item_updated(data.market_hash_name)

    @staticmethod
    def include_current_snapshot(data: MarketData) -> None:
        """在不等待 SQLite 写入的情况下保持交互响应中的最新价格点。"""
        if data.canonical_price is None:
            return
        data.history = [
            *data.history,
            {
                "item_name": data.item_name,
                "market_hash_name": data.market_hash_name,
                "price": data.canonical_price,
                "lowest_price": data.lowest_price,
                "listing_count": data.listing_count,
                "volume": data.volume_24h,
                "source": f"steamdt:{str(data.canonical_platform or 'unknown').casefold()}",
                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            },
        ]
        data.data_sources["local_history"] = "ok"

    def fetch_and_track(
        self,
        item_name: str,
        market_hash_name: str | None = None,
        *,
        history_days: int = 30,
    ) -> MarketData:
        """查询行情后自动加入监控，并持久化本次 SteamDT 快照。"""
        data = self.get_market_data(
            item_name,
            market_hash_name,
            history_days=history_days,
        )
        self.persist_market_data(data)
        if data.canonical_price is not None:
            # 首次查询时，本次写入也应立即反映在统一数据中。
            data.history = self._history.get_history(data.market_hash_name, days=history_days)
            data.data_sources["local_history"] = "ok"
        return data

    def backfill_year_history(
        self, item_name: str, market_hash_name: str,
        progress: Callable[[int, int], None] | None = None,
        *,
        preferred_platform: str | None = None,
        outcome: dict[str, str] | None = None,
    ) -> int:
        """导入一年同步在售价/在售数量，失败时回退到官方价格 K 线。

        网站趋势在同一个日点提供在售价与在售数量。若本机浏览器不可用，
        仍优先使用当前最低有效报价所在平台的官方价格 K 线。

        ``outcome`` 把「本次真正落盘的是哪种口径」交回给调用方：``source``
        为 ``sync``（网站同步历史）或 ``kline``（单平台价格 K 线），
        ``reason`` 是退化的简短原因（不含凭据）。调用方据此写任务行，
        避免事后用「数据新不新」猜「这次同步是什么口径」。
        """
        if outcome is not None:
            outcome["source"] = "kline"
            outcome["reason"] = "网站趋势不可用，已退回单平台价格 K 线"
        if self._web_trend is not None:
            try:
                get_trends = getattr(self._web_trend, "get_trends", None)
                raw_trends = get_trends(market_hash_name) if callable(get_trends) else {
                    "hourly": [],
                    "daily": self._web_trend.get_year_trend(market_hash_name),
                }
                hourly = [
                    point for point in (
                        self._parse_web_trend_point(raw)
                        for raw in raw_trends.get("hourly", [])
                    )
                    if point is not None
                ]
                daily_full = [
                    point for point in (
                        self._parse_web_trend_point(raw)
                        for raw in raw_trends.get("daily", [])
                    )
                    if point is not None
                ]
                daily = [point[:3] for point in daily_full]
                if daily:
                    expected = len(hourly) + len(daily)
                    if progress:
                        progress(expected, 0)
                    inserted = upsert_synchronized_price_history_batch(
                        item_name,
                        market_hash_name,
                        daily,
                    )
                    if progress:
                        progress(expected, inserted)
                    inserted += add_hourly_price_history_batch(
                        item_name,
                        market_hash_name,
                        hourly,
                    )
                    if progress:
                        progress(expected, inserted)
                    if outcome is not None:
                        outcome["source"] = "sync"
                        outcome.pop("reason", None)
                    return inserted
                if hourly:
                    # 只有小时线：先把小时点落盘，价格再走 K 线兜底，别把读到的数据丢掉。
                    add_hourly_price_history_batch(item_name, market_hash_name, hourly)
                    if outcome is not None:
                        outcome["reason"] = "网站趋势只返回小时线，价格回退到 K 线"
                # 网站趋势拿到了响应却没有可用日线点：明确记录，避免静默落到
                # 单平台价格 K 线（两条口径不可比，不写日志就无法事后定位）。
                raw_hourly = raw_trends.get("hourly")
                raw_daily = raw_trends.get("daily")
                logger.warning(
                    "SteamDT synchronized trend returned no usable daily points for "
                    "market_hash_name=%s (raw hourly=%s, raw daily=%s, parsed hourly=%d)",
                    market_hash_name,
                    len(raw_hourly) if isinstance(raw_hourly, (list, tuple)) else -1,
                    len(raw_daily) if isinstance(raw_daily, (list, tuple)) else -1,
                    len(hourly),
                )
                if outcome is not None:
                    outcome["reason"] = "网站趋势未返回可用日线，已退回单平台价格 K 线"
            except SteamDTWebTrendError as exc:
                logger.warning(
                    "SteamDT synchronized trend unavailable for market_hash_name=%s; falling back to price K-line",
                    market_hash_name,
                    exc_info=True,
                )
                if outcome is not None:
                    detail = " ".join(str(exc).split())
                    outcome["reason"] = (
                        f"网站趋势不可用：{detail[:120]}" if detail else "网站趋势不可用"
                    )

        candidates = self._platform_list(preferred_platform)
        if not candidates:
            candidates = self._history_platform_candidates(market_hash_name, None)
        valid_points: list[tuple[str, float]] = []
        selected_platform = ""
        attempted: set[str] = set()
        for platform in candidates:
            attempted.add(platform)
            points = [self._parse_kline_point(point) for point in self._steamdt.get_price_kline(
                market_hash_name, kline_type=2, platform=platform
            )]
            valid_points = [point for point in points if point is not None]
            if valid_points:
                selected_platform = platform
                break

        if not valid_points and preferred_platform:
            for platform in self._history_platform_candidates(market_hash_name, preferred_platform):
                if platform in attempted:
                    continue
                points = [self._parse_kline_point(point) for point in self._steamdt.get_price_kline(
                    market_hash_name, kline_type=2, platform=platform
                )]
                valid_points = [point for point in points if point is not None]
                if valid_points:
                    selected_platform = platform
                    break

        if not valid_points and outcome is not None:
            outcome["reason"] = "没有可用的价格 K 线"
        expected_points = len(valid_points)
        if progress:
            progress(expected_points, 0)
        inserted = 0
        for created_at, close_price in valid_points:
            if add_price_history(
                item_name,
                market_hash_name,
                close_price,
                source=f"steamdt_kline:{selected_platform.casefold()}",
                created_at=created_at,
            ):
                inserted += 1
            if progress:
                progress(expected_points, inserted)
        return inserted

    @staticmethod
    def primary_platform(platform_prices: list[dict[str, Any]]) -> str | None:
        """返回当前最低有效在售价所属平台。"""
        valid = [row for row in platform_prices if row.get("ask_valid", True)]
        if not valid:
            return None
        return str(min(valid, key=lambda row: row["sell_price"])["platform"]) or None

    def _history_platform_candidates(
        self, market_hash_name: str, preferred_platform: str | None
    ) -> list[str]:
        candidates = self._platform_list(preferred_platform)
        # 重试任务没有保存起始请求的平台，因此在回填时重新按
        # 有效在售价从低到高排序，也能为首选平台空 K 线提供回退。
        listings = self._normalize_listings(self._steamdt.get_price_single(market_hash_name))
        for listing in sorted(listings, key=lambda row: row["sell_price"]):
            value = str(listing.get("platform") or "").strip().upper()
            if value and value not in candidates:
                candidates.append(value)
        if "STEAM" not in candidates:
            candidates.append("STEAM")
        return candidates

    @staticmethod
    def _platform_list(platform: str | None) -> list[str]:
        value = str(platform or "").strip().upper()
        return [value] if value else []

    @staticmethod
    def _parse_kline_point(point: Any) -> tuple[str, float] | None:
        """SteamDT K 线格式：[Unix 秒, 开盘, 最高, 最低, 收盘]。"""
        if not isinstance(point, (list, tuple)) or len(point) < 5:
            return None
        try:
            timestamp = int(point[0])
            close_price = float(point[4])
        except (TypeError, ValueError):
            return None
        if close_price <= 0:
            return None
        created_at = datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        return created_at, close_price

    @staticmethod
    def _parse_web_trend_point(
        point: Any,
    ) -> tuple[str, float, int, float | None, int | None] | None:
        """网站趋势：[时间, 售价, 在售数, 求购价, 求购数, 推算成交额, 推算成交数, ...]。"""
        if not isinstance(point, (list, tuple)) or len(point) < 3:
            return None
        try:
            timestamp = int(point[0])
            sell_price = float(point[1])
            sell_count = int(point[2])
        except (TypeError, ValueError):
            return None
        if timestamp <= 0 or sell_price <= 0 or sell_count < 0:
            return None
        created_at = datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        transaction_amount = MarketService._optional_nonnegative_float(point[5] if len(point) > 5 else None)
        transaction_count_value = MarketService._optional_nonnegative_float(point[6] if len(point) > 6 else None)
        transaction_count = int(transaction_count_value) if transaction_count_value is not None else None
        return created_at, sell_price, sell_count, transaction_amount, transaction_count

    @staticmethod
    def _normalize_listings(raw_prices: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """规范化报价并标注时间戳、陈旧数据和盘口倒挂。"""
        listings: list[dict[str, Any]] = []
        now = int(time.time())
        for entry in raw_prices:
            if not isinstance(entry, dict):
                continue
            try:
                price = float(entry.get("sellPrice", 0))
                count = int(entry.get("sellCount", 0))
                bidding_price = float(entry.get("biddingPrice", 0))
                bidding_count = int(entry.get("biddingCount", 0))
            except (TypeError, ValueError):
                continue
            if price <= 0:
                continue
            update_time = MarketService._optional_int(entry.get("updateTime"))
            age_seconds = max(now - update_time, 0) if update_time else None
            timestamp_valid = None if update_time is None else update_time <= now + 300
            is_stale = age_seconds is not None and age_seconds > 900
            flags: list[str] = []
            if update_time is None:
                flags.append("missing_timestamp")
            elif update_time > now + 300:
                flags.append("future_timestamp")
            elif is_stale:
                flags.append("stale_quote")
            own_crossed = bidding_price > price
            if own_crossed:
                flags.append("inverted_own_book")
            listings.append({
                "platform": str(entry.get("platform", "")),
                "platform_item_id": str(entry.get("platformItemId") or ""),
                "sell_price": price,
                "sell_count": max(count, 0),
                "bidding_price": max(bidding_price, 0),
                "bidding_count": max(bidding_count, 0),
                "update_time": update_time,
                "data_age_seconds": age_seconds,
                "timestamp_valid": timestamp_valid,
                "is_stale": is_stale,
                "ask_valid": not bool(is_stale) and timestamp_valid is not False,
                "bid_valid": not bool(is_stale) and timestamp_valid is not False and not own_crossed,
                "validation_flags": flags,
            })
        # 跨平台离群过滤：单一平台的极端挂单（如某平台只剩一条 888 的挂单）
        # 不能代表市场价，否则最低价会从 80 多直接跳到 888。
        asks = sorted(row["sell_price"] for row in listings if row["sell_price"] > 0)
        if len(asks) >= 3:
            median_ask = asks[len(asks) // 2]
            if median_ask > 0:
                for row in listings:
                    price = row["sell_price"]
                    if price > median_ask * 4 or price < median_ask / 4:
                        row["ask_valid"] = False
                        if "outlier_price" not in row["validation_flags"]:
                            row["validation_flags"].append("outlier_price")

        valid_asks = [row["sell_price"] for row in listings if row.get("ask_valid")]
        if valid_asks:
            lowest_ask = min(valid_asks)
            for row in listings:
                if row["bidding_price"] > lowest_ask * 1.02:
                    row["bid_valid"] = False
                    if "crossed_market" not in row["validation_flags"]:
                        row["validation_flags"].append("crossed_market")
        return listings

    @staticmethod
    def _optional_nonnegative_float(value: Any) -> float | None:
        try:
            number = float(value)
            return number if number >= 0 else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _optional_int(value: Any) -> int | None:
        try:
            number = int(value)
            return number if number > 0 else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _build_liquidity_snapshot(listings: list[dict[str, Any]]) -> dict[str, Any]:
        """当前 OpenAPI 只有一档报价及总挂单数，不能伪造多档滑点。"""
        return {
            "scope": "top_of_book_snapshot",
            "platforms": [
                {
                    "platform": row["platform"],
                    "best_ask": row["sell_price"] if row.get("ask_valid") else None,
                    "sell_listing_count": row["sell_count"],
                    "best_bid": row["bidding_price"] if row.get("bid_valid") else None,
                    "buy_order_count": row["bidding_count"],
                    "as_of": row.get("update_time"),
                }
                for row in listings
            ],
            "slippage": None,
            "slippage_reason": "SteamDT OpenAPI 未提供多档价位与各档数量，无法可靠计算滑点",
        }
