"""
悠悠有品 CS2 饰品市场分析 — 数据模型
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum

from typing import Optional

from pydantic import BaseModel, Field, field_validator


def parse_decimal(value: object, default: Decimal = Decimal("0")) -> Decimal:
    if value is None:
        return default
    try:
        text = str(value).strip().replace(",", "")
        if not text:
            return default
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return default


# ── API 响应模型 ──────────────────────────────────────────────────


class SaleTemplate(BaseModel):
    """搜索结果中的饰品条目"""

    id: int
    commodityName: str
    commodityHashName: str = ""
    price: str = "0"
    steamPrice: str = "0"
    steamUsdPrice: str = "0"
    gameId: str | None = None
    onSaleCount: int = 0
    onLeaseCount: int = 0
    rent: str = "0"
    leaseDeposit: str = "0"
    leaseUnitPrice: str = "0"
    longLeaseUnitPrice: str = "0"

    @field_validator("gameId", mode="before")
    @classmethod
    def coerce_game_id(cls, v: object) -> str | None:
        if v is None:
            return None
        return str(v)

    @field_validator("onSaleCount", "onLeaseCount", mode="before")
    @classmethod
    def coerce_inventory_count(cls, v: object) -> object:
        return 0 if v is None else v

    @property
    def current_price(self) -> Decimal:
        return parse_decimal(self.price)

    @property
    def steam_price(self) -> Decimal:
        return parse_decimal(self.steamPrice)

    @property
    def steam_usd_price(self) -> Decimal:
        return parse_decimal(self.steamUsdPrice)


class TemplateInfo(BaseModel):
    """饰品详情信息（兼容）"""

    steamPrice: str = "0"
    sellNumber: int = 0
    purchaseNumber: int = 0
    leaseNumber: int = 0
    commodityName: str = ""


class TemplateDetail(BaseModel):
    """饰品详情响应（兼容）"""

    templateInfo: TemplateInfo = Field(default_factory=TemplateInfo)


class OnSaleItem(BaseModel):
    """在售列表中的单个商品"""

    price: str = "0"
    userId: str = ""

    @field_validator("userId", mode="before")
    @classmethod
    def coerce_user_id(cls, v: object) -> str:
        if v is None:
            return ""
        return str(v)


class TradeDataPoint(BaseModel):
    """价格走势数据点"""

    localDate: str
    price: str = "0"

    @property
    def date_obj(self) -> date:
        return date.fromisoformat(self.localDate)

    @property
    def price_value(self) -> Decimal:
        return parse_decimal(self.price)


class PriceTrendResponse(BaseModel):
    """价格走势响应"""

    tradeDataList: list[TradeDataPoint] = Field(default_factory=list)

    @field_validator("tradeDataList", mode="before")
    @classmethod
    def coerce_none_to_empty(cls, v: object) -> object:
        return v if v is not None else []


# ── 分析结果模型 ──────────────────────────────────────────────────


class RiskLevel(str, Enum):
    LOW = "低"
    MEDIUM = "中"
    HIGH = "高"


class SuggestionType(str, Enum):
    BUY = "适合入手"
    WATCH = "观望"
    AVOID = "不建议买入"
    SELL = "建议出售"


class PlatformPrice(BaseModel):
    """SteamDT 跨平台价格"""

    platform: str = ""
    sell_price: Decimal = Decimal("0")
    sell_count: int = 0
    bidding_price: Decimal = Decimal("0")
    bidding_count: int = 0


class AnalysisResult(BaseModel):
    """饰品分析最终结果"""

    name: str
    template_id: int
    current_price: Decimal = Decimal("0")
    steam_price: Decimal = Decimal("0")
    discount_rate: float = 0.0
    discount_level: str = ""  # 深度折扣 / 正常折扣 / 溢价
    lowest_price: Decimal = Decimal("0")
    avg_price_7d: Decimal = Decimal("0")
    avg_price_30d: Decimal = Decimal("0")
    change_7d: float = 0.0
    change_30d: float = 0.0
    volatility: float = 0.0
    sell_count: int = 0
    buy_count: int = 0
    supply_demand_ratio: float = 0.0
    total_trades_30d: int = 0
    liquidity_score: int = 0
    risk_level: RiskLevel = RiskLevel.MEDIUM
    suggestion: SuggestionType = SuggestionType.WATCH
    summary: str = ""
    platform_prices: list[PlatformPrice] = Field(default_factory=list)
    trend_data: list[dict] = Field(default_factory=list)
    price_tiers: list[dict] = Field(default_factory=list)  # 在售最低5档
    trend_pattern: str = ""  # 趋势形态
    multi_platform_spread: dict = Field(default_factory=dict)  # 跨平台价差

    def rich_dict(self) -> dict[str, str]:
        fmt_pct = lambda v: f"{v:+.2%}"
        fmt_money = lambda v: f"¥{v:,.2f}"
        return {
            "饰品名称": self.name,
            "当前价格": fmt_money(self.current_price),
            "Steam价格": fmt_money(self.steam_price),
            "折扣率": f"{self.discount_rate:.1%}",
            "最低在售价": fmt_money(self.lowest_price),
            "7日均价": fmt_money(self.avg_price_7d),
            "30日均价": fmt_money(self.avg_price_30d),
            "7日涨跌": fmt_pct(self.change_7d),
            "30日涨跌": fmt_pct(self.change_30d),
            "波动率": f"{self.volatility:.2f}",
            "在售数量": str(self.sell_count),
            "求购数量": str(self.buy_count),
            "供需比": f"{self.supply_demand_ratio:.2f}",
            "30日趋势样本": str(self.total_trades_30d),
            "流动性评分": f"{self.liquidity_score}/100",
            "风险等级": self.risk_level.value,
            "建议": self.suggestion.value,
        }
