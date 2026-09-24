"""使用 Steam 市场公开搜索将本地化名称解析为 market_hash_name。"""
from __future__ import annotations

from dataclasses import dataclass
from html import unescape
import json
from functools import lru_cache
from pathlib import Path
import re
from typing import Any, TypeAlias
import unicodedata
from urllib.parse import unquote

import requests

RequestTimeout: TypeAlias = float | tuple[float, float]


@dataclass(frozen=True)
class ResolvedItem:
    name: str
    market_hash_name: str


class SteamMarketNameResolver:
    """非鉴权 Steam 市场搜索；只用于名称解析，不参与价格分析。"""

    ENDPOINT = "https://steamcommunity.com/market/search/render/"

    def __init__(
        self,
        session: requests.Session | None = None,
        timeout: RequestTimeout = 12,
    ) -> None:
        self._session = session or requests.Session()
        self._timeout = timeout

    def search(self, keyword: str, limit: int = 10) -> list[ResolvedItem]:
        response = self._session.get(
            self.ENDPOINT,
            params={
                "query": keyword,
                "start": 0,
                "count": max(1, min(limit, 20)),
                "search_descriptions": 0,
                "sort_column": "popular",
                "sort_dir": "desc",
                "appid": 730,
                "norender": 1,
                "l": "schinese",
            },
            timeout=self._timeout,
        )
        response.raise_for_status()
        body: dict[str, Any] = response.json()
        if not body.get("success"):
            return []
        return self._parse_results(str(body.get("results_html", "")), limit)

    def resolve(self, keyword: str) -> ResolvedItem | None:
        """优先精确匹配本地化名称，再取公开搜索第一项。"""
        results = self.search(keyword, limit=10)
        normalized = _normalize(keyword)
        return next((item for item in results if _normalize(item.name) == normalized), results[0] if results else None)

    @staticmethod
    def _parse_results(results_html: str, limit: int) -> list[ResolvedItem]:
        rows = re.findall(
            r'<a[^>]+href="https?://steamcommunity\.com/market/listings/730/([^"?]+)[^"]*"[^>]*>(.*?)</a>',
            results_html,
            flags=re.IGNORECASE | re.DOTALL,
        )
        items: list[ResolvedItem] = []
        seen: set[str] = set()
        for encoded_hash, row_html in rows:
            market_hash_name = unquote(unescape(encoded_hash))
            if not market_hash_name or market_hash_name in seen:
                continue
            name_match = re.search(
                r'class="market_listing_item_name[^\"]*"[^>]*>\s*(.*?)\s*</span>',
                row_html,
                flags=re.IGNORECASE | re.DOTALL,
            )
            display_name = _strip_html(name_match.group(1)) if name_match else market_hash_name
            items.append(ResolvedItem(display_name or market_hash_name, market_hash_name))
            seen.add(market_hash_name)
            if len(items) >= limit:
                break
        return items


def _strip_html(value: str) -> str:
    return unescape(re.sub(r"<[^>]+>", "", value)).strip()


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def _search_key(value: str) -> str:
    """搜索时忽略空格、分隔符、括号和全半角差异。"""
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"[\W_]+", "", normalized, flags=re.UNICODE)


_SKIN_NAMES = {
    "红线": "Redline",
    "二西莫夫": "Asiimov",
    "巨龙传说": "Dragon Lore",
    "火神": "Vulcan",
    "咆哮": "Howl",
    "印花集": "Printstream",
    "霓虹骑士": "Neon Rider",
    "皇后": "The Empress",
    "血腥运动": "Bloodsport",
}
_WEARS = {
    "崭新出厂": "Factory New",
    "略有磨损": "Minimal Wear",
    "久经沙场": "Field-Tested",
    "破损不堪": "Well-Worn",
    "战痕累累": "Battle-Scarred",
}

_CATALOG_PATH = Path(__file__).resolve().parents[2] / "resources" / "cs2_item_catalog.json"
_IMAGE_MANIFEST_PATH = Path(__file__).resolve().parents[2] / "resources" / "cs2_item_images.json"
_DEFAULT_IMAGE_URL = "/empty-weapon.webp"


