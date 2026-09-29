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
    if not collectors:
        raise RuntimeError(
            "采集器未启动，请检查 ENABLE_PRICE_COLLECTOR、"
            "ENABLE_OPPORTUNITY_COLLECTOR 和 STEAMDT_API_KEY"
        )

    stop_event = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    signal.signal(signal.SIGINT, lambda *_: stop_event.set())
    stop_event.wait()
    stop_collectors(collectors)


if __name__ == "__main__":
    main()
