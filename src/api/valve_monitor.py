"""CS2 / Valve 官方动向采集层（无状态，仅标准库 + requests）。

数据源（每个源独立 try/except，单源失败不影响其他源）：
1. ``steam_news`` — Steam 官方 News API ``ISteamNews/GetNewsForApp/v2``（appid=730，无 Key）
   主干数据源；**只保留 Valve 官方公告**（feedname=steam_community_announcements），
   第三方转载文章（GamingOnLinux / PlayGround.ru 等）一律过滤；
   ``contents`` 是 BBCode/HTML，会被清洗成纯文本；``gid`` 直接作为外部 ID。
2. ``cs_blog``    — CS2 官方博客 https://www.counter-strike.net/news （HTML 解析）
   站点是 React SPA，若 HTML 里没有 ``newsentry`` 链接则回退到它自身使用的
   Steam 社区 partner events JSON 接口；两者都拿不到数据时返回空列表 + logger.warning，
   绝不抛异常（优雅降级）。
3. ``reddit``     — Reddit Atom RSS（r/GlobalOffensive，优先于 r/cs2）。网络不可达时降级为空列表。

工程约束：
- 只允许标准库 + ``requests``；不 import ``src.db`` / ``src.services``（采集层无状态、无持久化）。
- 源内请求间隔 >= 2s；超时 20s；失败最多重试 3 次，指数退避；携带合规 User-Agent。
- 源整体失败后进入阶梯冷却（15 分钟 → 1 小时 → 上限 6 小时，任一请求成功即清零）：
  既避免对不可达域名每轮重复耗尽超时，也不会因一次偶发超时让主干源长时间静默。

编排层契约（签名不可改动）::

    @dataclass
    class ValveUpdate:
        source: str          # 'steam_news' | 'cs_blog' | 'reddit'
        external_id: str     # 稳定唯一键，用于跨轮去重
        title: str
        url: str
        summary: str         # 纯文本，已去 HTML/BBCode 标签，<=1000 字符
        published_at: str | None   # ISO8601 UTC，如 '2026-02-14T03:00:00Z'
        tags: list[str]      # 关键词标签，如 ['update','economy','case']

    def fetch_all_updates(max_per_source: int = 20) -> list[ValveUpdate]

手动验证::

    .venv\\Scripts\\python.exe -m src.api.valve_monitor
    .venv\\Scripts\\python.exe -m src.api.valve_monitor --max-per-source 5 --json
    .venv\\Scripts\\python.exe -m src.api.valve_monitor --selftest   # 离线解析自检
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

import requests

logger = logging.getLogger("src.api.valve_monitor")

# --------------------------------------------------------------------------------------
# 常量
# --------------------------------------------------------------------------------------

CS2_APP_ID = 730
STEAM_NEWS_API = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"
# CS2 官网是 React SPA，这个 JSON 接口就是 SPA 自己调用的官方公告源（无 Key）。
CS_BLOG_URL = "https://www.counter-strike.net/news"
CS_BLOG_EVENTS_API = (
    "https://steamcommunity.com/events/ajaxgetpartnereventspageable/"
    "?clanid=0&appid=730&offset=0&count={count}&l=english"
)
REDDIT_RSS_URL = "https://www.reddit.com/r/GlobalOffensive/new/.rss"
REDDIT_RSS_FALLBACK_URL = "https://www.reddit.com/r/cs2/new/.rss"

REQUEST_TIMEOUT_SECONDS = 10
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = 2.0
MIN_REQUEST_INTERVAL_SECONDS = 2.0
SUMMARY_MAX_LENGTH = 1000
MAX_PER_SOURCE_DEFAULT = 20
# Steam News 里混有大量第三方转载文章（GamingOnLinux / PlayGround.ru 等），20 条窗口会被
# 它们挤占，因此取更宽的窗口扫描后只保留官方公告（feedname=steam_community_announcements）。
STEAM_NEWS_SCAN_COUNT = 100
# 源失败冷却阶梯（秒）：首次失败只短暂退避，反复失败才长时间静默。
# 目的有两个：不可达域名（本机 steamcommunity.com / reddit 均连续超时）不会每轮耗尽超时；
# 而主干源（api.steampowered.com 实测偶发 ReadTimeout）一次失败也不会让它沉默数小时。
# 上限用环境变量覆盖，设为 0 可完全关闭冷却。
SOURCE_COOLDOWN_STEPS = (300.0, 900.0, 1800.0)  # 5 -> 15 -> 30 分钟 -> 上限
SOURCE_FAILURE_COOLDOWN_MAX_SECONDS = float(
    os.environ.get("VALVE_MONITOR_SOURCE_COOLDOWN_SECONDS", 1800)
)

USER_AGENT = (
    "youpin-cs2-analyzer-valve-monitor/0.1 "
    "(local research bot; CS2 market monitoring; +https://www.counter-strike.net/news)"
)
REQUEST_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json, text/html, application/atom+xml, application/xml;q=0.9, */*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

# 关键词标签：命中即打标，供 AI 研判层做市场影响分类。
TAG_KEYWORDS: dict[str, tuple[str, ...]] = {
    "update": ("update", "patch", "hotfix", "changelog", "release note", "build"),
    "economy": (
        "economy", "market", "price", "trade", "tradable", "trade lock", "tradeup",
        "supply", "demand", "value",
    ),
    "case": ("case", "container", "capsule", "armory", "souvenir package"),
    "operation": ("operation", "battle pass", "pass"),
    "item": ("skin", "glove", "knife", "sticker", "charm", "music kit", "agent", "finish"),
    "balance": ("balance", "nerf", "buff", "recoil", "damage", "accuracy", "reload", "weapon"),
    "map": (
        "map", "dust", "mirage", "inferno", "nuke", "ancient", "anubis", "overpass",
        "train", "vertigo", "rush", "pool day",
    ),
    "anticheat": ("vac", "anti-cheat", "anticheat", "cheat", "ban wave", "trust factor", "overwatch"),
    "esports": ("major", "tournament", "esl", "blast", "iem", "pick'em", "prizepool", "prize pool", "pro"),
    "release": ("release", "launch", "beta", "premiere", "premier", "season"),
    "cs2": ("cs2", "counter-strike", "counter strike", "csgo", "cs:go"),
}

# 诊断用：最近一次各源状态（仅进程内，供 __main__ 打印，不落盘）。
_LAST_SOURCE_STATUS: dict[str, str] = {}
_LAST_REQUEST_AT: dict[str, float] = {}
# 源级失败冷却（仅进程内）：避免对不可达域名每轮重复耗尽超时。
_SOURCE_DOWN_UNTIL: dict[str, float] = {}
# 源连续失败次数：用于阶梯冷却；任一请求成功即清零。
_SOURCE_FAILURE_COUNT: dict[str, int] = {}
_SESSION: requests.Session | None = None


# --------------------------------------------------------------------------------------
# 契约数据结构
# --------------------------------------------------------------------------------------


@dataclass
class ValveUpdate:
    """单条 Valve / CS2 动向（跨轮去重键为 ``external_id``）。"""

    source: str
    external_id: str
    title: str
    url: str
    summary: str = ""
    published_at: str | None = None
    tags: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------------------
# 基础工具：HTTP / 限速 / 清洗 / 打标
# --------------------------------------------------------------------------------------


def _session() -> requests.Session:
    global _SESSION
    if _SESSION is None:
        session = requests.Session()
        session.headers.update(REQUEST_HEADERS)
        _SESSION = session
    return _SESSION


def _throttle(source: str) -> None:
    """保证同一数据源内两次请求间隔 >= MIN_REQUEST_INTERVAL_SECONDS。"""
    last = _LAST_REQUEST_AT.get(source)
    if last is not None:
        wait = MIN_REQUEST_INTERVAL_SECONDS - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
    _LAST_REQUEST_AT[source] = time.monotonic()


def _reset_session() -> None:
    """丢弃共享 Session：半死的 keep-alive 连接会让后续请求一直超时。"""
    global _SESSION
    session, _SESSION = _SESSION, None
    if session is not None:
        try:
            session.close()
        except Exception:  # noqa: BLE001 - 关闭失败不能影响重试
            pass


def _source_cooldown_remaining(source: str) -> int:
    """源剩余冷却秒数；0 表示可用。"""
    until = _SOURCE_DOWN_UNTIL.get(source)
    if until is None:
        return 0
    remaining = int(until - time.monotonic())
    if remaining <= 0:
        _SOURCE_DOWN_UNTIL.pop(source, None)
        return 0
    return remaining


def _mark_source_down(source: str) -> None:
    """记录源整体失败并按阶梯进入冷却：首次短暂退避，反复失败才长时间静默。"""
    max_seconds = SOURCE_FAILURE_COOLDOWN_MAX_SECONDS
    if max_seconds <= 0:
        return
    count = _SOURCE_FAILURE_COUNT.get(source, 0) + 1
    _SOURCE_FAILURE_COUNT[source] = count
    ladder = (*SOURCE_COOLDOWN_STEPS, max_seconds)
    delay = min(ladder[min(count, len(ladder)) - 1], max_seconds)
    _SOURCE_DOWN_UNTIL[source] = time.monotonic() + delay
    logger.warning("%s: 连续失败 %d 次，进入冷却 %d 分钟", source, count, int(delay // 60))


def _mark_source_ok(source: str) -> None:
    """源请求成功时清零失败计数与冷却，避免一次偶发失败长期抬高冷却。"""
    _SOURCE_FAILURE_COUNT.pop(source, None)
    _SOURCE_DOWN_UNTIL.pop(source, None)


def _http_get(source: str, url: str, *, params: dict[str, Any] | None = None,
              retries: int = MAX_RETRIES) -> requests.Response:
    """带限速 + 指数退避重试的 GET；全部失败时抛异常（由调用方决定是否降级）。

    源在失败冷却期内时立即抛异常，不再占用超时与退避时间。
    """
    remaining = _source_cooldown_remaining(source)
    if remaining:
        raise RuntimeError(
            f"{source} 处于失败冷却期（剩 {remaining // 60} 分钟），跳过请求"
        )
    last_error: Exception | None = None
    for attempt in range(1, max(1, retries) + 1):
        _throttle(source)
        try:
            response = _session().get(url, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
            if response.status_code >= 400:
                raise requests.HTTPError(f"HTTP {response.status_code}")
            _mark_source_ok(source)
            return response
        except Exception as exc:  # noqa: BLE001 - 网络层任何异常都走退避重试
            last_error = exc
            # 长连接被中间设备回收后，同一 Session 会持续超时：失败即换新连接。
            _reset_session()
            logger.warning(
                "%s: 第 %d/%d 次请求失败 (%s: %s) -> %s",
                source, attempt, retries, type(exc).__name__, exc, url,
            )
            if attempt < retries:
                time.sleep(RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1)))
    _mark_source_down(source)
    raise RuntimeError(f"{source} 请求失败({url}): {type(last_error).__name__}: {last_error}")


_BBCODE_LINK_RE = re.compile(r"\[url=(?P<href>[^\]]+)\](?P<text>.*?)\[/url\]", re.I | re.S)
_BBCODE_DROP_RE = re.compile(
    r"\[/?(?:b|i|u|s|strike|list|olist|h1|h2|h3|h4|p|hr|center|quote|spoiler|noparse|"
    r"table|tr|td|th|img|video|previewyoutube|code|url)\b[^\]]*\]",
    re.I,
)
_BBCODE_BULLET_RE = re.compile(r"\[\*\]", re.I)
_ANY_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")


def _strip_markup(text: str) -> str:
    """把 BBCode / HTML（Steam 新闻正文常见）清洗成纯文本。"""
    if not text:
        return ""
    cleaned = str(text)
    cleaned = _BBCODE_LINK_RE.sub(lambda m: m.group("text").strip(), cleaned)
    cleaned = re.sub(r"\[img\][^\[]*\[/img\]", " ", cleaned, flags=re.I | re.S)
    cleaned = _BBCODE_BULLET_RE.sub("\n- ", cleaned)
    cleaned = _BBCODE_DROP_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\[[^\]]{0,80}\]", " ", cleaned)  # 兜底：清掉剩余未配对方括号标签
    # Reddit RSS 的 content 是「转义后的 HTML」，需要 unescape -> 去标签 至少两轮才能洗净。
    for _ in range(2):
        cleaned = html.unescape(cleaned)
        cleaned = _ANY_TAG_RE.sub(" ", cleaned)
    # Steam News 的 contents 用反斜杠分隔改动条目（实测 '...September 29th.\Fixed a bug...'），
    # 相邻条目又常直接首尾拼接、没有任何分隔符（实测 'kitsReduced'），这里统一补回句子分隔，
    # 否则邮件正文与 AI 输入都会出现残留反斜杠或单词粘连。
    cleaned = cleaned.replace("\\", " ")
    cleaned = re.sub(r"\.(?=[A-Z])", ". ", cleaned)
    cleaned = re.sub(r"(?<=[a-z0-9\)])(?=[A-Z][a-z])", ". ", cleaned)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _WS_RE.sub(" ", cleaned.replace("\n", " \n "))
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = _MULTI_BLANK_RE.sub("\n\n", cleaned)
    cleaned = cleaned.strip()
    if len(cleaned) > SUMMARY_MAX_LENGTH:
        cleaned = cleaned[: SUMMARY_MAX_LENGTH - 1].rstrip() + "…"
    return cleaned


_TAG_PATTERNS: dict[str, re.Pattern[str]] = {
    tag: re.compile(
        r"\b(?:" + "|".join(re.escape(kw) for kw in keywords) + r")(?:s|es|ed|ing)?\b",
        re.I,
    )
    for tag, keywords in TAG_KEYWORDS.items()
}


def _extract_tags(*texts: str | None) -> list[str]:
    """按关键词抽取标签（顺序稳定，便于跨轮比较）。"""
    haystack = " ".join(t for t in texts if t)
    if not haystack.strip():
        return []
    haystack = haystack.lower()
    return [tag for tag, pattern in _TAG_PATTERNS.items() if pattern.search(haystack)]


def _to_iso_utc(value: Any) -> str | None:
    """Unix 秒时间戳 / ISO 字符串 -> 'YYYY-MM-DDTHH:MM:SSZ'。"""
    if value in (None, "", 0):
        return None
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
            moment = datetime.fromtimestamp(int(value), tz=timezone.utc)
        else:
            raw = str(value).strip()
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            moment = datetime.fromisoformat(raw)
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            moment = moment.astimezone(timezone.utc)
    except Exception as exc:  # noqa: BLE001 - 时间格式异常不应影响采集
        logger.warning("时间戳解析失败 (%r): %s", value, exc)
        return None
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _dedupe_and_sort(updates: Iterable[ValveUpdate]) -> list[ValveUpdate]:
    """按 external_id 去重（保留首见），按发布时间倒序（无时间的排最后）。"""
    seen: set[str] = set()
    unique: list[ValveUpdate] = []
    for update in updates:
        if not update.external_id or update.external_id in seen:
            continue
        seen.add(update.external_id)
        unique.append(update)
    unique.sort(key=lambda u: u.published_at or "", reverse=True)
    return unique


# --------------------------------------------------------------------------------------
# 数据源 1：Steam 官方 News API（主干）
# --------------------------------------------------------------------------------------


def _parse_steam_news_payload(payload: dict[str, Any], limit: int) -> list[ValveUpdate]:
    appnews = (payload or {}).get("appnews") or {}
    items = appnews.get("newsitems") or []
    updates: list[ValveUpdate] = []
    for item in items[: max(0, limit)]:
        gid = str(item.get("gid") or "").strip()
        title = _strip_markup(str(item.get("title") or "")).strip()
        if not gid or not title:
            continue
        summary = _strip_markup(str(item.get("contents") or ""))
        feedlabel = str(item.get("feedlabel") or "")
        feedname = str(item.get("feedname") or "")
        is_official = (
            feedname == "steam_community_announcements"
            or feedlabel == "Community Announcements"
            or item.get("feed_type") == 1
        )
        tags = _extract_tags(title, summary)
        if is_official:
            tags = ["official", *[t for t in tags if t != "official"]]
        updates.append(
            ValveUpdate(
                source="steam_news",
                external_id=f"steam_news:{gid}",
                title=title,
                url=str(item.get("url") or f"https://store.steampowered.com/news/app/730/view/{gid}"),
                summary=summary,
                published_at=_to_iso_utc(item.get("date")),
                tags=tags,
            )
        )
    return updates


def _fetch_steam_news(max_per_source: int) -> list[ValveUpdate]:
    """只返回 Valve 官方公告，过滤第三方转载文章。

    实测该接口 20 条里混有 GamingOnLinux / PlayGround.ru 等转载（甚至与研究生的作弊者
    追踪论文这类与饰品市场无关的软文），而官方公告在窄窗口里会被挤占，因此取更宽的窗口
    扫描后再按 ``official`` 标签筛选。
    """
    limit = max(1, int(max_per_source))
    scan_count = min(max(STEAM_NEWS_SCAN_COUNT, limit), 100)
    params = {
        "appid": CS2_APP_ID,
        "count": scan_count,
        "maxlength": SUMMARY_MAX_LENGTH,
        "format": "json",
    }
    response = _http_get("steam_news", STEAM_NEWS_API, params=params)
    payload = response.json()
    scanned = _parse_steam_news_payload(payload, scan_count)
    official = [item for item in scanned if "official" in item.tags]
    updates = official[:limit]
    _LAST_SOURCE_STATUS["steam_news"] = (
        f"可用({len(updates)} 条官方 / 窗口 {len(scanned)} 条)"
    )
    logger.info(
        "steam_news: 官方公告 %d 条（窗口扫描 %d 条，过滤第三方转载 %d 条）",
        len(updates), len(scanned), len(scanned) - len(official),
    )
    return updates


# --------------------------------------------------------------------------------------
# 数据源 2：CS2 官方博客（HTML，优雅降级）
# --------------------------------------------------------------------------------------

_ANCHOR_RE = re.compile(
    r"<a\b[^>]*href=[\"'](?P<href>[^\"']*newsentry[^\"']*)[\"'][^>]*>(?P<text>.*?)</a>",
    re.I | re.S,
)
_NEWSENTRY_ID_RE = re.compile(r"newsentry2?/(\d+)", re.I)


def _parse_cs_blog_html(text: str, limit: int) -> list[ValveUpdate]:
    """从 https://www.counter-strike.net/news 的 HTML 里解析 newsentry 链接。"""
    updates: list[ValveUpdate] = []
    seen: set[str] = set()
    for match in _ANCHOR_RE.finditer(text or ""):
        href = match.group("href")
        id_match = _NEWSENTRY_ID_RE.search(href)
        if not id_match:
            continue
        entry_id = id_match.group(1)
        if entry_id in seen:
            continue
        title = _strip_markup(match.group("text")).strip()
        if not title or len(title) < 4:
            continue
        seen.add(entry_id)
        url = href if href.startswith("http") else f"https://www.counter-strike.net{href}"
        updates.append(
            ValveUpdate(
                source="cs_blog",
                external_id=f"cs_blog:{entry_id}",
                title=title,
                url=url,
                summary="",
                published_at=None,
                tags=_extract_tags(title),
            )
        )
        if len(updates) >= max(0, limit):
            break
    return updates


