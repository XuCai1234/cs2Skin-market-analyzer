"""Docker/生产环境的独立 V5 行情采集进程。"""
from __future__ import annotations

import logging
import signal
import threading

from src.db import init_db
from src.scheduler import (
    OpportunityCollector,
    PriceCollector,
    start_opportunity_collector,
    start_price_collector,
    start_valve_monitor,
)


Collector = PriceCollector | OpportunityCollector


def start_collectors() -> list[Collector]:
    """启动所有通过环境变量开启的采集器。"""
    return [
        collector
        for collector in (start_price_collector(), start_opportunity_collector())
        if collector is not None
    ]


def stop_collectors(collectors: list[Collector]) -> None:
    for collector in reversed(collectors):
        collector.stop()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    init_db()
    collectors = start_collectors()
    # V社动向监控也挂在采集进程里：web 容器走 gunicorn(src.wsgi:app)，不会执行
    # web_server.main()，因此调度器必须在这里启动，否则 Docker 部署下永不采集。
    valve_monitor = start_valve_monitor()
    if not collectors and valve_monitor is None:
        raise RuntimeError(
            "采集器未启动，请检查 ENABLE_PRICE_COLLECTOR、"
            "ENABLE_OPPORTUNITY_COLLECTOR、ENABLE_VALVE_MONITOR 和 STEAMDT_API_KEY"
        )

    stop_event = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    signal.signal(signal.SIGINT, lambda *_: stop_event.set())
    stop_event.wait()
    stop_collectors(collectors)
    if valve_monitor is not None:
        valve_monitor.stop()


if __name__ == "__main__":
    main()
