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
from src.db import add_price_history, get_price_history, get_tracked_item, mark_tracked_item_updated, track_item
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
        prices = [listing["sell_price"] for listing in listings]
        counts = [listing["sell_count"] for listing in listings]
        current_price = min(prices) if prices else None
        canonical_price = canonical_listing["sell_price"] if canonical_listing else None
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
                "youpin": "not_used",
            },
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
    ) -> int:
        """导入一年同步在售价/在售数量，失败时回退到官方价格 K 线。

        网站趋势在同一个日点提供在售价与在售数量。若本机浏览器不可用，
        仍优先使用当前最低有效报价所在平台的官方价格 K 线。
        """
        if self._web_trend is not None:
            try:
                synchronized = [
                    point for point in (
                        self._parse_web_trend_point(raw)
                        for raw in self._web_trend.get_year_trend(market_hash_name)
                    )
                    if point is not None
                ]
                if synchronized:
                    if progress:
                        progress(len(synchronized), 0)
                    inserted = 0
                    for created_at, sell_price, sell_count in synchronized:
                        if add_price_history(
                            item_name,
                            market_hash_name,
                            sell_price,
                            listing_count=sell_count,
                            source="steamdt_web_trend:all",
                            created_at=created_at,
                        ):
                            inserted += 1
                        if progress:
                            progress(len(synchronized), inserted)
                    return inserted
            except SteamDTWebTrendError:
                logger.warning(
                    "SteamDT synchronized trend unavailable for market_hash_name=%s; falling back to price K-line",
                    market_hash_name,
                    exc_info=True,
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
        if not platform_prices:
            return None
        return str(min(platform_prices, key=lambda row: row["sell_price"])["platform"]) or None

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
    def _parse_web_trend_point(point: Any) -> tuple[str, float, int] | None:
        """网站趋势格式：[Unix 秒, 在售价, 在售数量, ...]。"""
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
        return created_at, sell_price, sell_count

    @staticmethod
    def _normalize_listings(raw_prices: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """只保留 V5 当前需要的可信 SteamDT 在售价字段。"""
        listings: list[dict[str, Any]] = []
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
            listings.append({
                "platform": str(entry.get("platform", "")),
                "sell_price": price,
                "sell_count": max(count, 0),
                "bidding_price": max(bidding_price, 0),
                "bidding_count": max(bidding_count, 0),
            })
        return listings
