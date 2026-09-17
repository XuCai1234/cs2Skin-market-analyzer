"""长期市场机会指标与可解释评分。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from math import log10
from statistics import median, pstdev
from typing import Any


def calculate_opportunity_metrics(
    history: list[dict[str, Any]],
    current_price: float | None,
    platform_prices: list[dict[str, Any]],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    reference = now or datetime.now(timezone.utc).replace(tzinfo=None)
    points = _points(history, reference)
    prices = [point["price"] for point in points]
    latest_at = points[-1]["created_at"] if points else None
    coverage_days = (latest_at - points[0]["created_at"]).days if len(points) > 1 else 0
    current = float(current_price) if current_price and current_price > 0 else (prices[-1] if prices else None)

    changes = {days: _change(points, current, reference, days) for days in (90, 180, 365)}
    price_percentile = _percentile(prices, current)
    median_price = round(median(prices), 4) if prices else None
    median_deviation = _pct(median_price, current) if median_price and current else None
    max_drawdown = _max_drawdown(prices)
    volatility = _return_volatility(prices)
    listing_change = _field_change(points, "listing_count", reference, 90)

    valid_platforms = [row for row in platform_prices if _positive(row.get("sell_price"))]
    listings = sum(max(_number(row.get("sell_count")) or 0, 0) for row in valid_platforms)
    bids = sum(max(_number(row.get("bidding_count")) or 0, 0) for row in valid_platforms)
    spread = _best_spread(valid_platforms)

    valuation_score = round(35 * (1 - price_percentile / 100)) if price_percentile is not None else 0
    supply_score = _supply_score(listing_change)
    liquidity_score = _liquidity_score(len(valid_platforms), listings, bids, spread)
    stability_score = _stability_score(volatility, max_drawdown, changes[90])
    score = max(0, min(100, valuation_score + supply_score + liquidity_score + stability_score))

    sources = {_source_platform(str(point.get("source") or "")) for point in points}
    sources.discard("")
    source_inconsistent = len(sources) > 1
    age_hours = (reference - latest_at).total_seconds() / 3600 if latest_at else None
    confidence = _confidence(coverage_days, len(points), listing_change, len(valid_platforms), age_hours)
    if source_inconsistent:
        confidence = max(0, confidence - 20)

    category = _category(valuation_score, supply_score, stability_score)
    risk_tags: list[str] = []
    if source_inconsistent:
        risk_tags.append("历史来源不一致")
    if age_hours is None or age_hours > 48:
        risk_tags.append("行情陈旧")
    if coverage_days < 180:
        risk_tags.append("历史不足")
    if volatility is not None and volatility > 8:
        risk_tags.append("波动较高")
    if listings < 50 or bids < 5:
        risk_tags.append("流动性偏低")
    reasons = _reasons(price_percentile, median_deviation, listing_change, changes[365])

    eligible = (
        confidence >= 60
        and current is not None
        and bool(valid_platforms)
        and age_hours is not None
        and age_hours <= 48
        and not source_inconsistent
    )
    return {
        "score": score,
        "confidence": confidence,
        "eligible": eligible,
        "category": category,
        "components": {
            "valuation": valuation_score,
            "supply": supply_score,
            "liquidity": liquidity_score,
            "stability": stability_score,
        },
        "current_price": current,
        "price_percentile_365d": price_percentile,
        "median_price_365d": median_price,
        "median_deviation_365d": median_deviation,
        "change_90d": changes[90],
        "change_180d": changes[180],
        "change_365d": changes[365],
        "max_drawdown_365d": max_drawdown,
        "volatility_365d": volatility,
        "listing_change_90d": listing_change,
        "listing_count": int(listings),
        "bid_count": int(bids),
        "platform_count": len(valid_platforms),
        "best_spread": spread,
        "coverage_days": coverage_days,
        "sample_count": len(points),
        "latest_at": latest_at.isoformat(sep=" ") if latest_at else None,
        "source_inconsistent": source_inconsistent,
        "risk_tags": risk_tags,
        "reasons": reasons,
        "trend": [{"date": p["created_at"].date().isoformat(), "price": p["price"]} for p in points[-30:]],
    }


def _points(history: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    result = []
    threshold = now - timedelta(days=366)
    for row in history:
        try:
            created = datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00")).replace(tzinfo=None)
            price = float(row["price"])
        except (KeyError, TypeError, ValueError):
            continue
        if price <= 0 or not threshold <= created <= now:
            continue
        result.append({**row, "created_at": created, "price": price})
    return sorted(result, key=lambda row: row["created_at"])


def _change(points: list[dict[str, Any]], current: float | None, now: datetime, days: int) -> float | None:
    if current is None:
        return None
    target = now - timedelta(days=days)
    candidates = [p for p in points if abs((p["created_at"] - target).total_seconds()) <= 7 * 86400]
    if not candidates:
        return None
    start = min(candidates, key=lambda p: abs((p["created_at"] - target).total_seconds()))["price"]
    return _pct(start, current)


def _pct(first: float | None, last: float | None) -> float | None:
    return round((last - first) / first * 100, 2) if first and last is not None else None


def _percentile(prices: list[float], current: float | None) -> float | None:
    if not prices or current is None:
        return None
    below = sum(1 for price in prices if price < current)
    equal = sum(1 for price in prices if price == current)
    return round((below + equal * 0.5) / len(prices) * 100, 1)


def _max_drawdown(prices: list[float]) -> float | None:
    if len(prices) < 2:
        return None
    peak = prices[0]
    drawdown = 0.0
    for price in prices[1:]:
        peak = max(peak, price)
        drawdown = min(drawdown, (price - peak) / peak * 100)
    return round(drawdown, 2)


def _return_volatility(prices: list[float]) -> float | None:
    returns = [(b - a) / a * 100 for a, b in zip(prices, prices[1:]) if a > 0]
    return round(pstdev(returns), 2) if len(returns) >= 2 else None


def _field_change(points: list[dict[str, Any]], field: str, now: datetime, days: int) -> float | None:
    values = [(p["created_at"], _number(p.get(field))) for p in points if _number(p.get(field)) is not None]
    values = [value for value in values if value[0] >= now - timedelta(days=days)]
    return _pct(values[0][1], values[-1][1]) if len(values) >= 2 else None


def _best_spread(platforms: list[dict[str, Any]]) -> float | None:
    asks = [_number(row.get("sell_price")) for row in platforms]
    bids = [_number(row.get("bidding_price")) for row in platforms if (_number(row.get("bidding_count")) or 0) > 0]
    asks = [value for value in asks if value and value > 0]
    bids = [value for value in bids if value and value > 0]
    return _pct(min(asks), max(bids)) if asks and bids else None


def _supply_score(change: float | None) -> int:
    if change is None:
        return 8
    return round(max(0, min(25, 12.5 - change * 0.42)))


def _liquidity_score(platforms: int, listings: float, bids: float, spread: float | None) -> int:
    platform_points = min(platforms, 4) * 2
    listing_points = min(6, max(0, log10(max(listings, 1)) * 2))
    bid_points = min(4, max(0, log10(max(bids, 1)) * 1.5))
    spread_points = 2 if spread is not None and spread >= -8 else 0
    return round(min(20, platform_points + listing_points + bid_points + spread_points))


def _stability_score(volatility: float | None, drawdown: float | None, change_90d: float | None) -> int:
    volatility_points = 7 if volatility is not None and volatility <= 3 else (3 if volatility is not None and volatility <= 8 else 0)
    drawdown_points = 7 if drawdown is not None and drawdown >= -25 else (3 if drawdown is not None and drawdown >= -50 else 0)
    momentum_points = 6 if change_90d is not None and -10 <= change_90d <= 40 else (2 if change_90d is not None and -30 <= change_90d <= 80 else 0)
    return volatility_points + drawdown_points + momentum_points


def _confidence(coverage: int, samples: int, listing_change: float | None, platforms: int, age_hours: float | None) -> int:
    coverage_points = min(60, round(coverage / 365 * 60))
    sample_points = min(15, round(samples / 180 * 15))
    listing_points = 10 if listing_change is not None else 0
    platform_points = min(10, platforms * 3)
    freshness_points = 5 if age_hours is not None and age_hours <= 24 else (2 if age_hours is not None and age_hours <= 48 else 0)
    return min(100, coverage_points + sample_points + listing_points + platform_points + freshness_points)


def _category(valuation: int, supply: int, stability: int) -> str:
    if valuation >= 25:
        return "undervalued"
    if supply >= 18:
        return "supply"
    if stability >= 15:
        return "stable"
    return "overall"


def _reasons(percentile: float | None, deviation: float | None, supply: float | None, yearly: float | None) -> list[str]:
    reasons = []
    if percentile is not None:
        reasons.append(f"现价位于近一年价格的 {percentile:.0f}% 分位")
    if deviation is not None:
        reasons.append(f"较近一年中位价{deviation:+.1f}%")
    if supply is not None:
        reasons.append(f"90 日挂单量{supply:+.1f}%")
    if yearly is not None:
        reasons.append(f"近一年价格{yearly:+.1f}%")
    return reasons[:3]


def _source_platform(source: str) -> str:
    value = source.casefold()
    if ":" not in value:
        return ""
    return value.rsplit(":", 1)[-1]


def _number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _positive(value: Any) -> bool:
    number = _number(value)
    return number is not None and number > 0