def _parse_cs_blog_events_payload(payload: dict[str, Any], limit: int) -> list[ValveUpdate]:
    """解析 Steam 社区 partner events JSON（CS2 官网 SPA 自身使用的公告接口）。"""
    events = (payload or {}).get("events") or (payload or {}).get("results") or []
    updates: list[ValveUpdate] = []
    for event in events[: max(0, limit)]:
        if not isinstance(event, dict):
            continue
        body = event.get("announcement_body")
        if not isinstance(body, dict):
            body = event if isinstance(event, dict) else {}
        gid = str(event.get("gid") or body.get("gid") or event.get("event_gid") or "").strip()
        title = _strip_markup(
            str(body.get("headline") or event.get("event_name") or "")
        ).strip()
        if not gid or not title:
            continue
        summary = _strip_markup(str(body.get("body") or event.get("event_summary") or ""))
        timestamp = (
            event.get("rtime32_start_time")
            or body.get("posttime")
            or body.get("updatetime")
            or event.get("rtime32_end_time")
        )
        tags = _extract_tags(title, summary)
        if "official" not in tags:
            tags.insert(0, "official")
        updates.append(
            ValveUpdate(
                source="cs_blog",
                external_id=f"cs_blog:{gid}",
                title=title,
                url=f"https://www.counter-strike.net/newsentry/{gid}",
                summary=summary,
                published_at=_to_iso_utc(timestamp),
                tags=tags,
            )
        )
    return updates


