"""独立采集进程启动测试。"""

from unittest.mock import Mock

import src.collector as collector_module


def test_start_collectors_starts_price_and_opportunity(monkeypatch):
    price = Mock()
    opportunity = Mock()
    monkeypatch.setattr(collector_module, "start_price_collector", Mock(return_value=price))
    monkeypatch.setattr(
        collector_module,
        "start_opportunity_collector",
        Mock(return_value=opportunity),
    )

    collectors = collector_module.start_collectors()

    assert collectors == [price, opportunity]


def test_start_collectors_allows_only_one_enabled(monkeypatch):
    opportunity = Mock()
    monkeypatch.setattr(collector_module, "start_price_collector", Mock(return_value=None))
    monkeypatch.setattr(
        collector_module,
        "start_opportunity_collector",
        Mock(return_value=opportunity),
    )

    assert collector_module.start_collectors() == [opportunity]


def test_stop_collectors_stops_every_started_collector():
    collectors = [Mock(), Mock()]

    collector_module.stop_collectors(collectors)

    for collector in collectors:
        collector.stop.assert_called_once_with()


def _stub_main(monkeypatch, valve):
    """让 main() 只装配不阻塞、不发网络请求。"""
    import threading

    monkeypatch.setattr(collector_module, "init_db", Mock())
    monkeypatch.setattr(collector_module, "start_price_collector", Mock(return_value=None))
    monkeypatch.setattr(collector_module, "start_opportunity_collector", Mock(return_value=None))
    monkeypatch.setattr(threading.Event, "wait", lambda self, *a, **k: True)
    monkeypatch.setattr(collector_module.signal, "signal", lambda *a, **k: None)
    monkeypatch.setattr(collector_module, "start_valve_monitor", Mock(return_value=valve))


def test_main_starts_valve_monitor(monkeypatch):
    """回归：Docker 部署下 web 走 gunicorn(src.wsgi:app)，不会执行 web_server.main()，

    V社调度器必须由采集进程启动，否则线上永远没有 valve_monitor 心跳。
    """
    valve = Mock()
    _stub_main(monkeypatch, valve)

    collector_module.main()

    collector_module.start_valve_monitor.assert_called_once_with()
    valve.stop.assert_called_once_with()


def test_main_tolerates_valve_monitor_only(monkeypatch):
    """只开 V社监控（价格/机会采集器都没开）时不应抛 RuntimeError。"""
    valve = Mock()
    _stub_main(monkeypatch, valve)

    collector_module.main()  # 不应抛异常

    valve.stop.assert_called_once_with()
