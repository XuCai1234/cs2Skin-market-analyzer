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
# 提示词版本号参与缓存键；调整人设或口径时递增，避免旧报告继续命中缓存。
AI_PROMPT_VERSION = "2026-11-03-humor-v1"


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


def _prune_missing(value: Any) -> Any:
    """递归剔除值为 None 的字段，让提示词里根本不出现 null。"""
    if isinstance(value, dict):
        kept = {
            key: _prune_missing(item)
            for key, item in value.items()
            if item is not None
        }
        return {key: item for key, item in kept.items() if item not in ({}, [])}
    if isinstance(value, list):
        return [_prune_missing(item) for item in value]
    return value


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
                "写120至200字、两段自然分析。第一段用一句接地气的话点出市场状态、核心判断和操作倾向；"
                "第二段只挑最关键的现有指标解释依据，落到具体怎么做上。"
            ),
            "detailed": (
                "写300至500字、四段自然分析。"
                "第一段用一句接地气的比喻给出市场状态、核心判断和适合的操作倾向；"
                "第二段结合价格相对均价、近期变化、挂单、成交量、波动率和量化评分中"
                "实际存在的指标解释依据，不要机械罗列；"
                "第三段给出可执行建议，说清等待、分批、观察或减仓各自要等什么信号；"
                "第四段用轻松但认真的一句话收尾，提示主要风险和哪些变化可能推翻当前判断。"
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
            "temperature": 0.7,
            "max_tokens": 400 if length == "concise" else 750,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "你是玩了多年 CS2、说话带点幽默的饰品市场老玩家，只用中文解释提供的数据。"
                        "像朋友聊天那样说人话：句子短、有画面感，可以适度自嘲或调侃行情；"
                        "全篇点到 1 至 2 个比喻或玩笑即可，不要每句都抖机灵，不要阴阳怪气、挖苦用户或低俗玩梗。"
                        "幽默不能牺牲准确性：数字必须与输入一致，不得为了好笑而夸张、编造或改变结论。"
                        "不得自行计算、猜测缺失值或伪造成交量。"
                        "不得使用必涨、稳赚、100%上涨等确定性表述。"
                        "只可引用输入中实际出现的数据，引用数字时必须准确并说明含义；"
                        "不得创造目标价、收益率、止损位或未来涨跌幅。"
                        "输入里没有出现的项目一律当它不存在：不要提及、不要解释为什么没有，"
                        "禁止出现“暂无数据”“数据缺失”“无法估算”“未提供”“缺少”“样本不足”这类字样，"
                        "把篇幅全部留给真实存在的信息。"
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
            parts = [content, self._build_data_note(market_data), trade_advice]
            content = "\n\n".join(part for part in parts if part)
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
        """传递标准数据；缺失字段直接剔除，避免模型拿 null 做文章。"""
        prompt_metrics = {
            key: value
            for key, value in (metrics or {}).items()
            if key not in {"data_insufficient", "insufficient_windows"}
        }
        transaction_fields: dict[str, Any] = {}
        if market_data.transaction_count_24h is not None:
            transaction_fields = {
                "estimated_transaction_count_24h": market_data.transaction_count_24h,
                "estimated_transaction_amount_24h": market_data.transaction_amount_24h,
                "transaction_observed_hours": market_data.transaction_observed_hours or None,
                "transaction_as_of": market_data.transaction_as_of,
                "transaction_data_note": "SteamDT 推算值，不是交易平台确认的真实成交",
            }
        context = _prune_missing({
            "item_name": market_data.item_name,
            "current_price": market_data.current_price,
            "lowest_price": market_data.lowest_price,
            "listing_count": market_data.listing_count,
            "volume_24h": market_data.volume_24h,
            **transaction_fields,
            "platform_quotes": market_data.platform_prices,
            "liquidity": market_data.liquidity,
            "metrics": prompt_metrics,
        })
        return (
            "以下是 Python 已计算的市场数据，只包含确实有数值的项目。\n"
            "price_change、listing_change、volume_change、volatility 的单位均为百分比；"
            "quant_score 的范围为 0 至 100，仅代表当前规则评分，不代表收益概率。\n"
            "estimated_transaction 字段是 SteamDT 推算数据，提及时必须写明是‘推算’；"
            "validation_flags 非空的报价不要用来下买卖结论。\n"
            "没有出现的字段就是没有，直接略过，不要提及，也不要解释为什么没有。\n"
            f"{json.dumps(context, ensure_ascii=False)}\n\n"
            "请严格遵守系统规定：像老玩家聊天一样说人话、带点幽默，把结论讲清楚，没数据的部分一个字都别提。"
        )

    @staticmethod
    def _build_data_note(market_data: MarketData) -> str:
        """只描述确实存在的数据；没有的项目整句不出现，全空则返回空串。"""
        clauses: list[str] = []
        quote_ages = [
            int(row["data_age_seconds"])
            for row in market_data.platform_prices
            if row.get("data_age_seconds") is not None
        ]
        if quote_ages:
            clauses.append(f"当前平台报价距今 {min(quote_ages)} 至 {max(quote_ages)} 秒")
        if market_data.transaction_count_24h is not None:
            amount = (
                f"，推算成交额约 ¥{market_data.transaction_amount_24h:.2f}"
                if market_data.transaction_amount_24h is not None else ""
            )
            coverage = (
                f"近24小时共覆盖 {market_data.transaction_observed_hours} 个小时点，"
                if market_data.transaction_observed_hours else ""
            )
            clauses.append(
                f"{coverage}SteamDT 推算成交 {market_data.transaction_count_24h} 笔{amount}"
            )
        liquidity = market_data.liquidity or {}
        if liquidity.get("slippage") is not None:
            clauses.append("多档订单簿滑点已计算")
        if not clauses:
            return ""
        note = "数据口径：" + "；".join(clauses) + "。"
        if market_data.transaction_count_24h is not None:
            note += "成交数据由 SteamDT 推算，不是平台成交回执。"
        return note
