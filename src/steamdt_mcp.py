"""Expose SteamDT order-book depth as a local MCP tool."""

from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from src.api.steamdt import SteamDTAPIError, create_interactive_client


server = FastMCP("steamdt-market-depth")


def _number(value: Any) -> float:
    try:
        return max(float(value or 0), 0.0)
    except (TypeError, ValueError):
        return 0.0


def _count(value: Any) -> int:
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError):
        return 0


def build_market_depth(
    market_hash_name: str,
    raw_prices: list[dict[str, Any]],
    platform: str | None = None,
) -> dict[str, Any]:
    """Normalize SteamDT listing and bidding counts without calling them volume."""
    selected_platform = str(platform or "").strip().upper()
    rows: list[dict[str, Any]] = []

    for raw in raw_prices:
        if not isinstance(raw, dict):
            continue
        platform_name = str(raw.get("platform") or "").strip().upper()
        if not platform_name or (selected_platform and platform_name != selected_platform):
            continue

        sell_price = _number(raw.get("sellPrice"))
        bidding_price = _number(raw.get("biddingPrice"))
        spread = sell_price - bidding_price if sell_price > 0 and bidding_price > 0 else None
        rows.append(
            {
                "platform": platform_name,
                "platformItemId": str(raw.get("platformItemId") or ""),
                "sellPrice": sell_price,
                "sellCount": _count(raw.get("sellCount")),
                "biddingPrice": bidding_price,
                "biddingCount": _count(raw.get("biddingCount")),
                "spread": round(spread, 4) if spread is not None else None,
                "spreadPctOfAsk": (
                    round(spread / sell_price * 100, 4)
                    if spread is not None and sell_price > 0
                    else None
                ),
                "updateTime": _count(raw.get("updateTime")),
            }
        )

    return {
        "marketHashName": market_hash_name,
        "dataType": "order_book_snapshot",
        "isTransactionVolume": False,
        "note": "sellCount 是在售数量，biddingCount 是求购数量；二者均不代表历史成交量。",
        "platforms": rows,
    }


@server.tool()
def get_item_market_depth(
    market_hash_name: str,
    platform: str | None = None,
) -> dict[str, Any]:
    """查询饰品各平台当前在售/求购数量及买卖价差。

    这是订单簿快照，不是真实成交量。platform 可选，例如 STEAM、BUFF、YOUPIN、C5。
    """
    item_name = market_hash_name.strip()
    if not item_name:
        raise ValueError("market_hash_name 不能为空")
    if len(item_name) > 100:
        raise ValueError("market_hash_name 不能超过 100 个字符")

    api_key = os.environ.get("STEAMDT_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("本机未配置 STEAMDT_API_KEY")

    try:
        prices = create_interactive_client(api_key).get_price_single(item_name)
    except SteamDTAPIError as exc:
        raise RuntimeError(str(exc)) from exc
    return build_market_depth(item_name, prices, platform)


if __name__ == "__main__":
    server.run(transport="stdio")
