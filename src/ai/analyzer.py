"""仅解释已计算市场数据的 AI 分析器。"""
from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
import re
from typing import Any

import requests

from src.services.market_service import MarketData
from src.services.trade_recommendation import build_trade_recommendation

logger = logging.getLogger(__name__)

AI_LENGTHS = frozenset({"concise", "detailed"})
AI_PERSPECTIVES = frozenset({"balanced", "buyer", "seller"})


def _read_windows_user_env(name: str) -> str:
    """读取 Windows 用户环境变量，兼容服务由旧终端启动的情况。"""
    if os.name != "nt":
        return ""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, _ = winreg.QueryValueEx(key, name)
            return value if isinstance(value, str) else ""
    except (FileNotFoundError, OSError):
        return ""


def _clean_report_content(content: str, *, max_length: int = 160) -> str:
    """移除 Markdown 和列表前缀，并在完整句子处控制长度。"""
    paragraphs = []
    for raw_line in content.splitlines():
        line = re.sub(r"^(?:#{1,6}|[-*•]+|\d+[.、])\s*", "", raw_line.strip())
        if line:
            paragraphs.append(line)
    cleaned = "\n\n".join(paragraphs).strip()
    if len(cleaned) <= max_length:
        return cleaned
    cutoff = cleaned.rfind("。", 0, max_length + 1)
    return (
        cleaned[:cutoff + 1]
        if cutoff > max_length // 4
        else cleaned[:max_length].rstrip("，、；：") + "。"
    )


@dataclass
class AIReport:
    status: str
    content: str | None
    provider: str = "deepseek"
    error: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "status": self.status,
            "content": self.content,
            "provider": self.provider,
            "error": self.error,
        }


