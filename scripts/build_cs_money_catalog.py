"""从 ByMykel/CSGO-API 的中英文目录生成本地饰品搜索目录。"""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

import requests


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "resources" / "cs2_item_catalog.json"
EN_URL = "https://raw.githubusercontent.com/ByMykel/CSGO-API/main/public/api/en/skins.json"
ZH_URL = "https://raw.githubusercontent.com/ByMykel/CSGO-API/main/public/api/zh-CN/skins.json"


def _fetch(url: str) -> list[dict[str, Any]]:
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise RuntimeError(f"unexpected catalog payload: {url}")
    return [item for item in payload if isinstance(item, dict)]


def _split_name(value: str) -> tuple[str, str] | None:
    if " | " not in value:
        return None
    weapon, finish = value.split(" | ", 1)
    return weapon.strip(), finish.strip()


def _slug(value: str) -> str:
    value = value.replace("★", "").replace("™", "")
    value = value.replace("壱", " 1 ").replace("弐", " 2 ")
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")


def _localized_phase(phase: str) -> str:
    return {
        "Black Pearl": "黑珍珠",
        "Ruby": "红宝石",
        "Sapphire": "蓝宝石",
        "Emerald": "翡翠",
        "Phase 1": "阶段 1",
        "Phase 2": "阶段 2",
        "Phase 3": "阶段 3",
        "Phase 4": "阶段 4",
    }.get(phase, phase)


def build_catalog(
    english: list[dict[str, Any]],
    chinese: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    chinese_by_id = {str(item.get("id", "")): item for item in chinese}
    catalog: list[dict[str, Any]] = []
    for item in english:
        source_id = str(item.get("id", ""))
        localized = chinese_by_id.get(source_id)
        raw_en_name = str(item.get("name", ""))
        raw_zh_name = str((localized or {}).get("name", ""))
        en_name = _split_name(raw_en_name)
        zh_name = _split_name(raw_zh_name)
        # 无涂装刀具的 Steam 市场名只有武器名，目录中保留 Vanilla 以兼容现有搜索和图片路径。
        if not en_name and not zh_name and raw_en_name and raw_zh_name:
            en_name = (raw_en_name, "Vanilla")
            zh_name = (raw_zh_name, "香草")
        image_url = str(item.get("image", ""))
        if not source_id or not localized or not en_name or not zh_name or not image_url:
            continue

        weapon, market_skin_en = en_name
        weapon_cn, market_skin_cn = zh_name
        phase = str(item.get("phase") or "").strip()
        skin_en = f"{market_skin_en} {phase}" if phase else market_skin_en
        phase_cn = _localized_phase(phase) if phase else ""
        skin_cn = f"{market_skin_cn}{phase_cn}" if phase_cn else market_skin_cn

        chinese_wears = {
            str(wear.get("id", "")): str(wear.get("name", ""))
            for wear in (localized.get("wears") or [])
            if isinstance(wear, dict)
        }
        wears = [
            {
                "en": str(wear.get("name", "")),
                "cn": chinese_wears.get(str(wear.get("id", "")), ""),
            }
            for wear in (item.get("wears") or [])
            if isinstance(wear, dict)
            and wear.get("name")
            and chinese_wears.get(str(wear.get("id", "")))
        ]
        catalog.append({
            "source_id": source_id,
            "weapon": weapon,
            "weapon_cn": weapon_cn,
            "skin_cn": skin_cn,
            "skin_en": skin_en,
            "market_skin_cn": market_skin_cn,
            "market_skin_en": market_skin_en,
            "phase": phase,
            "wears": wears,
            "slug": f"{_slug(weapon)}/{_slug(skin_en)}",
        })

    catalog.sort(key=lambda entry: (entry["weapon"], entry["skin_en"], entry["source_id"]))
    return catalog


def main() -> None:
    catalog = build_catalog(_fetch(EN_URL), _fetch(ZH_URL))
    if not catalog:
        raise RuntimeError("generated catalog is empty")
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"generated {len(catalog)} items: {OUTPUT}")


if __name__ == "__main__":
    main()