def _fetch_cs_blog(max_per_source: int) -> list[ValveUpdate]:
    """HTML 优先，失败回退 SPA 官方 JSON；两条路都不通时返回空列表（降级）。"""
    try:
        response = _http_get("cs_blog", CS_BLOG_URL)
        updates = _parse_cs_blog_html(response.text, max_per_source)
        if updates:
            _LAST_SOURCE_STATUS["cs_blog"] = f"可用({len(updates)} 条, HTML 解析)"
            logger.info("cs_blog: 抓取 %d 条(HTML)", len(updates))
            return updates
        logger.warning(
            "cs_blog: HTML 中未找到 newsentry 链接（页面为 React SPA 空壳），回退官方 JSON 接口",
        )
    except Exception as exc:  # noqa: BLE001 - 优雅降级
        logger.warning("cs_blog: HTML 抓取/解析失败 -> 回退官方 JSON 接口 (%s: %s)", type(exc).__name__, exc)

    try:
        url = CS_BLOG_EVENTS_API.format(count=max(1, min(int(max_per_source), 100)))
        # 回退接口只试 1 次，避免上游不可达时拖长整轮耗时。
        response = _http_get("cs_blog", url, retries=1)
        updates = _parse_cs_blog_events_payload(response.json(), max_per_source)
        if updates:
            _LAST_SOURCE_STATUS["cs_blog"] = f"可用({len(updates)} 条, 官方 JSON 接口)"
            logger.info("cs_blog: 抓取 %d 条(JSON)", len(updates))
            return updates
        _LAST_SOURCE_STATUS["cs_blog"] = "已降级(0 条, 接口无有效条目)"
        logger.warning("cs_blog: 官方 JSON 接口返回 0 条有效公告，已降级为空列表")
    except Exception as exc:  # noqa: BLE001 - 优雅降级，绝不抛异常
        _LAST_SOURCE_STATUS["cs_blog"] = f"已降级(0 条, {type(exc).__name__})"
        logger.warning("cs_blog: 官方 JSON 接口不可用，已降级为空列表 (%s: %s)", type(exc).__name__, exc)
    return []


