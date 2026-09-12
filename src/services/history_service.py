"""本地行情历史的服务封装。"""
from __future__ import annotations

from src.db import get_price_history


class HistoryService:
    """向业务层提供只读的标准化历史行情。"""

    def get_history(self, market_hash_name: str, days: int = 30) -> list[dict]:
        return get_price_history(market_hash_name, days=days)