class AIAnalyzer:
    """调用兼容 Chat Completions 的 DeepSeek API，且不承担数值计算。"""

    ENDPOINT = "https://api.deepseek.com/chat/completions"

    def __init__(
        self,
        api_key: str | None = None,
        *,
        model: str = "deepseek-chat",
        session: requests.Session | None = None,
    ) -> None:
        self._api_key = api_key or os.environ.get("DEEPSEEK_API_KEY", "") or _read_windows_user_env("DEEPSEEK_API_KEY")
        self._model = model
        self._session = session or requests.Session()

    def analyze(
        self,
        market_data: MarketData,
        metrics: dict[str, Any],
        *,
        length: str = "detailed",
        perspective: str = "balanced",
    ) -> AIReport:
        """生成解释性报告；服务不可用时返回状态而不抛出异常。"""
        if not self._api_key:
            return AIReport(status="unavailable", content=None, error="未配置 DEEPSEEK_API_KEY")

        length_instruction = {
            "concise": (
                "写120至200字、两段自然分析。第一段直接说明市场状态、核心判断和操作倾向；"
                "第二段只选最关键的现有指标解释依据，并说明主要风险和数据局限。"
            ),
            "detailed": (
                "写300至500字、四段自然分析。"
                "第一段给出市场状态、核心判断和适合的操作倾向；"
                "第二段结合价格相对均价、近期变化、挂单、成交量、波动率和量化评分中"
                "实际存在的指标解释依据，不要机械罗列；"
                "第三段给出可执行建议并说明等待、分批、观察或减仓所需关注的条件；"
                "第四段说明主要风险、数据局限和哪些变化可能推翻当前判断。"
            ),
        }[length]
        perspective_instruction = {
            "balanced": "采用综合视角，兼顾准备买入者、已持有者和急于变现者。",
            "buyer": (
                "采用买家视角，聚焦入场价格、等待或分批买入的条件、流动性和追高风险；"
                "不要提供卖出操作建议。"
            ),
            "seller": (
                "采用卖家视角，聚焦退出时机、求购深度、手续费、分批卖出和变现风险；"
                "不要提供买入操作建议。"
            ),
        }[perspective]

        payload = {
            "model": self._model,
            "temperature": 0.3,
            "max_tokens": 400 if length == "concise" else 750,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "你是 CS2 饰品市场分析师，只用中文解释提供的数据。"
                        "不得自行计算、猜测缺失值或伪造成交量。"
                        "不得使用必涨、稳赚、100%上涨等确定性表述。"
                        "只可引用输入中非 null 的数据，引用数字时必须准确并说明含义；"
                        "不得创造目标价、收益率、止损位或未来涨跌幅。"
                        f"{length_instruction}"
                        f"{perspective_instruction}"
                        "交易平台建议由程序另行计算并追加，你不要讨论或推荐交易平台。"
                        "不要使用标题、列表、Markdown、井号、星号或项目符号。"
                    ),
                },
                {"role": "user", "content": self._build_prompt(market_data, metrics)},
            ],
        }
        try:
            response = self._session.post(
                self.ENDPOINT,
                headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=30,
            )
            if response.status_code == 401:
                logger.warning("[AI Analyzer] DeepSeek rejected the configured API key")
                return AIReport(status="failed", content=None, error="DeepSeek API Key 无效或已失效")
            if response.status_code in {402, 429}:
                logger.warning("[AI Analyzer] DeepSeek request limited: HTTP %s", response.status_code)
                return AIReport(status="failed", content=None, error="DeepSeek 余额不足或请求过于频繁")
            if response.status_code >= 500:
                logger.warning("[AI Analyzer] DeepSeek server error: HTTP %s", response.status_code)
                return AIReport(status="failed", content=None, error="DeepSeek 服务暂时异常，请稍后重试")
            response.raise_for_status()
            body = response.json()
            content = _clean_report_content(
                body["choices"][0]["message"]["content"],
                max_length=240 if length == "concise" else 600,
            )
            if not content:
                raise ValueError("AI 返回为空")
            trade_advice = build_trade_recommendation(
                market_data.platform_prices
            ).to_report_text(perspective)
            data_note = self._build_data_note(market_data)
            content = f"{content}\n\n{data_note}\n\n{trade_advice}"
            return AIReport(status="ok", content=content)
        except requests.Timeout as exc:
            logger.warning("[AI Analyzer] request timed out: %s", exc)
            return AIReport(status="failed", content=None, error="连接 DeepSeek 超时，请检查网络")
        except requests.RequestException as exc:
            logger.warning("[AI Analyzer] request failed: %s", exc)
            return AIReport(status="failed", content=None, error="无法连接 DeepSeek，请检查网络或 API Key")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            logger.warning("[AI Analyzer] invalid response: %s", exc)
            return AIReport(status="failed", content=None, error="DeepSeek 返回内容异常，请稍后重试")

    @staticmethod
    def _build_prompt(market_data: MarketData, metrics: dict[str, Any]) -> str:
        """传递标准数据，明确 ``null`` 是未知值而非零。"""
        context = {
            "item_name": market_data.item_name,
            "current_price": market_data.current_price,
            "lowest_price": market_data.lowest_price,
            "listing_count": market_data.listing_count,
            "volume_24h": market_data.volume_24h,
            "estimated_transaction_count_24h": market_data.transaction_count_24h,
            "estimated_transaction_amount_24h": market_data.transaction_amount_24h,
            "transaction_observed_hours": market_data.transaction_observed_hours,
            "transaction_as_of": market_data.transaction_as_of,
            "transaction_data_note": "SteamDT 推算值，不是交易平台确认的真实成交",
            "platform_quotes": market_data.platform_prices,
            "liquidity": market_data.liquidity,
            "metrics": metrics,
            "data_sources": market_data.data_sources,
        }
        return (
            "以下是 Python 已计算的市场数据。null 表示数据不足，不可补全或推断。\n"
            "price_change、listing_change、volume_change、volatility 的单位均为百分比；"
            "quant_score 的范围为 0 至 100，仅代表当前规则评分，不代表收益概率。\n"
            "estimated_transaction 字段是 SteamDT 推算数据，必须明确写为‘推算’；"
            "validation_flags 非空的报价需提示异常，不可用于买卖结论；"
            "liquidity.slippage 为 null 时不可估算或编造滑点。\n"
            f"{json.dumps(context, ensure_ascii=False)}\n\n"
            "请严格遵守系统规定，并把建议写成普通客户容易理解的语言。"
        )

    @staticmethod
    def _build_data_note(market_data: MarketData) -> str:
        if market_data.transaction_count_24h is None:
            transaction_text = "近24小时推算成交暂无可用数据"
        else:
            amount = (
                f"，推算成交额约 ¥{market_data.transaction_amount_24h:.2f}"
                if market_data.transaction_amount_24h is not None else ""
            )
            transaction_text = (
                f"近24小时共覆盖 {market_data.transaction_observed_hours} 个小时点，"
                f"SteamDT 推算成交 {market_data.transaction_count_24h} 笔{amount}"
            )
        liquidity = market_data.liquidity or {}
        quote_ages = [
            int(row["data_age_seconds"])
            for row in market_data.platform_prices
            if row.get("data_age_seconds") is not None
        ]
        quote_time_text = (
            f"当前平台报价距今 {min(quote_ages)} 至 {max(quote_ages)} 秒"
            if quote_ages else "当前平台报价缺少可核验时间戳"
        )
        slippage_text = (
            "多档订单簿滑点已计算"
            if liquidity.get("slippage") is not None
            else str(liquidity.get("slippage_reason") or "多档订单簿不可用，无法可靠计算滑点")
        )
        return (
            f"数据口径：{quote_time_text}。{transaction_text}，"
            f"该数据为推算而非平台成交回执。{slippage_text}。"
        )
