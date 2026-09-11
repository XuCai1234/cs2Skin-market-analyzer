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

logger = logging.getLogger(__name__)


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


def _clean_report_content(content: str) -> str:
    """移除 Markdown 和列表前缀，保持报告像自然的短评。"""
    paragraphs = []
    for raw_line in content.splitlines():
        line = re.sub(r"^(?:#{1,6}|[-*•]+|\d+[.、])\s*", "", raw_line.strip())
        if line:
            paragraphs.append(line)
    cleaned = "\n\n".join(paragraphs).strip()
    if len(cleaned) <= 160:
        return cleaned
    cutoff = cleaned.rfind("。", 0, 161)
    return cleaned[:cutoff + 1] if cutoff > 40 else cleaned[:160].rstrip("，、；：") + "。"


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

    def analyze(self, market_data: MarketData, metrics: dict[str, Any]) -> AIReport:
        """生成解释性报告；服务不可用时返回状态而不抛出异常。"""
        if not self._api_key:
            return AIReport(status="unavailable", content=None, error="未配置 DEEPSEEK_API_KEY")

        payload = {
            "model": self._model,
            "temperature": 0.3,
            "max_tokens": 220,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "你是 CS2 饰品市场分析师，只用中文解释提供的数据。"
                        "不得自行计算、猜测缺失值或伪造成交量。"
                        "不得使用必涨、稳赚、100%上涨等确定性表述。"
                        "传入指标只供你在内部判断，绝不能在输出中解释或复述。"
                        "写80至160字、两段自然短评：第一段只说整体判断和操作倾向，"
                        "第二段只说一条必要的风险提醒。"
                        "禁止出现价格、价位、涨跌、挂单、供需、成交、在售、成交量、"
                        "评分、均线、波动率、流动性、数据缺失及任何数字。"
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
            content = _clean_report_content(body["choices"][0]["message"]["content"])
            if not content:
                raise ValueError("AI 返回为空")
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
            "metrics": metrics,
            "data_sources": market_data.data_sources,
        }
        return (
            "以下是 Python 已计算的市场数据。null 表示数据不足，不可补全或推断。\n"
            f"{json.dumps(context, ensure_ascii=False)}\n\n"
            "请严格遵守系统规定。指标仅用于内部判断，不得在报告中提及或解释。"
        )