# --------------------------------------------------------------------------------------
# 数据源 3：Reddit Atom RSS（无 JSON API 依赖）
# --------------------------------------------------------------------------------------


def _atom_localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _parse_reddit_atom(xml_text: str, limit: int) -> list[ValveUpdate]:
    """解析 Reddit Atom feed（命名空间可选，字段全部按需读取）。"""
    if not xml_text or not xml_text.strip():
        return []
    root = ET.fromstring(xml_text)
    updates: list[ValveUpdate] = []
    for entry in root.iter():
        if _atom_localname(entry.tag) != "entry":
            continue
        entry_id = ""
        title = ""
        link = ""
        summary_html = ""
        published_raw = ""
        for child in entry:
            name = _atom_localname(child.tag)
            if name == "id":
                entry_id = (child.text or "").strip()
            elif name == "title":
                title = _strip_markup(child.text or "").strip()
            elif name == "link":
                link = child.attrib.get("href") or (child.text or "").strip()
            elif name == "content":
                summary_html = child.text or ""
            elif name == "published":
                published_raw = (child.text or "").strip()
            elif name == "updated" and not published_raw:
                published_raw = (child.text or "").strip()
        if not entry_id:
            entry_id = link
        if not entry_id or not title:
            continue
        updates.append(
            ValveUpdate(
                source="reddit",
                external_id=f"reddit:{entry_id}",
                title=title,
                url=link,
                summary=_strip_markup(summary_html),
                published_at=_to_iso_utc(published_raw),
                tags=_extract_tags(title, summary_html),
            )
        )
        if len(updates) >= max(0, limit):
            break
    return updates


