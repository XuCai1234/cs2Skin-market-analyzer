"""
通用工具函数 — 名称标准化、Decimal 均值、安全除法
"""
from __future__ import annotations

from decimal import Decimal
from statistics import mean


def normalize_name(value: str) -> str:
    """标准化饰品名称用于模糊匹配"""
    return " ".join(value.casefold().split())


def decimal_mean(values: list[Decimal]) -> Decimal:
    return Decimal(str(mean(float(v) for v in values)))


def safe_ratio(a: int, b: int) -> float:
    """安全除法，b=0 时返回 float(a) 而非无穷大"""
    if b == 0:
        return float(a) if a > 0 else 1.0
    return a / b
