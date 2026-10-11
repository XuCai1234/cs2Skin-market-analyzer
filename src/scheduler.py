"""
后台定时任务 — 收藏商品价格快照采集
"""
from __future__ import annotations

import logging
import threading
import time
import os

from src.api.steamdt import SteamDTClient
from src.db import (
    get_price_history,
    get_price_history_day_count,
    get_tracked_items,
    update_service_heartbeat,
)
from src.services.opportunity_service import OpportunityService
from src.services.market_service import MarketService

logger = logging.getLogger(__name__)


class SnapshotScheduler:
    def __init__(self, interval_minutes: int = 30):
        self._interval = interval_minutes * 60
        self._running = False
        self._thread = None

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        logger.info("Price snapshot scheduler started (interval=%d min)", self._interval // 60)

    def stop(self) -> None:
        self._running = False

    def _loop(self) -> None:
        while self._running:
            time.sleep(self._interval)
            if not self._running:
                break
            try:
                self._tick()
            except Exception:
                logger.exception("Snapshot tick failed")

    def _tick(self) -> None:
        from src.db import add_snapshot, get_favorites, get_conn
        from src.api.client import YouPinClient

        # 获取所有被收藏过的 template_id（去重）
        conn = get_conn()
        rows = conn.execute("SELECT DISTINCT template_id FROM favorites").fetchall()
        conn.close()
        if not rows:
            return

        tids = [r[0] for r in rows]
        client = YouPinClient()
        for tid in tids:
            try:
                price = client.get_lowest_price(tid)
                if price is not None and float(price) > 0:
                    add_snapshot(tid, float(price))
                    logger.debug("Snapshot tid=%s price=%s", tid, price)
            except Exception:
                logger.debug("Failed to snapshot tid=%s", tid)
            time.sleep(1)  # API 限流间隔

        logger.info("Snapshot tick done: %d templates", len(tids))


_scheduler: SnapshotScheduler | None = None


def start_scheduler(interval_minutes: int = 30) -> SnapshotScheduler:
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    _scheduler = SnapshotScheduler(interval_minutes)
    _scheduler.start()
    return _scheduler


class PriceCollector:
    """定时采集 V5 监控商品的 SteamDT 行情。"""

    def __init__(self, steamdt_client: SteamDTClient, interval_minutes: int | None = None) -> None:
        configured_interval = interval_minutes
        if configured_interval is None:
            try:
                configured_interval = int(os.environ.get("PRICE_COLLECTION_INTERVAL_MINUTES", "60"))
            except ValueError:
                configured_interval = 60
        self._interval = max(configured_interval, 1) * 60
        self._market_service = MarketService(steamdt_client)
        self._running = False
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="price-collector", daemon=True)
        self._thread.start()
        logger.info("[PriceCollector] started (interval=%d min)", self._interval // 60)

    def stop(self) -> None:
        self._running = False
        self._stop_event.set()
        update_service_heartbeat(
            "price_collector", status="stopped",
            metadata={"interval_minutes": self._interval // 60},
        )

    def _loop(self) -> None:
        self._tick()
        while self._running and not self._stop_event.wait(self._interval):
            self._tick()

    def _tick(self) -> None:
        items = get_tracked_items(enabled_only=True)
        update_service_heartbeat(
            "price_collector", status="running",
            metadata={"interval_minutes": self._interval // 60, "item_count": len(items)},
        )
        if not items:
            logger.debug("[PriceCollector] no tracked items")
            update_service_heartbeat(
                "price_collector", status="ok", succeeded=True,
                metadata={"interval_minutes": self._interval // 60, "item_count": 0},
            )
            return

        succeeded = 0
        failed = 0
        for item in items:
            try:
                self._market_service.fetch_and_track(
                    item["item_name"],
                    item["market_hash_name"],
                )
                succeeded += 1
            except Exception:
                failed += 1
                # 单品失败不影响后续商品采集，且不记录任何凭据或 Token。
                logger.exception(
                    "[PriceCollector] failed for market_hash_name=%s",
                    item["market_hash_name"],
                )
            self._stop_event.wait(1)  # SteamDT 60 次/分钟限流
            update_service_heartbeat(
                "price_collector", status="running",
                metadata={
                    "interval_minutes": self._interval // 60,
                    "item_count": len(items), "processed": succeeded + failed,
                },
            )

        logger.info("[PriceCollector] completed: %d/%d items", succeeded, len(items))
        update_service_heartbeat(
            "price_collector", status="ok" if failed == 0 else "degraded",
            succeeded=failed == 0,
            error=None if failed == 0 else f"{failed} 个饰品采集失败",
            metadata={
                "interval_minutes": self._interval // 60,
                "item_count": len(items), "succeeded": succeeded, "failed": failed,
            },
        )


_price_collector: PriceCollector | None = None


def start_price_collector(
    steamdt_client: SteamDTClient | None = None,
    interval_minutes: int | None = None,
) -> PriceCollector | None:
    """按环境变量启动采集器；未启用或缺少 Key 时安全跳过。"""
    global _price_collector
    enabled = os.environ.get("ENABLE_PRICE_COLLECTOR", "false").lower() == "true"
    if not enabled:
        logger.info("[PriceCollector] disabled by ENABLE_PRICE_COLLECTOR")
        return None
    if _price_collector is not None:
        return _price_collector

    client = steamdt_client
    if client is None:
        api_key = os.environ.get("STEAMDT_API_KEY", "")
        if not api_key:
            logger.warning("[PriceCollector] STEAMDT_API_KEY is not configured; collector not started")
            return None
        client = SteamDTClient(api_key)

    _price_collector = PriceCollector(client, interval_minutes=interval_minutes)
    _price_collector.start()
    return _price_collector


class OpportunityCollector:
    """按候选池刷新长期行情、历史与机会快照。"""

    def __init__(self, steamdt_client: SteamDTClient, interval_minutes: int = 60) -> None:
        self._market = MarketService(steamdt_client)
        self._opportunities = OpportunityService()
        self._interval = max(interval_minutes, 1) * 60
        self._running = False
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="opportunity-collector", daemon=True)
        self._thread.start()
        logger.info("[OpportunityCollector] started (interval=%d min)", self._interval // 60)

    def stop(self) -> None:
        self._running = False
        self._stop_event.set()
        update_service_heartbeat(
            "opportunity_collector", status="stopped",
            metadata={"interval_minutes": self._interval // 60},
        )

    def _loop(self) -> None:
        self._tick()
        while self._running and not self._stop_event.wait(self._interval):
            self._tick()

    def _tick(self) -> None:
        candidates = self._opportunities.candidates()
        update_service_heartbeat(
            "opportunity_collector", status="running",
            metadata={"interval_minutes": self._interval // 60, "item_count": len(candidates)},
        )
        succeeded = 0
        failed = 0
        for candidate in candidates:
            try:
                market = self._market.fetch_and_track(
                    candidate["name"], candidate["market_hash_name"], history_days=366,
                )
                market.template_id = candidate.get("template_id", 0)
                if get_price_history_day_count(market.market_hash_name) < 180:
                    self._market.backfill_year_history(
                        market.item_name,
                        market.market_hash_name,
                        preferred_platform=market.canonical_platform,
                    )
                    market.history = get_price_history(market.market_hash_name, days=366)
                self._opportunities.cache_market(market)
                succeeded += 1
            except Exception:
                failed += 1
                logger.exception(
                    "[OpportunityCollector] failed for market_hash_name=%s",
                    candidate["market_hash_name"],
                )
            self._stop_event.wait(1)
            update_service_heartbeat(
                "opportunity_collector", status="running",
                metadata={
                    "interval_minutes": self._interval // 60,
                    "item_count": len(candidates), "processed": succeeded + failed,
                },
            )
        logger.info("[OpportunityCollector] completed: %d/%d", succeeded, len(candidates))
        update_service_heartbeat(
            "opportunity_collector", status="ok" if failed == 0 else "degraded",
            succeeded=failed == 0,
            error=None if failed == 0 else f"{failed} 个候选饰品采集失败",
            metadata={
                "interval_minutes": self._interval // 60,
                "item_count": len(candidates), "succeeded": succeeded, "failed": failed,
            },
        )


_opportunity_collector: OpportunityCollector | None = None


def start_opportunity_collector(
    steamdt_client: SteamDTClient | None = None,
    interval_minutes: int | None = None,
) -> OpportunityCollector | None:
    global _opportunity_collector
    enabled = os.environ.get(
        "ENABLE_OPPORTUNITY_COLLECTOR",
        os.environ.get("ENABLE_PRICE_COLLECTOR", "false"),
    ).lower() == "true"
    if not enabled:
        logger.info("[OpportunityCollector] disabled by ENABLE_OPPORTUNITY_COLLECTOR")
        return None
    if _opportunity_collector is not None:
        return _opportunity_collector
    api_key = os.environ.get("STEAMDT_API_KEY", "")
    client = steamdt_client or (SteamDTClient(api_key) if api_key else None)
    if client is None:
        logger.warning("[OpportunityCollector] STEAMDT_API_KEY is not configured")
        return None
    if interval_minutes is None:
        try:
            interval_minutes = int(os.environ.get("OPPORTUNITY_REFRESH_INTERVAL_MINUTES", "60"))
        except ValueError:
            interval_minutes = 60
    _opportunity_collector = OpportunityCollector(client, interval_minutes)
    _opportunity_collector.start()
    return _opportunity_collector


class ValveMonitorScheduler:
    """定时采集 Valve 官方动向并推送中文市场预警。"""

    def __init__(self, interval_minutes: int = 60) -> None:
        self._interval = max(int(interval_minutes), 1) * 60
        self._running = False
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="valve-monitor", daemon=True)
        self._thread.start()
        logger.info("[ValveMonitor] started (interval=%d min)", self._interval // 60)

    def stop(self) -> None:
        self._running = False
        self._stop_event.set()
        update_service_heartbeat(
            "valve_monitor", status="stopped",
            metadata={"interval_minutes": self._interval // 60},
        )

    def _loop(self) -> None:
        self._tick()
        while self._running and not self._stop_event.wait(self._interval):
            self._tick()

    def _tick(self) -> None:
        # 延迟导入：避免采集/邮件模块缺失时拖垮整个导入链。
        from src.services.valve_monitor_service import check_updates

        update_service_heartbeat(
            "valve_monitor", status="running",
            metadata={"interval_minutes": self._interval // 60},
        )
        try:
            result = check_updates()
        except Exception as exc:
            # 单轮失败不得终止调度线程，下一轮继续尝试。
            logger.exception("[ValveMonitor] tick failed")
            update_service_heartbeat(
                "valve_monitor", status="degraded", succeeded=False,
                error=f"{type(exc).__name__}: {exc}"[:500],
                metadata={"interval_minutes": self._interval // 60},
            )
            return

        errors = [str(item) for item in result.get("errors", [])]
        # AI 降级必须显式上报：否则用户会以为看到的是 AI 研判，实际是关键词规则文本。
        ai_degraded = int(result.get("ai_degraded", 0) or 0)
        if ai_degraded:
            errors.append(f"{ai_degraded} 条未经过 AI 研判（DeepSeek 不可用或 Key 失效）")
        logger.info(
            "[ValveMonitor] tick done: fetched=%s inserted=%s analyzed=%s(ai=%s,degraded=%s) emailed=%s",
            result.get("fetched"), result.get("inserted"), result.get("analyzed"),
            result.get("ai_used"), ai_degraded, result.get("email_sent"),
        )
        update_service_heartbeat(
            "valve_monitor",
            status="degraded" if errors else "ok",
            succeeded=not errors,
            error="; ".join(errors)[:500] or None,
            metadata={
                "interval_minutes": self._interval // 60,
                "fetched": result.get("fetched", 0),
                "inserted": result.get("inserted", 0),
                "analyzed": result.get("analyzed", 0),
                "ai_used": result.get("ai_used", 0),
                "ai_degraded": ai_degraded,
                "pending_notify": result.get("pending_notify", 0),
                "email_sent": bool(result.get("email_sent")),
                "email_configured": bool(result.get("email_configured")),
            },
        )


_valve_monitor: ValveMonitorScheduler | None = None


def start_valve_monitor(interval_minutes: int | None = None) -> ValveMonitorScheduler | None:
    """按环境变量启动 V社动向监控；未启用时安全跳过。"""
    global _valve_monitor
    enabled = os.environ.get("ENABLE_VALVE_MONITOR", "false").lower() == "true"
    if not enabled:
        logger.info("[ValveMonitor] disabled by ENABLE_VALVE_MONITOR")
        return None
    if _valve_monitor is not None:
        return _valve_monitor
    if interval_minutes is None:
        try:
            interval_minutes = int(os.environ.get("VALVE_MONITOR_INTERVAL_MINUTES", "60"))
        except ValueError:
            interval_minutes = 60
    _valve_monitor = ValveMonitorScheduler(interval_minutes)
    _valve_monitor.start()
    return _valve_monitor
