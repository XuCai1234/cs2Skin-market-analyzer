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
