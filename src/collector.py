"""Docker/生产环境的独立 V5 行情采集进程。"""
from __future__ import annotations

import logging
import signal
import threading

from src.db import init_db
from src.scheduler import start_price_collector


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    init_db()
    collector = start_price_collector()
    if collector is None:
        raise RuntimeError("PriceCollector 未启动，请检查 ENABLE_PRICE_COLLECTOR 和 STEAMDT_API_KEY")

    stop_event = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    signal.signal(signal.SIGINT, lambda *_: stop_event.set())
    stop_event.wait()
    collector.stop()


if __name__ == "__main__":
    main()
