"""使用 Steam 市场公开搜索将本地化名称解析为 market_hash_name。"""
from __future__ import annotations

from dataclasses import dataclass
from html import unescape
import json
import random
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
_ALIAS_PATH = Path(__file__).resolve().parents[2] / "resources" / "cs2_item_aliases.json"
_VARIANTS_PATH = Path(__file__).resolve().parents[2] / "resources" / "cs2_item_variants.json"
_DEFAULT_IMAGE_URL = "/empty-weapon.webp"


@lru_cache(maxsize=1)
def _catalog() -> tuple[dict[str, str], ...]:
    """读取由 CS.MONEY 中英文目录生成的本地映射。"""
    try:
        data = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    return tuple(item for item in data if isinstance(item, dict))


@lru_cache(maxsize=1)
def _alias_config() -> dict[str, Any]:
    """人工维护的搜索别名表：繁中写法、社区俗称和常见机器直译。"""
    try:
        payload = json.loads(_ALIAS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


@lru_cache(maxsize=1)
def _variant_support() -> dict[str, frozenset[str]]:
    """上游标出的 StatTrak（暗金）/ 纪念品 支持清单。"""
    try:
        payload = json.loads(_VARIANTS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    support: dict[str, frozenset[str]] = {}
    for kind in ("stattrak", "souvenir"):
        values = payload.get(kind)
        if isinstance(values, list):
            support[kind] = frozenset(str(value) for value in values)
    return support


@lru_cache(maxsize=1)
def _extra_aliases() -> tuple[dict[str, tuple[str, ...]], dict[tuple[str, str], tuple[str, ...]]]:
    """武器别名和涂装别名两张表；涂装别名只在同一武器下生效。"""
    by_weapon: dict[str, list[str]] = {}
    by_skin: dict[tuple[str, str], list[str]] = {}
    weapons = _alias_config().get("weapons")
    for row in weapons if isinstance(weapons, list) else []:
        if isinstance(row, dict) and row.get("alias") and row.get("weapon"):
            by_weapon.setdefault(_search_key(str(row["weapon"])), []).append(str(row["alias"]))
    skins = _alias_config().get("skins")
    for row in skins if isinstance(skins, list) else []:
        if not isinstance(row, dict):
            continue
        alias, weapon, skin_en = row.get("alias"), row.get("weapon"), row.get("skin_en")
        if alias and weapon and skin_en:
            key = (_search_key(str(weapon)), _search_key(str(skin_en)))
            by_skin.setdefault(key, []).append(str(alias))
    return (
        {key: tuple(value) for key, value in by_weapon.items()},
        {key: tuple(value) for key, value in by_skin.items()},
    )


def _wear_aliases() -> dict[str, str]:
    rows = _alias_config().get("wears")
    if not isinstance(rows, dict):
        return {}
    return {
        str(alias): str(wear)
        for alias, wear in rows.items()
        if alias and str(wear) in _WEARS
    }


@lru_cache(maxsize=1)
def _modifier_vocabulary() -> dict[str, tuple[str, ...]]:
    rows = _alias_config().get("modifiers")
    if not isinstance(rows, dict):
        return {}
    return {
        str(kind): tuple(str(word) for word in words if word)
        for kind, words in rows.items()
        if isinstance(words, list)
    }


def _modifiers_in(keyword: str) -> tuple[str, ...]:
    """查询里出现的变体修饰词，例如「暗金」「纪念品」。"""
    text = unicodedata.normalize("NFKC", keyword).casefold()
    return tuple(
        kind
        for kind, words in _modifier_vocabulary().items()
        if any(unicodedata.normalize("NFKC", word).casefold() in text for word in words)
    )


def _wear_in(keyword: str) -> str | None:
    """查询里写明的磨损；支持「略磨」「酒精」这类社区简称。"""
    normalized = _search_key(keyword)
    for alias, wear in _wear_aliases().items():
        if _search_key(alias) in normalized:
            return wear
    for chinese in _WEARS:
        if _search_key(chinese) in normalized:
            return chinese
    for chinese, english in _WEARS.items():
        if _search_key(english) in normalized:
            return chinese
    return None


@dataclass(frozen=True)
class _CatalogHit:
    """目录里的一个可展示结果：条目 + 具体磨损。"""

    entry: dict[str, Any]
    wear: dict[str, Any] | None


def _searchable_entries() -> tuple[dict[str, Any], ...]:
    return tuple(
        item
        for item in _catalog()
        if str(item.get("weapon", ""))
        and str(item.get("market_skin_cn", ""))
        and str(item.get("market_skin_en", ""))
    )


def _entry_wears(item: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    if "wears" not in item:
        return tuple({"cn": chinese, "en": english} for chinese, english in _WEARS.items())
    return tuple(
        wear
        for wear in (item.get("wears") or [])
        if isinstance(wear, dict) and wear.get("cn") and wear.get("en")
    )


def _entry_hits(item: dict[str, Any]) -> list[_CatalogHit]:
    wears = _entry_wears(item)
    if not wears:
        return [_CatalogHit(item, None)]
    return [_CatalogHit(item, wear) for wear in wears]


def _entry_aliases(item: dict[str, Any]) -> list[str]:
    """条目可用的名称别名；磨损名单独解析，不混进词元索引。"""
    weapon = str(item.get("weapon", ""))
    weapon_cn = str(item.get("weapon_cn", weapon))
    skin_cn = str(item.get("skin_cn", ""))
    skin_en = str(item.get("skin_en", ""))
    market_skin_cn = str(item.get("market_skin_cn", skin_cn))
    market_skin_en = str(item.get("market_skin_en", skin_en))
    aliases = [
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
    by_weapon, by_skin = _extra_aliases()
    aliases.extend(by_weapon.get(_search_key(weapon), ()))
    aliases.extend(by_skin.get((_search_key(weapon), _search_key(market_skin_en)), ()))
    return aliases


def _substring_aliases(item: dict[str, Any]) -> list[str]:
    """在名称别名之外补上「武器 + 涂装 + 磨损」的整串写法。"""
    aliases = _entry_aliases(item)
    weapon = str(item.get("weapon", ""))
    weapon_cn = str(item.get("weapon_cn", weapon))
    market_skin_cn = str(item.get("market_skin_cn", ""))
    market_skin_en = str(item.get("market_skin_en", ""))
    for wear in _entry_wears(item):
        aliases.extend((
            f"{weapon} {market_skin_en} {wear.get('en', '')}",
            f"{weapon_cn} {market_skin_cn} {wear.get('cn', '')}",
        ))
    return aliases


def _hit_base_name(hit: _CatalogHit) -> str:
    item = hit.entry
    weapon_cn = str(item.get("weapon_cn", item.get("weapon", "")))
    return f"{weapon_cn} | {item.get('market_skin_cn', '')}"


def _hit_name(hit: _CatalogHit) -> str:
    if hit.wear is None:
        return _hit_base_name(hit)
    return f"{_hit_base_name(hit)} ({hit.wear.get('cn', '')})"


def _hit_hash_name(hit: _CatalogHit) -> str:
    name = f"{hit.entry.get('weapon', '')} | {hit.entry.get('market_skin_en', '')}"
    if hit.wear is None:
        return name
    return f"{name} ({hit.wear.get('en', '')})"


def _hits_to_items(hits: list[_CatalogHit]) -> list[ResolvedItem]:
    return [ResolvedItem(_hit_name(hit), _hit_hash_name(hit)) for hit in hits]


def _variant_hash_name(hit: _CatalogHit, kind: str) -> str:
    """StatTrak™ / Souvenir 的市场名；刀具保持「★ StatTrak™」的前缀顺序。"""
    weapon = str(hit.entry.get("weapon", ""))
    star = "★ " if weapon.startswith("★") else ""
    base_weapon = weapon.replace("★", "", 1).strip() if star else weapon
    modifier = "StatTrak™" if kind == "stattrak" else "Souvenir"
    name = f"{star}{modifier} {base_weapon} | {hit.entry.get('market_skin_en', '')}"
    return f"{name} ({hit.wear['en']})" if hit.wear else name


def _variant_items(hits: list[_CatalogHit], modifiers: tuple[str, ...]) -> list[ResolvedItem]:
    """只给上游确认支持该变体的饰品生成候选，避免造出不存在的商品。"""
    support = _variant_support()
    items: list[ResolvedItem] = []
    seen: set[tuple[str, str]] = set()
    for kind in ("stattrak", "souvenir"):
        if kind not in modifiers:
            continue
        supported = support.get(kind, frozenset())
        for hit in hits:
            if str(hit.entry.get("source_id", "")) not in supported:
                continue
            hash_name = _variant_hash_name(hit, kind)
            variant = ResolvedItem(localize_market_hash_name(hash_name), hash_name)
            identity = (variant.name, variant.market_hash_name)
            if identity in seen:
                continue
            seen.add(identity)
            items.append(variant)
    return items


_RESIDUAL_TOKEN_PATTERN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+|[a-z0-9]+")


def _residual_tokens(keyword: str) -> tuple[str, ...]:
    """去掉磨损词和变体修饰词后剩下的词元，用于别名和省略写法兜底匹配。"""
    text = unicodedata.normalize("NFKC", keyword).casefold()
    phrases: list[str] = [*_WEARS, *_WEARS.values(), *_wear_aliases()]
    for words in _modifier_vocabulary().values():
        phrases.extend(words)
    # 词表同样要做 NFKC，否则 "StatTrak™" 归一化后的 "TM" 会残留成一个词元。
    for phrase in sorted(
        {unicodedata.normalize("NFKC", phrase).casefold() for phrase in phrases if phrase},
        key=len,
        reverse=True,
    ):
        text = text.replace(phrase, " ")
    tokens = []
    for raw in _RESIDUAL_TOKEN_PATTERN.findall(text):
        token = _search_key(raw)
        if token:
            tokens.append(token)
    return tuple(dict.fromkeys(tokens))


@lru_cache(maxsize=1)
def _token_blobs() -> tuple[str, ...]:
    """与 _searchable_entries() 一一对应的名称索引。"""
    return tuple(_search_key(" ".join(_entry_aliases(item))) for item in _searchable_entries())


def _token_hits(keyword: str, limit: int) -> list[_CatalogHit]:
    """词元兜底：忽略目录里查不到的词，容忍省略武器词和夹带的错误译名。"""
    tokens = _residual_tokens(keyword)
    if not tokens:
        return []
    blobs = _token_blobs()
    entries = _searchable_entries()
    matched: dict[str, set[int]] = {token: set() for token in tokens}
    for index, blob in enumerate(blobs):
        for token in tokens:
            if token in blob:
                matched[token].add(index)
    known = [token for token in tokens if matched[token]]
    if not known:
        return []
    candidates = set(matched[known[0]])
    for token in known[1:]:
        candidates &= matched[token]
    hits: list[_CatalogHit] = []
    seen: set[tuple[str, str]] = set()
    for index in sorted(candidates):
        for hit in _entry_hits(entries[index]):
            identity = (_hit_name(hit), _hit_hash_name(hit))
            if identity in seen:
                continue
            seen.add(identity)
            hits.append(hit)
        if len(hits) >= limit * len(_WEARS):
            break
    return hits


def _substring_hits(keyword: str, limit: int) -> list[_CatalogHit]:
    """整串包含匹配；保持目录顺序，并跳过重复的（名称, 市场名）组合。"""
    normalized = _search_key(keyword)
    if not normalized:
        return []
    hits: list[_CatalogHit] = []
    seen: set[tuple[str, str]] = set()
    for item in _searchable_entries():
        if not any(normalized in _search_key(alias) for alias in _substring_aliases(item)):
            continue
        for hit in _entry_hits(item):
            identity = (_hit_name(hit), _hit_hash_name(hit))
            if identity in seen:
                continue
            seen.add(identity)
            hits.append(hit)
        if len(hits) >= limit * len(_WEARS):
            break
    return hits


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


def _resolve_alias_hit(keyword: str) -> ResolvedItem | None:
    """别名兜底：查询写了磨损、且只命中一个饰品时才解析，避免抢走歧义提示。"""
    wear_cn = _wear_in(keyword)
    if wear_cn is None:
        return None
    hits = _token_hits(keyword, limit=100)
    if not hits or len({_hit_base_name(hit) for hit in hits}) != 1:
        return None
    target = next((hit for hit in hits if hit.wear and hit.wear.get("cn") == wear_cn), None)
    if target is None:
        return None
    variants = _variant_items([target], _modifiers_in(keyword))
    if variants:
        return variants[0]
    return ResolvedItem(_hit_name(target), _hit_hash_name(target))


def resolve_common_chinese_name(keyword: str) -> ResolvedItem | None:
    """本地解析常见中文饰品全名，作为 Steam 公共搜索限流时的兜底。"""
    normalized = _search_key(keyword)
    for hit in _substring_hits(keyword, limit=100):
        if _search_key(_hit_name(hit)) == normalized:
            return ResolvedItem(_hit_name(hit), _hit_hash_name(hit))

    resolved = _resolve_alias_hit(keyword)
    if resolved is not None:
        return resolved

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


# 热门饰品：这些武器的皮肤在首页随机区优先出现（保证每批至少 2 个）
_POPULAR_WEAPONS = frozenset({
    "AK-47", "M4A1-S", "M4A4", "AWP", "Desert Eagle", "Glock-18", "USP-S",
    "★ Karambit", "★ Butterfly Knife", "★ Bayonet", "★ M9 Bayonet",
    "★ Talon Knife", "★ Skeleton Knife", "★ Kukri Knife", "★ Flip Knife",
})


@lru_cache(maxsize=1)
def _random_pool() -> tuple[dict[str, Any], ...]:
    """随机推荐用的全量池：饰品 × 磨损。"""
    pool: list[dict[str, Any]] = []
    for entry in _catalog():
        weapon = str(entry.get("weapon") or "").strip()
        skin_en = str(entry.get("market_skin_en") or entry.get("skin_en") or "").strip()
        if not weapon or not skin_en:
            continue
        weapon_cn = str(entry.get("weapon_cn") or weapon)
        skin_cn = str(entry.get("market_skin_cn") or entry.get("skin_cn") or skin_en)
        source_id = str(entry.get("source_id") or f"{weapon}-{skin_en}")
        popular = weapon in _POPULAR_WEAPONS
        for wear in entry.get("wears") or []:
            if not isinstance(wear, dict) or not wear.get("en"):
                continue
            name = f"{weapon_cn} | {skin_cn} ({wear.get('cn', '')})"
            hash_name = f"{weapon} | {skin_en} ({wear['en']})"
            pool.append({
                "id": f"{source_id}:{wear['en']}",
                "name": name,
                "base_name": f"{weapon_cn} | {skin_cn}",
                "market_hash_name": hash_name,
                "image_url": resolve_item_image(hash_name, name),
                "weapon": weapon,
                "wear": str(wear.get("cn", "")),
                "popular": popular,
            })
    return tuple(pool)


def random_items(count: int = 6, exclude: list[str] | None = None) -> list[dict[str, Any]]:
    """随机抽取 count 个「饰品 × 磨损」组合；每批保证至少 2 个热门饰品。"""
    pool = _random_pool()
    if not pool:
        return []
    blocked = {str(value) for value in (exclude or [])}
    candidates = [item for item in pool if item["id"] not in blocked]
    if len(candidates) < count:
        candidates = list(pool)
    popular = [item for item in candidates if item.get("popular")]
    others = [item for item in candidates if not item.get("popular")]
    wanted_popular = min(max(2, count // 2), len(popular))
    picked = random.sample(popular, wanted_popular) if wanted_popular else []
    picked_ids = {item["id"] for item in picked}
    remaining = [item for item in others if item["id"] not in picked_ids]
    rest = count - len(picked)
    if rest > 0:
        if len(remaining) < rest:
            remaining = [item for item in candidates if item["id"] not in picked_ids]
        picked.extend(random.sample(remaining, min(rest, len(remaining))))
    random.shuffle(picked)
    return picked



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
    hits = _substring_hits(keyword, limit) or _token_hits(keyword, limit)
    if hits:
        # 「暗金」「纪念品」这类修饰词只用于筛选变体，展示名仍取目录里的官方中文名。
        variants = _variant_items(hits, _modifiers_in(keyword))
        return variants or _hits_to_items(hits)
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