def _fetch_reddit(max_per_source: int) -> list[ValveUpdate]:
    for url in (REDDIT_RSS_URL, REDDIT_RSS_FALLBACK_URL):
        try:
            response = _http_get("reddit", url)
            updates = _parse_reddit_atom(response.text, max_per_source)
            if updates:
                _LAST_SOURCE_STATUS["reddit"] = f"可用({len(updates)} 条, {url.rsplit('/', 3)[-2]})"
                logger.info("reddit: 抓取 %d 条 (%s)", len(updates), url)
                return updates
            logger.warning("reddit: %s 返回 0 条有效条目，尝试备用板块", url)
        except Exception as exc:  # noqa: BLE001 - 单源失败不影响其他源
            logger.warning("reddit: %s 不可用 (%s: %s)", url, type(exc).__name__, exc)
    _LAST_SOURCE_STATUS["reddit"] = "不可用(0 条, 网络不可达/解析失败)"
    logger.warning("reddit: 所有 RSS 地址均不可用，已降级为空列表")
    return []


# --------------------------------------------------------------------------------------
# 聚合入口（编排层契约）
# --------------------------------------------------------------------------------------


def fetch_all_updates(max_per_source: int = MAX_PER_SOURCE_DEFAULT) -> list[ValveUpdate]:
    """采集全部数据源，按 external_id 去重、按发布时间倒序返回。

    任一数据源失败都被隔离：只记日志并把该源置空，绝不抛出异常影响其他源。
    """
    try:
        limit = max(1, int(max_per_source))
    except (TypeError, ValueError):
        limit = MAX_PER_SOURCE_DEFAULT

    collectors = (
        ("steam_news", _fetch_steam_news),
        ("cs_blog", _fetch_cs_blog),
        ("reddit", _fetch_reddit),
    )
    collected: list[ValveUpdate] = []
    for name, collector in collectors:
        try:
            collected.extend(collector(limit))
        except Exception as exc:  # noqa: BLE001 - 最后一道隔离
            _LAST_SOURCE_STATUS[name] = f"不可用(0 条, {type(exc).__name__})"
            logger.warning("%s: 采集失败已跳过 (%s: %s)", name, type(exc).__name__, exc)
    result = _dedupe_and_sort(collected)
    logger.info("fetch_all_updates 汇总: %d 条 (max_per_source=%d)", len(result), limit)
    return result


