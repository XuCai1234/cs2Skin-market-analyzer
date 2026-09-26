"""按平台费用估算买入成本和卖出提现净额。"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP
from typing import Any


_CENT = Decimal("0.01")


@dataclass(frozen=True)
class FeeRule:
    """经官方页面核实的平台费用规则。"""

    display_name: str
    seller_fee_rate: Decimal
    withdrawal_fee_rate: Decimal
    withdrawal_minimum: Decimal
    withdrawal_rounding_unit: Decimal
    source_url: str
    reviewed_on: str

    def seller_fee(self, gross: Decimal) -> Decimal:
        return (gross * self.seller_fee_rate).quantize(_CENT, rounding=ROUND_HALF_UP)

    def withdrawal_fee(self, balance: Decimal) -> Decimal:
        raw_fee = max(balance * self.withdrawal_fee_rate, self.withdrawal_minimum)
        units = (raw_fee / self.withdrawal_rounding_unit).to_integral_value(rounding=ROUND_CEILING)
        return units * self.withdrawal_rounding_unit


# 费率会变化。只把有可公开核实官方页面的平台加入净额计算。
FEE_RULES: dict[str, FeeRule] = {
    "YOUPIN": FeeRule(
        display_name="悠悠有品",
        seller_fee_rate=Decimal("0"),
        withdrawal_fee_rate=Decimal("0.01"),
        withdrawal_minimum=Decimal("2"),
        withdrawal_rounding_unit=Decimal("1"),
        source_url="https://h5.youpin898.com/pc/chargeStandard.html",
        reviewed_on="2026-09-11",
    ),
    "C5": FeeRule(
        display_name="C5GAME",
        seller_fee_rate=Decimal("0.01"),
        withdrawal_fee_rate=Decimal("0.01"),
        withdrawal_minimum=Decimal("1"),
        withdrawal_rounding_unit=Decimal("1"),
        source_url="https://www.c5game.com/help/542383255",
        reviewed_on="2026-09-11",
    ),
}

_ALIASES = {
    "YOUPIN": "YOUPIN",
    "YOUPIN898": "YOUPIN",
    "悠悠有品": "YOUPIN",
    "C5": "C5",
    "C5GAME": "C5",
    "STEAM": "STEAM",
    "BUFF": "BUFF",
    "BUFF163": "BUFF",
    "HALO": "HALOSKINS",
    "HALOSKINS": "HALOSKINS",
}


@dataclass(frozen=True)
class BuyEstimate:
    platform: str
    cost: Decimal


@dataclass(frozen=True)
class SellEstimate:
    platform: str
    gross: Decimal
    seller_fee: Decimal
    withdrawal_fee: Decimal
    cash_net: Decimal


@dataclass
class TradeRecommendation:
    buy: BuyEstimate | None = None
    sell: SellEstimate | None = None
    unverified_sell_platforms: list[str] = field(default_factory=list)
    non_withdrawable_sell_platforms: list[str] = field(default_factory=list)
    validation_warnings: list[str] = field(default_factory=list)

    def to_report_text(self, perspective: str = "balanced") -> str:
        """生成可直接追加到 AI 报告的确定性说明。"""
        parts: list[str] = []
        include_buy = perspective in {"balanced", "buyer"}
        include_sell = perspective in {"balanced", "seller"}
        if include_buy:
            if self.buy:
                parts.append(f"买入优先 {self.buy.platform}，当前最低挂售价约 ¥{self.buy.cost:.2f}")
            else:
                parts.append("暂无有效挂售价，暂不推荐买入平台")

        if include_sell:
            if self.sell:
                parts.append(
                    f"立即卖出并提现优先 {self.sell.platform}，按当前求购价估算到手约 "
                    f"¥{self.sell.cash_net:.2f}（交易费 ¥{self.sell.seller_fee:.2f}，"
                    f"提现费 ¥{self.sell.withdrawal_fee:.2f}）"
                )
            else:
                parts.append("暂无费率已核实且可提现的有效求购，暂不推荐卖出平台")

        cautions: list[str] = []
        if include_sell and self.unverified_sell_platforms:
            names = "、".join(self.unverified_sell_platforms)
            cautions.append(f"{names} 的官方费率未核实，未参与卖出净额排名")
        if include_sell and self.non_withdrawable_sell_platforms:
            names = "、".join(self.non_withdrawable_sell_platforms)
            cautions.append(f"{names} 余额不可提现，未作为现金卖出渠道")
        if self.validation_warnings:
            cautions.append("数据校验：" + "；".join(self.validation_warnings))

        result = "平台建议（单件即时交易并立即全额提现口径）：" + "；".join(parts) + "。"
        if include_buy:
            result += "买入按平台展示挂售价比较，未计支付渠道或充值费。"
        if cautions:
            result += "；".join(cautions) + "。"
        return result + "费率、活动、会员等级和提现方式可能变化，下单前请以平台结算页为准。"


def build_trade_recommendation(platform_prices: list[dict[str, Any]]) -> TradeRecommendation:
    """依据当前挂售价、求购价和已核实费率选出平台。"""
    buy_candidates: list[BuyEstimate] = []
    sell_candidates: list[SellEstimate] = []
    unverified: list[str] = []
    non_withdrawable: list[str] = []
    validation_warnings: list[str] = []

    for row in platform_prices:
        if not isinstance(row, dict):
            continue
        platform = str(row.get("platform") or "").strip()
        if not platform:
            continue
        normalized = _ALIASES.get(platform.upper(), platform.upper())

        flags = set(row.get("validation_flags") or [])
        if flags:
            readable = []
            if "stale_quote" in flags:
                readable.append("报价超过15分钟")
            if "future_timestamp" in flags:
                readable.append("时间戳异常")
            if "missing_timestamp" in flags:
                readable.append("缺少时间戳")
            if flags & {"inverted_own_book", "crossed_market"}:
                readable.append("求购价高于有效挂售价")
            if readable:
                _append_unique(validation_warnings, f"{platform} " + "、".join(readable))

        sell_price = _positive_decimal(row.get("sell_price"))
        if sell_price is not None and row.get("ask_valid", True):
            buy_candidates.append(BuyEstimate(platform=platform, cost=sell_price))

        bid_price = _positive_decimal(row.get("bidding_price"))
        bid_count = _positive_decimal(row.get("bidding_count"))
        if bid_price is None or bid_count is None or not row.get("bid_valid", True):
            continue
        if normalized == "STEAM":
            _append_unique(non_withdrawable, platform)
            continue

        rule = FEE_RULES.get(normalized)
        if rule is None:
            _append_unique(unverified, platform)
            continue

        seller_fee = rule.seller_fee(bid_price)
        balance = bid_price - seller_fee
        withdrawal_fee = min(rule.withdrawal_fee(balance), balance)
        sell_candidates.append(SellEstimate(
            platform=rule.display_name,
            gross=bid_price,
            seller_fee=seller_fee,
            withdrawal_fee=withdrawal_fee,
            cash_net=balance - withdrawal_fee,
        ))

    return TradeRecommendation(
        buy=min(buy_candidates, key=lambda item: item.cost) if buy_candidates else None,
        sell=max(sell_candidates, key=lambda item: item.cash_net) if sell_candidates else None,
        unverified_sell_platforms=unverified,
        non_withdrawable_sell_platforms=non_withdrawable,
        validation_warnings=validation_warnings,
    )


def _positive_decimal(value: Any) -> Decimal | None:
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and number > 0 else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def _append_unique(values: list[str], value: str) -> None:
    if value not in values:
        values.append(value)
