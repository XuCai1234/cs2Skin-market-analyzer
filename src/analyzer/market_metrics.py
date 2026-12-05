"""V5 市场指标与可解释量化评分。"""
from __future__ import annotations

from datetime import datetime, timedelta
from statistics import mean, stdev
from typing import Any


def calculate_market_metrics(
    history: list[dict[str, Any]],
    current_price: float | None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """从本地历史计算指标。

    涨跌、挂单与成交量变化均以百分比表示，例如 ``2.2`` 代表 ``+2.2%``。
    至少覆盖对应窗口的自然日范围才会返回该窗口指标。
    """
    reference_time = now or datetime.now()
    points = _normalize_history(history)
    metrics: dict[str, Any] = {
        "avg_price_7d": None,
        "avg_price_30d": None,
        "price_change_7d": None,
        "price_change_30d": None,
        "listing_change_7d": None,
        "volume_change_7d": None,
        "volatility_7d": None,
        "data_insufficient": True,
        "insufficient_windows": [],
        "quant_score": None,
        "quant_score_components": [],
    }

    windows: dict[int, list[dict[str, Any]]] = {}
    for days in (7, 30):
        window = _window_points(points, reference_time, days)
        if not _has_full_window(window, reference_time, days):
            metrics["insufficient_windows"].append(days)
            continue
        windows[days] = window
        prices = _reject_outliers([point["price"] for point in window])
        metrics[f"avg_price_{days}d"] = round(mean(prices), 4)
        metrics[f"price_change_{days}d"] = _percent_change(prices[0], prices[-1])

    if 7 in windows:
        window_7d = windows[7]
        prices_7d = [point["price"] for point in window_7d]
        metrics["volatility_7d"] = _volatility_pct(prices_7d)
        metrics["listing_change_7d"] = _field_change(window_7d, "listing_count")
        metrics["volume_change_7d"] = _field_change(window_7d, "volume")

    metrics["data_insufficient"] = bool(metrics["insufficient_windows"])
    metrics["quant_score"], metrics["quant_score_components"] = _calculate_quant_score(
        current_price=current_price,
        avg_price_7d=metrics["avg_price_7d"],
        avg_price_30d=metrics["avg_price_30d"],
        listing_change_7d=metrics["listing_change_7d"],
        volume_change_7d=metrics["volume_change_7d"],
        volatility_7d=metrics["volatility_7d"],
    )
    return metrics


def _normalize_history(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    for row in history:
        try:
            created_at = datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00"))
            price = float(row["price"])
        except (KeyError, TypeError, ValueError):
            continue
        if price <= 0:
            continue
        points.append({
            "created_at": created_at.replace(tzinfo=None),
            "price": price,
            "listing_count": _optional_float(row.get("listing_count")),
            "volume": _optional_float(row.get("volume")),
        })
    return sorted(points, key=lambda point: point["created_at"])


def _reject_outliers(prices: list[float]) -> list[float]:
    """剔除窗口内的极端价格点。

    历史表里可能混进单平台的异常挂单（例如只剩一条 888 的 BUFF 报价），
    它会同时污染均价和涨跌幅。用中位数 ±3 倍做粗过滤，样本不足时不处理。
    """
    if len(prices) < 3:
        return prices
    ordered = sorted(prices)
    median = ordered[len(ordered) // 2]
    if median <= 0:
        return prices
    low, high = median / 3, median * 3
    kept = [price for price in prices if low <= price <= high]
    return kept if len(kept) >= 2 else prices


def _optional_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _window_points(points: list[dict[str, Any]], now: datetime, days: int) -> list[dict[str, Any]]:
    threshold = now - timedelta(days=days)
    return [point for point in points if threshold <= point["created_at"] <= now]


def _has_full_window(points: list[dict[str, Any]], now: datetime, days: int) -> bool:
    return len(points) >= 2 and points[0]["created_at"] <= now - timedelta(days=days - 1)


def _percent_change(first: float, last: float) -> float | None:
    if first == 0:
        return None
    return round((last - first) / first * 100, 4)


def _field_change(points: list[dict[str, Any]], field: str) -> float | None:
    values = [point[field] for point in points if point[field] is not None]
    if len(values) < 2:
        return None
    return _percent_change(values[0], values[-1])


def _volatility_pct(prices: list[float]) -> float | None:
    if len(prices) < 2:
        return None
    avg = mean(prices)
    return round(stdev(prices) / avg * 100, 4) if avg else None


def _calculate_quant_score(
    *,
    current_price: float | None,
    avg_price_7d: float | None,
    avg_price_30d: float | None,
    listing_change_7d: float | None,
    volume_change_7d: float | None,
    volatility_7d: float | None,
) -> tuple[int | None, list[dict[str, Any]]]:
    """用已具备的数据增减基础 50 分，并逐项返回理由。"""
    if current_price is None or avg_price_7d is None or avg_price_30d is None:
        return None, []

    score = 50
    components: list[dict[str, Any]] = []
    for label, average in (("相对7日均价", avg_price_7d), ("相对30日均价", avg_price_30d)):
        change = _percent_change(average, current_price) or 0
        delta = max(-10, min(10, round(-change)))
        score += delta
        components.append({"factor": label, "value": change, "score_impact": delta})

    for label, value, positive_when_negative in (
        ("挂单变化", listing_change_7d, True),
        ("成交量变化", volume_change_7d, False),
    ):
        if value is None:
            continue
        signed_value = -value if positive_when_negative else value
        delta = max(-10, min(10, round(signed_value / 2)))
        score += delta
        components.append({"factor": label, "value": value, "score_impact": delta})

    if volatility_7d is not None:
        delta = 10 if volatility_7d <= 5 else (-10 if volatility_7d >= 15 else 0)
        score += delta
        components.append({"factor": "7日波动率", "value": volatility_7d, "score_impact": delta})

    return max(0, min(100, score)), components