# --------------------------------------------------------------------------------------
# 离线自检（网络不可用时验证清洗/解析逻辑）
# --------------------------------------------------------------------------------------

_SELFTEST_BBCODE = (
    "[b]Counter-Strike 2 Update[/b]\n[list]\n[*] Added a new case: Gallery Case\n"
    "[*] Adjusted AUG reload time\n[/list]\n[url=https://example.com]More info[/url] "
    "<b>VAC</b> &amp; trade lock changes."
)

_SELFTEST_ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>r/GlobalOffensive</title>
  <entry>
    <id>t3_selftest1</id>
    <title>New operation drops &amp; the case market reacts</title>
    <link href="https://www.reddit.com/r/GlobalOffensive/comments/selftest1/x/"/>
    <published>2026-02-14T03:00:00+00:00</published>
    <updated>2026-02-14T03:05:00+00:00</updated>
    <content type="html">&lt;p&gt;A new &lt;b&gt;case&lt;/b&gt; and sticker capsule arrived.&lt;/p&gt;</content>
  </entry>
  <entry>
    <id>t3_selftest2</id>
    <title>VAC ban wave hits matchmaking</title>
    <link href="https://www.reddit.com/r/GlobalOffensive/comments/selftest2/y/"/>
    <updated>2026-02-13T10:00:00Z</updated>
    <content type="html">Nothing about skins here.</content>
  </entry>
