"""
评分与建议函数 — 风险判断、操作建议、流动性评分
"""
from __future__ import annotations

from src.models.models import RiskLevel, SuggestionType


def score_liquidity(sell: int, buy: int, trades: int) -> int:
    """计算流动性评分 (0-100)"""
    score = 0
    total_order = sell + buy
    if total_order >= 1000:
        score += 40
    elif total_order >= 500:
        score += 30
    elif total_order >= 200:
        score += 20
    elif total_order >= 50:
        score += 10

    if trades >= 500:
        score += 60
    elif trades >= 200:
        score += 45
    elif trades >= 100:
        score += 30
    elif trades >= 30:
        score += 15

    return min(score, 100)


def judge_risk(
    change_7d: float,
    change_30d: float,
    s_d_ratio: float,
    liquidity: int,
) -> RiskLevel:
    """三维风险评估：趋势 + 供需 + 流动性"""
    risk_score = 0
    if change_7d < -0.10:
        risk_score += 3
    elif change_7d < -0.05:
        risk_score += 2
    elif change_7d < -0.02:
        risk_score += 1

    if change_30d < -0.15:
        risk_score += 3
    elif change_30d < -0.08:
        risk_score += 2
    elif change_30d < -0.03:
        risk_score += 1

    if s_d_ratio > 10:
        risk_score += 2
    elif s_d_ratio > 5:
        risk_score += 1

    if liquidity < 30:
        risk_score += 2
    elif liquidity < 50:
        risk_score += 1

    if change_7d > 0.15:
        risk_score += 1

    if risk_score >= 5:
        return RiskLevel.HIGH
    if risk_score >= 3:
        return RiskLevel.MEDIUM
    return RiskLevel.LOW


def make_suggestion(
    risk: RiskLevel,
    discount: float,
    change_7d: float,
    liquidity: int,
) -> SuggestionType:
    """根据风险+折扣+趋势生成操作建议"""
    if risk == RiskLevel.HIGH:
        return SuggestionType.AVOID

    if discount > 0.10 and risk == RiskLevel.LOW and liquidity >= 50:
        return SuggestionType.BUY

    if change_7d > 0.10 and liquidity >= 50:
        return SuggestionType.SELL

    if discount > 0.15:
        return SuggestionType.BUY

    return SuggestionType.WATCH


def make_summary(
    name: str,
    current,
    discount: float,
    risk: RiskLevel,
    change_7d: float,
    suggestion: SuggestionType,
) -> str:
    """生成一行中文总结"""
    if suggestion == SuggestionType.BUY:
        return (
            f"当前 {name} 价格 ¥{current:.2f}，"
            f"折扣 {discount:.1%}，风险 {risk.value}，建议入手。"
        )
    if suggestion == SuggestionType.SELL:
        return (
            f"当前 {name} 价格 ¥{current:.2f}，"
            f"近7日涨幅 {change_7d:+.2%}，建议逢高出售。"
        )
    if suggestion == SuggestionType.AVOID:
        return f"当前 {name} 风险较高，不建议买入。"
    return (
        f"当前 {name} 价格 ¥{current:.2f}，"
        f"风险 {risk.value}，建议观望。"
    )
