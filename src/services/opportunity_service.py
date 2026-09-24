"""长期机会候选池、快照生成与筛选。"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

from src.analyzer.opportunity_metrics import calculate_opportunity_metrics
from src.db import (
    get_opportunity_snapshots,
    get_price_history,
    get_tracked_items,
    upsert_opportunity_snapshot,
)
from src.services.item_resolver import display_item_name, resolve_item_image
from src.services.market_service import MarketData


_SEEDS_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "resources", "opportunity_seeds.json")


class OpportunityService:
    CATEGORIES = {"overall", "undervalued", "supply", "stable"}
    SORTS = {"score", "confidence", "price_asc", "price_desc", "updated"}

    def candidates(self) -> list[dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        try:
            with open(_SEEDS_PATH, "r", encoding="utf-8") as handle:
                seeds = json.load(handle)
        except (OSError, json.JSONDecodeError):
            seeds = []
        for item in [*seeds, *get_tracked_items(enabled_only=True)]:
            market_hash_name = str(item.get("market_hash_name") or "").strip()
            if market_hash_name:
                merged[market_hash_name.casefold()] = {
                    "name": str(item.get("item_name") or item.get("name") or market_hash_name),
                    "market_hash_name": market_hash_name,
                    "template_id": int(item.get("template_id") or 0),
                    "canonical_platform": item.get("canonical_platform"),
                }
        return list(merged.values())

    def cache_market(self, market: MarketData) -> dict[str, Any]:
        metrics = calculate_opportunity_metrics(
            market.history,
            market.canonical_price or market.current_price,
            market.platform_prices,
        )
        display_name = display_item_name(market.market_hash_name, market.item_name)
        metrics["schema_version"] = 2
        metrics["image_url"] = resolve_item_image(market.market_hash_name, display_name)
        metrics["canonical_platform"] = market.canonical_platform
        upsert_opportunity_snapshot(
            display_name,
            market.market_hash_name,
            metrics,
            template_id=market.template_id,
        )
        return metrics

    def rebuild_local_cache(self) -> None:
        cached = {
            item["market_hash_name"].casefold()
            for item in get_opportunity_snapshots()
            if item.get("schema_version") == 2
        }
        for candidate in self.candidates():
            key = candidate["market_hash_name"].casefold()
            if key in cached:
                continue
            history = get_price_history(candidate["market_hash_name"], days=366)
            if not history:
                continue
            current = float(history[-1]["price"])
            market = MarketData(
                item_name=candidate["name"],
                market_hash_name=candidate["market_hash_name"],
                current_price=current,
                lowest_price=current,
                listing_count=history[-1].get("listing_count"),
                volume_24h=history[-1].get("volume"),
                platform_prices=[],
                history=history,
                data_sources={"local_history": "ok"},
                template_id=candidate["template_id"],
                canonical_platform=candidate.get("canonical_platform"),
            )
            self.cache_market(market)

    def list(
        self,
        *,
        category: str = "overall",
        price_min: float | None = None,
        price_max: float | None = None,
        min_score: int = 0,
        min_confidence: int = 0,
        sort: str = "score",
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        self.rebuild_local_cache()
        candidates = self.candidates()
        rows = get_opportunity_snapshots()
        if category != "overall":
            rows = [row for row in rows if row.get("category") == category]
        rows = [row for row in rows if int(row.get("score") or 0) >= min_score]
        rows = [row for row in rows if int(row.get("confidence") or 0) >= min_confidence]
        if price_min is not None:
            rows = [row for row in rows if row.get("current_price") is not None and row["current_price"] >= price_min]
        if price_max is not None:
            rows = [row for row in rows if row.get("current_price") is not None and row["current_price"] <= price_max]
        key, reverse = {
            "score": (lambda row: (bool(row.get("eligible")), row.get("score") or 0), True),
            "confidence": (lambda row: row.get("confidence") or 0, True),
            "price_asc": (lambda row: row.get("current_price") or float("inf"), False),
            "price_desc": (lambda row: row.get("current_price") or 0, True),
            "updated": (lambda row: row.get("updated_at") or "", True),
        }[sort]
        rows.sort(key=key, reverse=reverse)
        total = len(rows)
        start = (page - 1) * page_size
        page_rows = rows[start:start + page_size]
        for row in page_rows:
            row["name"] = display_item_name(row["market_hash_name"], row.get("name"))
            image_url = resolve_item_image(row["market_hash_name"], row["name"])
            if image_url != "/empty-weapon.webp":
                row["image_url"] = image_url
            else:
                row["image_url"] = row.get("image_url") or image_url
        timestamps = [row.get("updated_at") for row in rows if row.get("updated_at")]
        return {
            "as_of": max(timestamps) if timestamps else None,
            "candidate_count": len(candidates),
            "valid_count": sum(1 for row in rows if row.get("eligible")),
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": page_rows,
            "freshness": "empty" if not timestamps else _freshness(max(timestamps)),
        }


def _freshness(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        age = datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return "unknown"
    return "fresh" if age.total_seconds() <= 7200 else "stale"
