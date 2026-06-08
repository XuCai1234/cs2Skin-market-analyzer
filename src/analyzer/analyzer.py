"""
饰品数据分析引擎
"""
from __future__ import annotations

from decimal import Decimal
from statistics import mean, stdev

from src.api.client import YouPinClient
from src.api.steamdt import SteamDTAPIError, SteamDTClient
from src.analyzer.scoring import judge_risk, make_suggestion, make_summary, score_liquidity
from src.analyzer.util import decimal_mean, normalize_name, safe_ratio
from src.models.models import (
    AnalysisResult,
    PlatformPrice,
    SaleTemplate,
    TradeDataPoint,
    parse_decimal,
)


class SkinAnalyzer:
    """饰品分析器 —— 获取数据并计算各项指标"""

    def __init__(self, client: YouPinClient | None = None, steamdt_client: SteamDTClient | None = None) -> None:
        self._client = client or YouPinClient()
        self._steamdt = steamdt_client

    def analyze(self, keywords: str) -> AnalysisResult:
        # 1. 搜索
        templates = self._client.search(keywords)
        if not templates:
            raise ValueError(f"未找到匹配的饰品: {keywords}")

        template = self._select_template(templates, keywords)
        tid = template.id
        name = template.commodityName

        # 2. SteamDT 跨平台价格
        platform_prices: list[PlatformPrice] = []
        if self._steamdt is not None:
            try:
                mh_name = template.commodityHashName or name
                raw_prices = self._steamdt.get_price_single(mh_name)
                platform_prices = [
                    PlatformPrice(
                        platform=str(p.get("platform", "")),
                        sell_price=parse_decimal(p.get("sellPrice")),
                        sell_count=int(p.get("sellCount", 0)),
                        bidding_price=parse_decimal(p.get("biddingPrice")),
                        bidding_count=int(p.get("biddingCount", 0)),
                    )
                    for p in raw_prices
                    if isinstance(p, dict) and p.get("sellPrice", 0) > 0
                ]
            except SteamDTAPIError:
                pass  # SteamDT 不可用时静默跳过

        # 3. 最低价 + 在售分布（前20条明细）
        lowest = self._client.get_lowest_price(tid)
        on_sale_items = self._client.get_on_sale_list(tid, page_size=20)
        price_tiers = self._build_price_tiers(on_sale_items)

        # 4. 在售总数
        on_sale_total = template.onSaleCount
        if on_sale_total <= 0:
            self._client.get_on_sale_list(tid, page_size=1)
            on_sale_total = self._client.last_total_count

        # 5. 价格走势
        trend = self._client.get_price_trend(tid)

        # ── 计算 ──────────────────────────────────────────────────

        current = template.current_price
        steam = template.steam_price

        discount = 0.0
        if steam > 0:
            discount = float(1 - current / steam)

        discount_level = self._classify_discount(discount)

        prices_7d = self._prices_last_n(trend, 7)
        prices_30d = self._prices_last_n(trend, 30)

        avg7 = decimal_mean(prices_7d) if prices_7d else current
        avg30 = decimal_mean(prices_30d) if prices_30d else current

        change_7d = self._calc_change(prices_7d)
        change_30d = self._calc_change(prices_30d)
        volatility = self._calc_volatility(prices_30d)

        sell_count = on_sale_total
        buy_count = template.onLeaseCount
        s_d_ratio = safe_ratio(sell_count, buy_count)

        trend_points = len(prices_30d)
        liquidity = score_liquidity(sell_count, buy_count, trend_points)

        trend_pattern = self._detect_trend_pattern(prices_30d)

        # 跨平台价差
        spread = self._calc_spread(platform_prices)

        risk = judge_risk(
            change_7d=change_7d,
            change_30d=change_30d,
            s_d_ratio=s_d_ratio,
            liquidity=liquidity,
        )
        suggestion = make_suggestion(
            risk=risk,
            discount=discount,
            change_7d=change_7d,
            liquidity=liquidity,
        )
        summary = make_summary(
            name=name,
            current=current,
            discount=discount,
            risk=risk,
            change_7d=change_7d,
            suggestion=suggestion,
        )

        return AnalysisResult(
            name=name,
            template_id=tid,
            current_price=current,
            steam_price=steam,
            discount_rate=discount,
            discount_level=discount_level,
            lowest_price=lowest or current,
            avg_price_7d=avg7,
            avg_price_30d=avg30,
            change_7d=change_7d,
            change_30d=change_30d,
            volatility=volatility,
            sell_count=sell_count,
            buy_count=buy_count,
            supply_demand_ratio=s_d_ratio,
            total_trades_30d=trend_points,
            liquidity_score=liquidity,
            risk_level=risk,
            suggestion=suggestion,
            summary=summary,
            platform_prices=platform_prices,
            trend_data=[
                {"localDate": d.localDate, "price": float(d.price_value)}
                for d in sorted(trend, key=lambda t: t.date_obj)
                if d.price_value > 0
            ],
            price_tiers=price_tiers,
            trend_pattern=trend_pattern,
            multi_platform_spread=spread,
        )

    # ── 搜索匹配 ──────────────────────────────────────────────────

    @staticmethod
    def _select_template(templates: list[SaleTemplate], keywords: str) -> SaleTemplate:
        normalized = normalize_name(keywords)
        if not normalized:
            return templates[0]

        for item in templates:
            if normalize_name(item.commodityName) == normalized:
                return item

        for item in templates:
            if normalized in normalize_name(item.commodityName):
                return item

        keyword_parts = normalized.split()
        return max(
            templates,
            key=lambda item: sum(
                part in normalize_name(item.commodityName) for part in keyword_parts
            ),
        )

    # ── 统计 ──────────────────────────────────────────────────────

    @staticmethod
    def _prices_last_n(data: list[TradeDataPoint], n: int) -> list[Decimal]:
        sorted_data = sorted(data, key=lambda d: d.date_obj, reverse=True)
        prices = [d.price_value for d in sorted_data[:n] if d.price_value > 0]
        return prices[::-1]

    @staticmethod
    def _calc_change(prices: list[Decimal]) -> float:
        if len(prices) < 2:
            return 0.0
        first, last = prices[0], prices[-1]
        if first == 0:
            return 0.0
        return float((last - first) / first)

    @staticmethod
    def _calc_volatility(prices: list[Decimal]) -> float:
        """计算价格波动率（标准差 / 均值）"""
        if len(prices) < 2:
            return 0.0
        floats = [float(p) for p in prices]
        avg = mean(floats)
        if avg == 0:
            return 0.0
        try:
            return stdev(floats) / avg
        except Exception:
            return 0.0

    # ── V3 新增 ────────────────────────────────────────────────────

    @staticmethod
    def _classify_discount(discount: float) -> str:
        if discount > 0.20:
            return "深度折扣"
        elif discount >= 0.05:
            return "正常折扣"
        elif discount >= 0:
            return "轻度折扣"
        else:
            return "溢价"

    @staticmethod
    def _build_price_tiers(items: list) -> list[dict]:
        """从在售列表提取最低5档价格分布"""
        if not items:
            return []
        prices = sorted(
            [float(parse_decimal(i.price)) for i in items if float(parse_decimal(i.price)) > 0]
        )
        if not prices:
            return []
        if len(prices) <= 5:
            return [{"rank": i + 1, "price": prices[i], "count": 1} for i in range(len(prices))]
        quintile = len(prices) // 5
        tiers = []
        for i in range(5):
            start = i * quintile
            end = len(prices) if i == 4 else (i + 1) * quintile
            chunk = prices[start:end]
            tiers.append({
                "rank": i + 1,
                "price": round(sum(chunk) / len(chunk), 2),
                "count": len(chunk),
            })
        return tiers

    @staticmethod
    def _detect_trend_pattern(prices: list[Decimal]) -> str:
        """识别价格趋势形态"""
        if len(prices) < 5:
            return "数据不足"
        floats = [float(p) for p in prices]
        mid = len(floats) // 2
        first_half = floats[:mid]
        second_half = floats[mid:]

        avg_first = sum(first_half) / len(first_half)
        avg_second = sum(second_half) / len(second_half)
        change = (avg_second - avg_first) / avg_first if avg_first > 0 else 0

        overall_max = max(floats)
        overall_min = min(floats)
        last_price = floats[-1]

        # 判断趋势
        if change > 0.05:
            if last_price >= overall_max * 0.95:
                return "持续上涨（高位）"
            return "震荡上行"
        elif change < -0.05:
            if last_price <= overall_min * 1.05:
                return "持续下跌（低位）"
            return "震荡下行"
        elif abs(change) <= 0.02:
            if last_price <= overall_min * 1.03:
                return "筑底横盘"
            elif last_price >= overall_max * 0.97:
                return "高位横盘"
            return "横盘震荡"
        else:
            return "宽幅震荡"

    @staticmethod
    def _calc_spread(platform_prices: list) -> dict:
        """计算跨平台价差"""
        if not platform_prices:
            return {"lowest_platform": "", "highest_platform": "", "spread_pct": 0}
        sells = [(float(p.sell_price), p.platform) for p in platform_prices if float(p.sell_price) > 0]
        if len(sells) < 2:
            lowest = sells[0] if sells else ("", "")
            return {"lowest_platform": lowest[1], "highest_platform": lowest[1], "spread_pct": 0}
        sells.sort()
        lo_price, lo_name = sells[0]
        hi_price, hi_name = sells[-1]
        spread = float((hi_price - lo_price) / lo_price * 100) if lo_price > 0 else 0
        return {
            "lowest_platform": lo_name,
            "lowest_price": round(lo_price, 2),
            "highest_platform": hi_name,
            "highest_price": round(hi_price, 2),
            "spread_pct": round(spread, 2),
        }