@lru_cache(maxsize=1)
def _catalog() -> tuple[dict[str, str], ...]:
    """读取由 CS.MONEY 中英文目录生成的本地映射。"""
    try:
        data = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    return tuple(item for item in data if isinstance(item, dict))


def _image_key(value: str) -> str:
    """Normalize market/display names to a wear-independent catalog key."""
    normalized = value.strip()
    normalized = re.sub(r"\s*\((?:Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred|\u5d2d\u65b0\u51fa\u5382|\u7565\u6709\u78e8\u635f|\u4e45\u7ecf\u6c99\u573a|\u7834\u635f\u4e0d\u582a|\u6218\u75d5\u7d2f\u7d2f)\)\s*$", "", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"^(\u2605\s*)?StatTrak\u2122\s+", lambda match: match.group(1) or "", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"^(\u2605\s*)?Souvenir\s+", lambda match: match.group(1) or "", normalized, flags=re.IGNORECASE)
    normalized = normalized.replace("|", " ")
    return re.sub(r"\s+", "", normalized).casefold()


@lru_cache(maxsize=1)
def _image_lookup() -> dict[str, str]:
    try:
        payload = json.loads(_IMAGE_MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    result: dict[str, str] = {}
    generic: dict[str, tuple[int, str]] = {}
    for item in payload.get("items", []):
        if not isinstance(item, dict) or not item.get("image_url"):
            continue
        image_url = str(item["image_url"])
        variant_aliases = (
            f"{item.get('weapon', '')} | {item.get('skin_en', '')}",
            f"{item.get('weapon_cn', '')} | {item.get('skin_cn', '')}",
            f"{item.get('weapon', '')} {item.get('skin_en', '')}",
            f"{item.get('weapon_cn', '')} {item.get('skin_cn', '')}",
        )
        for alias in variant_aliases:
            result[_image_key(alias)] = image_url
        market_skin_en = item.get("market_skin_en", item.get("skin_en", ""))
        market_skin_cn = item.get("market_skin_cn", item.get("skin_cn", ""))
        phase = str(item.get("phase", ""))
        priority = 0 if not phase or phase == "Phase 1" else 1 if phase == "Phase 2" else 2
        for alias in (
            f"{item.get('weapon', '')} | {market_skin_en}",
            f"{item.get('weapon_cn', '')} | {market_skin_cn}",
            f"{item.get('weapon', '')} {market_skin_en}",
            f"{item.get('weapon_cn', '')} {market_skin_cn}",
        ):
            key = _image_key(alias)
            if key not in generic or priority < generic[key][0]:
                generic[key] = (priority, image_url)
    result.update({key: value[1] for key, value in generic.items()})
    return result


def resolve_item_image(*names: str | None) -> str:
    """Return a same-origin image URL for the first recognized item name."""
    lookup = _image_lookup()
    for name in names:
        if name and (image_url := lookup.get(_image_key(name))):
            return image_url
    return _DEFAULT_IMAGE_URL


def _catalog_matches(keyword: str, limit: int) -> list[ResolvedItem]:
    normalized = _search_key(keyword)
    if not normalized:
        return []
    matches: list[ResolvedItem] = []
    seen: set[tuple[str, str]] = set()
    for item in _catalog():
        weapon = str(item.get("weapon", ""))
        weapon_cn = str(item.get("weapon_cn", weapon))
        skin_cn = str(item.get("skin_cn", ""))
        skin_en = str(item.get("skin_en", ""))
        market_skin_cn = str(item.get("market_skin_cn", skin_cn))
        market_skin_en = str(item.get("market_skin_en", skin_en))
        wears = item.get("wears") if "wears" in item else [
            {"cn": chinese, "en": english} for chinese, english in _WEARS.items()
        ]
        searchable_aliases = [
            weapon,
            weapon_cn,
            skin_cn,
            skin_en,
            market_skin_cn,
            market_skin_en,
            f"{weapon} {skin_en}",
            f"{weapon_cn} {skin_cn}",
            f"{weapon} {market_skin_en}",
            f"{weapon_cn} {market_skin_cn}",
        ]
        for wear in wears:
            searchable_aliases.extend((
                f"{weapon} {market_skin_en} {wear.get('en', '')}",
                f"{weapon_cn} {market_skin_cn} {wear.get('cn', '')}",
            ))
        if (
            not any(normalized in _search_key(alias) for alias in searchable_aliases)
            or not weapon
            or not market_skin_cn
            or not market_skin_en
        ):
            continue
        if not wears:
            resolved = ResolvedItem(
                name=f"{weapon_cn} | {market_skin_cn}",
                market_hash_name=f"{weapon} | {market_skin_en}",
            )
            identity = (resolved.name, resolved.market_hash_name)
            if identity not in seen:
                matches.append(resolved)
                seen.add(identity)
            continue
        for wear in wears:
            chinese_wear = str(wear.get("cn", ""))
            english_wear = str(wear.get("en", ""))
            if not chinese_wear or not english_wear:
                continue
            resolved = ResolvedItem(
                name=f"{weapon_cn} | {market_skin_cn} ({chinese_wear})",
                market_hash_name=f"{weapon} | {market_skin_en} ({english_wear})",
            )
            identity = (resolved.name, resolved.market_hash_name)
            if identity in seen:
                continue
            matches.append(resolved)
            seen.add(identity)
            if len(matches) >= limit * len(_WEARS):
                return matches
    return matches


def resolve_common_chinese_name(keyword: str) -> ResolvedItem | None:
    """本地解析常见中文饰品全名，作为 Steam 公共搜索限流时的兜底。"""
    normalized = _search_key(keyword)
    for item in _catalog_matches(keyword, limit=100):
        if _search_key(item.name) == normalized:
            return item

    skin_cn = next((name for name in _SKIN_NAMES if name in keyword), None)
    wear_cn = next((name for name in _WEARS if name in keyword), None)
    if not skin_cn or not wear_cn:
        return None
    normalized = _search_key(keyword)
    for item in _catalog():
        weapon = str(item.get("weapon", ""))
        weapon_cn = str(item.get("weapon_cn", weapon))
        catalog_skin_cn = str(item.get("skin_cn", ""))
        skin_en = str(item.get("skin_en", ""))
        candidate = _search_key(f"{weapon_cn}{catalog_skin_cn}{wear_cn}")
        if normalized == candidate:
            return ResolvedItem(
                name=f"{weapon_cn} | {catalog_skin_cn} ({wear_cn})",
                market_hash_name=f"{weapon} | {skin_en} ({_WEARS[wear_cn]})",
            )
    weapon = keyword
    for value in (*_SKIN_NAMES, *_WEARS):
        weapon = weapon.replace(value, "")
    weapon = weapon.replace("|", " ").replace("(", " ").replace(")", " ")
    weapon = " ".join(weapon.split())
    if not weapon:
        return None
    return ResolvedItem(
        name=keyword,
        market_hash_name=f"{weapon} | {_SKIN_NAMES[skin_cn]} ({_WEARS[wear_cn]})",
    )


_COMMON_CHINESE_ITEMS = (
    ("AK-47", "红线", "Redline", ("略有磨损", "久经沙场", "破损不堪", "战痕累累")),
    ("AWP", "红线", "Redline", ("久经沙场", "破损不堪", "战痕累累")),
    ("AWP", "二西莫夫", "Asiimov", ("久经沙场", "破损不堪", "战痕累累")),
    ("M4A4", "二西莫夫", "Asiimov", ("久经沙场", "破损不堪", "战痕累累")),
    ("P90", "二西莫夫", "Asiimov", ("崭新出厂", "略有磨损", "久经沙场", "破损不堪", "战痕累累")),
    ("AWP", "巨龙传说", "Dragon Lore", tuple(_WEARS)),
    ("AK-47", "火神", "Vulcan", tuple(_WEARS)),
    ("M4A4", "龙王", "The Dragon King", tuple(_WEARS)),
    ("AK-47", "皇后", "The Empress", tuple(_WEARS)),
    ("M4A1-S", "印花集", "Printstream", tuple(_WEARS)),
    ("USP-S", "印花集", "Printstream", tuple(_WEARS)),
    ("AWP", "黑色魅影", "Neo-Noir", tuple(_WEARS)),
    ("AWP", "野火", "Wildfire", tuple(_WEARS)),
)


def suggest_common_chinese_items(keyword: str, limit: int = 10) -> list[ResolvedItem]:
    """本地常用中文候选，确保公共搜索被限流时仍能给出选择项。"""
    catalog_items = _catalog_matches(keyword, limit)
    if catalog_items:
        return catalog_items
    normalized = _search_key(keyword)
    if not normalized:
        return []
    items: list[ResolvedItem] = []
    for weapon, chinese_skin, english_skin, supported_wears in _COMMON_CHINESE_ITEMS:
        if normalized not in _search_key(f"{weapon}{chinese_skin}"):
            continue
        for chinese_wear in supported_wears:
            english_wear = _WEARS[chinese_wear]
            items.append(ResolvedItem(
                name=f"{weapon} | {chinese_skin} ({chinese_wear})",
                market_hash_name=f"{weapon} | {english_skin} ({english_wear})",
            ))
            if len(items) >= limit * len(_WEARS):
                return items
    return items


@lru_cache(maxsize=1)
def _localized_name_lookup() -> dict[str, str]:
    """只收录目录中能按英文商品名精确对应的中文名称。"""
    names: dict[str, str] = {}
    conflicts: set[str] = set()

    def add(english: str, chinese: str) -> None:
        key = _search_key(english)
        if not key or not chinese or key in conflicts:
            return
        if key in names and names[key] != chinese:
            names.pop(key)
            conflicts.add(key)
        else:
            names[key] = chinese

    for item in _catalog():
        weapon = str(item.get("weapon", ""))
        weapon_cn = str(item.get("weapon_cn", ""))
        market_skin_en = str(item.get("market_skin_en", ""))
        market_skin_cn = str(item.get("market_skin_cn", ""))
        skin_en = str(item.get("skin_en", ""))
        skin_cn = str(item.get("skin_cn", ""))
        if not all((weapon, weapon_cn, market_skin_en, market_skin_cn)):
            continue
        if market_skin_en == "Vanilla":
            add(weapon, weapon_cn)
        for english_skin, chinese_skin in ((market_skin_en, market_skin_cn), (skin_en, skin_cn)):
            if not english_skin or not chinese_skin:
                continue
            english = f"{weapon} | {english_skin}"
            chinese = weapon_cn if english_skin == "Vanilla" else f"{weapon_cn} | {chinese_skin}"
            add(english, chinese)
            for wear in item.get("wears") or []:
                if isinstance(wear, dict) and wear.get("en") and wear.get("cn"):
                    add(f"{english} ({wear['en']})", f"{chinese} ({wear['cn']})")
    return names


def localize_market_hash_name(market_hash_name: str) -> str:
    """按已核实的目录精确匹配展示名；未知商品保持原名。"""
    name = market_hash_name.strip()
    prefix = re.match(r"^(★\s*)?(StatTrak™|Souvenir)\s+", name, flags=re.IGNORECASE)
    base = name[prefix.end():] if prefix else name
    if prefix and prefix.group(1):
        base = prefix.group(1) + base
    localized = _localized_name_lookup().get(_search_key(base))
    if not localized:
        return market_hash_name
    if prefix:
        weapon, separator, finish = localized.partition(" | ")
        modifier = "纪念品" if prefix.group(2).casefold() == "souvenir" else "StatTrak™"
        return f"{weapon}（{modifier}）{separator}{finish}"
    return localized


def display_item_name(market_hash_name: str | None, fallback_name: str | None = None) -> str:
    """优先使用目录译名，其次保留数据源已有的名称。"""
    if market_hash_name:
        localized = localize_market_hash_name(market_hash_name)
        if localized != market_hash_name:
            return localized
    return fallback_name or market_hash_name or ""