</feed>
"""


def _run_selftest() -> int:
    """离线校验 BBCode/HTML 清洗、标签抽取、Atom 解析与去重排序。"""
    failures: list[str] = []
    cleaned = _strip_markup(_SELFTEST_BBCODE)
    print("[selftest] cleaned summary:")
    print("   ", cleaned)
    for token in ("[b]", "[/list]", "<b>", "[url=", "&amp;"):
        if token in cleaned:
            failures.append(f"清洗后仍残留标记 {token!r}")
    for token in ("Counter-Strike 2 Update", "Gallery Case", "More info", "VAC", "trade lock"):
        if token not in cleaned:
            failures.append(f"清洗后丢失正文片段 {token!r}")
    if len(cleaned) > SUMMARY_MAX_LENGTH:
        failures.append("清洗结果超过 1000 字符")

    tags = _extract_tags(cleaned)
    print("[selftest] tags:", tags)
    for expected in ("update", "case", "balance", "anticheat", "economy", "cs2"):
        if expected not in tags:
            failures.append(f"标签抽取缺少 {expected!r}")

    reddit_items = _parse_reddit_atom(_SELFTEST_ATOM, 10)
    print("[selftest] reddit atom parsed:", len(reddit_items), "条")
    for item in reddit_items:
        print("   ", item.external_id, "|", item.published_at, "|", item.tags, "|", item.title[:50])
        if item.source != "reddit" or not item.summary or item.published_at is None:
            failures.append(f"reddit 解析字段缺失: {item}")

    steam_payload = {
        "appnews": {
            "appid": 730,
            "newsitems": [
                {
                    "gid": "1",
                    "title": "Counter-Strike 2 Update",
                    "url": "https://example.com/1",
                    "contents": _SELFTEST_BBCODE,
                    "feedlabel": "Community Announcements",
                    "feedname": "steam_community_announcements",
                    "feed_type": 1,
                    "date": 1770528000,
                },
                {
                    "gid": "1",
                    "title": "Counter-Strike 2 Update",
                    "url": "https://example.com/1",
                    "contents": "dup",
                    "feedlabel": "Community Announcements",
                    "feedname": "steam_community_announcements",
                    "feed_type": 1,
                    "date": 1770528000,
                },
            ],
        }
    }
    steam_items = _parse_steam_news_payload(steam_payload, 10)
    print("[selftest] steam payload parsed:", len(steam_items), "条 (含 1 条重复)")
    if len(steam_items) != 2:
        failures.append("steam 解析条目数异常")
    if steam_items and steam_items[0].published_at != "2026-02-08T05:20:00Z":
        failures.append(f"steam 时间戳换算异常: {steam_items[0].published_at}")
    if steam_items and steam_items[0].tags[:1] != ["official"]:
        failures.append(f"官方公告未打 official 标签: {steam_items[0].tags}")

    merged = _dedupe_and_sort(steam_items + reddit_items)
    print("[selftest] dedupe+sort:", len(merged), "条, published_at 顺序:",
          [u.published_at for u in merged])
    if len(merged) != 3:
        failures.append(f"去重结果异常: {len(merged)} != 3")
    if [u.published_at for u in merged] != sorted(
        [u.published_at for u in merged], reverse=True
    ):
        failures.append("排序未按发布时间倒序")

    if failures:
        print("[selftest] FAILED:")
        for failure in failures:
            print("   -", failure)
        return 1
    print("[selftest] PASSED: 清洗/标签/Atom 解析/换算/去重排序 全部通过")
    return 0


# --------------------------------------------------------------------------------------
# __main__ 手动验证入口
# --------------------------------------------------------------------------------------


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Valve/CS2 动向采集层手动验证")
    parser.add_argument("--max-per-source", type=int, default=MAX_PER_SOURCE_DEFAULT)
    parser.add_argument("--json", action="store_true", help="以 JSON 打印全部条目")
    parser.add_argument("--selftest", action="store_true", help="离线解析自检（不发网络请求）")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    if args.selftest:
        return _run_selftest()

    started = time.monotonic()
    updates = fetch_all_updates(args.max_per_source)
    elapsed = time.monotonic() - started

    print("\n===== Valve/CS2 动向采集结果 =====")
    for source in ("steam_news", "cs_blog", "reddit"):
        count = sum(1 for u in updates if u.source == source)
        status = _LAST_SOURCE_STATUS.get(source, "未执行")
        print(f"[{source}] 返回 {count} 条 | 源状态: {status}")
    print(f"[total] {len(updates)} 条（已跨源去重 + 按发布时间倒序）| 用时 {elapsed:.1f}s")
    if updates:
        print("\n----- 最新 5 条 -----")
        for update in updates[:5]:
            print(f"- [{update.source}] {update.published_at} | {update.title[:90]}")
            print(f"    url={update.url}")
            print(f"    tags={update.tags}")
            print(f"    summary={update.summary[:200]!r}")
    if args.json:
        print("\n----- JSON -----")
        print(json.dumps([asdict(u) for u in updates], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
