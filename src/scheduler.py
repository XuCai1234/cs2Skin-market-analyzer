"""
后台定时任务 — 收藏商品价格快照采集
"""
from __future__ import annotations

import logging
import threading
import time
import os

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
