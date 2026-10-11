"""Valve 动向监控编排：采集 → 去重入库 → AI 研判 → 邮件预警。

本模块是唯一把采集层、持久层、AI 与邮件串起来的地方，上层只需调用
:func:`check_updates`。

降级契约：任何单点失败（采集源不可用、未配置 DeepSeek、SMTP 发送失败）
都必须转成返回值里的状态，不得向上抛异常打断调度线程。
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from typing import Any

import requests
from dotenv import load_dotenv

# 与 web_server 同一约定：以项目 .env 填充配置。这里用 override=False，只补缺失项，
# 避免覆盖显式设置的环境变量（例如测试用的 DATABASE_URL）。
# 背景：Windows 用户环境里可能残留过期的 DEEPSEEK_API_KEY，实测会让研判静默退化为
# 关键词规则（HTTP 401）；而 .env 里的有效 Key 不会自动进入 os.environ，需主动加载。
load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"), override=False)

logger = logging.getLogger(__name__)

DEEPSEEK_ENDPOINT = "https://api.deepseek.com/chat/completions"
DEFAULT_IMPACT_THRESHOLD = "medium"

VALID_IMPACTS = ("high", "medium", "low", "none")
_IMPACT_RANK: dict[str, int] = {"high": 3, "medium": 2, "low": 1, "none": 0}

# 命中即判为高影响：直接牵动饰品供需或交易规则
_HIGH_KEYWORDS = (
    "case", "capsule", "operation", "collection", "market", "trade", "trading",
    "economy", "price", "drop rate", "drop pool", "item", "skin", "sticker",
    "inventory", "trade hold", "trade cooldown", "escrow", "vac", "ban wave",
    "prime", "armory", "pass", "souvenir", "stattrak", "float", "pattern",
    "箱子", "胶囊", "大行动", "市场", "交易", "经济", "价格", "掉落",
)
# 命中判为中影响：影响玩法与热度，间接影响需求
_MEDIUM_KEYWORDS = (
    "weapon", "balance", "map", "gameplay", "matchmaking", "rank", "premier",
    "anti-cheat", "cheat", "overwatch", "mirage", "dust", "inferno", "ancient",
    "anubis", "nuke", "train", "vertigo", "graphics", "audio", "hitbox",
    "武器", "平衡", "地图", "排位", "反作弊",
)

_JSON_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)
# 规则降级文本的统一前缀：既是对用户的明确标注，也是后续自动升级为 AI 研判的识别标记。
_FALLBACK_MARKER = "【AI 研判不可用，本条为关键词规则判定】"
# 兼容早期版本写下的降级文本，使其在 Key 恢复后同样能被补算升级。
_FALLBACK_PREFIXES = (_FALLBACK_MARKER, "规则研判：")
# 每轮最多补算条数：Key 失效时避免对大量历史行重复发起注定失败的请求。
_REPAIR_LIMIT_PER_TICK = 3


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


def _deepseek_api_key() -> str:
    return os.environ.get("DEEPSEEK_API_KEY", "") or _read_windows_user_env("DEEPSEEK_API_KEY")


def _impact_threshold() -> str:
    configured = str(os.environ.get("VALVE_MONITOR_IMPACT_THRESHOLD", DEFAULT_IMPACT_THRESHOLD)).strip().lower()
    return configured if configured in _IMPACT_RANK else DEFAULT_IMPACT_THRESHOLD


def _content_hash(title: str, url: str) -> str:
    return hashlib.sha256(f"{title}\x1f{url}".encode("utf-8")).hexdigest()


def _flatten(text: str, *, limit: int = 4000) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit]


def _rule_based_impact(text: str) -> tuple[str, int]:
    """关键词规则判定影响级别，作为 AI 不可用时的确定性兜底。"""
    lowered = str(text or "").lower()
    high_hits = sum(1 for word in _HIGH_KEYWORDS if word in lowered)
    medium_hits = sum(1 for word in _MEDIUM_KEYWORDS if word in lowered)
    if high_hits:
        return "high", min(60 + high_hits * 8, 95)
    if medium_hits:
        return "medium", min(45 + medium_hits * 5, 75)
    return "low", 25


def _fallback_analysis(title: str, impact: str, score: int) -> str:
    """AI 不可用时给出诚实的规则说明，不编造行情结论。"""
    level_text = {"high": "高", "medium": "中", "low": "低", "none": "无"}.get(impact, impact)
    return (
        f"{_FALLBACK_MARKER}影响级别「{level_text}」（{score} 分）。"
        "未经过 AI 深度分析（未配置 DeepSeek、Key 失效或网络不可达），"
        "仅作为 V社动向提示，不构成任何买卖建议，请结合行情数据自行判断。"
    )


def _needs_ai_repair(row: dict) -> bool:
    """行是否缺少有效的 AI 研判。

    也覆盖已退化为规则文本的行：Key 恢复后由补算自动升级，不会永久停留在低质量分析。
    """
    if not row.get("impact_level"):
        return True
    analysis = str(row.get("ai_analysis") or "")
    if not analysis:
        return True
    return analysis.startswith(_FALLBACK_PREFIXES)


def _parse_ai_payload(raw: str) -> tuple[str, int, str] | None:
    """解析 AI 返回的 JSON；格式不符时返回 None 交由调用方降级。"""
    if not raw:
        return None
    cleaned = _JSON_FENCE.sub("", raw.strip())
    try:
        payload = json.loads(cleaned)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None

    impact = str(payload.get("impact_level", "")).strip().lower()
    if impact not in _IMPACT_RANK:
        return None
    try:
        score = int(float(payload.get("score")))
    except (TypeError, ValueError):
        return None
    score = max(0, min(score, 100))
    analysis = str(payload.get("analysis") or "").strip()
    if len(analysis) < 20:
        return None
    return impact, score, analysis[:2000]


def analyze_update(
    *,
    title: str,
    source: str,
    summary: str,
    published_at: str | None = None,
    session: requests.Session | None = None,
) -> tuple[str, str, int, bool]:
    """生成中文市场影响研判，返回 ``(analysis, impact_level, score, ai_used)``。

    始终返回可用结果：AI 不可用时退化为关键词规则研判，并通过 ``ai_used=False``
    让调用方把降级暴露到结果与心跳里，而不是静默产出一段看似分析的文字。
    """
    combined = f"{title} {summary}"
    rule_impact, rule_score = _rule_based_impact(combined)
    api_key = _deepseek_api_key()
    if not api_key:
        logger.warning("[ValveMonitor] DEEPSEEK_API_KEY 未配置，本条使用关键词规则研判")
        return _fallback_analysis(title, rule_impact, rule_score), rule_impact, rule_score, False

    payload = {
        "model": os.environ.get("VALVE_MONITOR_AI_MODEL", "deepseek-chat"),
        "temperature": 0.2,
        "max_tokens": 500,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "你是 CS2 饰品市场分析师，负责判断 Valve 官方动向对饰品市场的潜在影响。"
                    "只依据用户给出的动向原文研判，不得编造未提及的更新内容、价格、成交量或涨跌幅。"
                    "不得使用必涨、稳赚、100% 等确定性表述，不得给出具体买卖点位或目标价。"
                    "必须只输出一个 JSON 对象，不要输出 Markdown、代码块或多余文字，格式为："
                    '{"impact_level":"high|medium|low|none","score":0到100的整数,'
                    '"analysis":"80到200字中文分析"}。'
                    "impact_level 取值含义：high=直接牵动饰品供需或交易规则（新箱子、大行动、"
                    "交易规则变更、封禁潮、经济系统调整）；medium=影响玩法热度从而间接影响需求"
                    "（武器平衡、地图轮换、段位与匹配、反作弊）；low=界面、性能、本地化等弱相关改动；"
                    "none=与饰品市场无关。analysis 需说明：本条改了什么、可能影响哪类饰品、"
                    "影响传导方向与不确定性。"
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "title": title,
                        "source": source,
                        "published_at": published_at,
                        "content": _flatten(summary, limit=3000),
                        "keyword_rule_hint": {"impact_level": rule_impact, "score": rule_score},
                    },
                    ensure_ascii=False,
                ),
            },
        ],
    }

    client = session or requests
    try:
        response = client.post(
            DEEPSEEK_ENDPOINT,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=45,
        )
        if response.status_code in {401, 402, 429} or response.status_code >= 500:
            hint = (
                "（Key 无效或已过期，请检查 .env 中的 DEEPSEEK_API_KEY）"
                if response.status_code == 401 else ""
            )
            logger.error(
                "[ValveMonitor] DeepSeek 不可用 HTTP %s%s，本条退化为关键词规则研判",
                response.status_code, hint,
            )
            return _fallback_analysis(title, rule_impact, rule_score), rule_impact, rule_score, False
        response.raise_for_status()
        parsed = _parse_ai_payload(response.json()["choices"][0]["message"]["content"])
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
        logger.warning("[ValveMonitor] DeepSeek analysis failed: %s", exc)
        return _fallback_analysis(title, rule_impact, rule_score), rule_impact, rule_score, False

    if parsed is None:
        logger.warning("[ValveMonitor] DeepSeek returned unparsable payload; using rule fallback")
        return _fallback_analysis(title, rule_impact, rule_score), rule_impact, rule_score, False
    return parsed[2], parsed[0], parsed[1], True


def _repair_unanalyzed(
    rows: list[dict], *, session: requests.Session | None = None,
) -> tuple[int, int]:
    """补算缺少有效 AI 研判的行；候选由调用方用 ``_needs_ai_repair`` 筛好。

    返回 ``(repaired, ai_used)``，让补算里的 AI 成败同样计入汇总，避免被掩盖。
    """
    from src.db import update_valve_analysis

    repaired = 0
    ai_used = 0
    for row in rows:
        analysis, impact, score, used = analyze_update(
            title=row.get("title", ""),
            source=row.get("source", ""),
            summary=row.get("summary", ""),
            published_at=row.get("published_at"),
            session=session,
        )
        update_valve_analysis(
            int(row["id"]), ai_analysis=analysis, impact_level=impact, score=score,
        )
        repaired += 1
        ai_used += 1 if used else 0
    return repaired, ai_used


def check_updates(
    *,
    notify: bool = True,
    dry_run_email: bool = False,
    max_per_source: int = 20,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """执行一轮完整监控：采集、入库、研判、按影响阈值推送邮件。

    ``dry_run_email=True`` 时只构建邮件不发送，也不标记 ``notified``。
    """
    from src.db import (
        get_valve_updates_pending_notify,
        insert_valve_update,
        list_valve_updates,
        mark_valve_updates_notified,
        update_valve_analysis,
    )

    result: dict[str, Any] = {
        "fetched": 0, "inserted": 0, "duplicated": 0, "analyzed": 0,
        "repaired": 0, "sources": {}, "pending_notify": 0,
        "ai_used": 0, "ai_degraded": 0,
        "email_configured": False, "email_sent": False,
        "dry_run": bool(dry_run_email), "errors": [],
    }

    # ── 1. 采集 ──
    from src.api.valve_monitor import fetch_all_updates

    try:
        updates = fetch_all_updates(max_per_source=max_per_source)
    except Exception as exc:  # 采集层自身应已降级，这里再兜一层
        logger.exception("[ValveMonitor] collector raised")
        result["errors"].append(f"采集失败: {type(exc).__name__}")
        updates = []

    result["fetched"] = len(updates)
    for update in updates:
        source = getattr(update, "source", "unknown")
        result["sources"][source] = result["sources"].get(source, 0) + 1

    # ── 2. 去重入库 ──
    inserted: list[tuple[int, Any]] = []
    for update in updates:
        try:
            new_id = insert_valve_update(
                source=str(getattr(update, "source", "unknown")),
                external_id=str(getattr(update, "external_id", "")) or _content_hash(
                    str(getattr(update, "title", "")), str(getattr(update, "url", "")),
                ),
                title=str(getattr(update, "title", "") or "")[:500],
                url=str(getattr(update, "url", "") or "")[:1000],
                content_hash=_content_hash(
                    str(getattr(update, "title", "")), str(getattr(update, "url", "")),
                ),
                summary=_flatten(getattr(update, "summary", ""), limit=4000),
                published_at=getattr(update, "published_at", None),
                tags=list(getattr(update, "tags", []) or []),
            )
        except Exception:
            logger.exception("[ValveMonitor] insert failed for %s", getattr(update, "url", "?"))
            result["errors"].append("入库失败")
            continue
        if new_id is None:
            result["duplicated"] += 1
            continue
        inserted.append((new_id, update))

    result["inserted"] = len(inserted)

    # ── 3. AI 研判（新入库的逐条研判）──
    for new_id, update in inserted:
        analysis, impact, score, ai_used = analyze_update(
            title=str(getattr(update, "title", "") or ""),
            source=str(getattr(update, "source", "unknown")),
            summary=_flatten(getattr(update, "summary", ""), limit=3000),
            published_at=getattr(update, "published_at", None),
            session=session,
        )
        if ai_used:
            result["ai_used"] += 1
        else:
            result["ai_degraded"] += 1
        try:
            update_valve_analysis(
                new_id, ai_analysis=analysis, impact_level=impact, score=score,
            )
            result["analyzed"] += 1
        except Exception:
            logger.exception("[ValveMonitor] failed to persist analysis for id=%s", new_id)
            result["errors"].append("研判写回失败")

    # ── 3b. 补算历史遗留未研判行 ──
    try:
        stale = [
            row for row in list_valve_updates(limit=200) if _needs_ai_repair(row)
        ][:_REPAIR_LIMIT_PER_TICK]
        if stale:
            repaired, repair_ai_used = _repair_unanalyzed(stale, session=session)
            result["repaired"] = repaired
            result["ai_used"] += repair_ai_used
            result["ai_degraded"] += repaired - repair_ai_used
    except Exception:
        logger.exception("[ValveMonitor] repair pass failed")

    # ── 4. 邮件推送 ──
    if not notify:
        return result

    from src.services.email_service import is_email_configured, send_valve_report

    try:
        result["email_configured"] = bool(is_email_configured())
    except Exception:
        logger.exception("[ValveMonitor] is_email_configured raised")
        result["email_configured"] = False

    threshold = _impact_threshold()
    pending = get_valve_updates_pending_notify(min_impact=threshold)
    result["pending_notify"] = len(pending)
    result["threshold"] = threshold

    if not pending:
        return result
    if not result["email_configured"] and not dry_run_email:
        logger.info("[ValveMonitor] %d pending updates but SMTP is not configured", len(pending))
        result["errors"].append("SMTP 未配置，跳过推送")
        return result

    try:
        sent = bool(send_valve_report(pending, dry_run=dry_run_email))
    except Exception:
        logger.exception("[ValveMonitor] send_valve_report raised")
        result["errors"].append("邮件发送异常")
        return result

    result["email_sent"] = sent
    if sent and not dry_run_email:
        try:
            mark_valve_updates_notified([int(row["id"]) for row in pending])
        except Exception:
            logger.exception("[ValveMonitor] failed to mark updates as notified")
            result["errors"].append("推送标记失败")
    return result
