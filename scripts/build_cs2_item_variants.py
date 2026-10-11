"""从 ByMykel/CSGO-API 生成 StatTrak（暗金）/ 纪念品 支持清单。

目录 `cs2_item_catalog.json` 只收录基础款饰品；搜索结果里的「暗金」「纪念品」
候选必须按上游数据生成，否则会给出实际不存在的商品：

* StatTrak™ 取 skins.json 的 `stattrak` 标记。
* 纪念品取 crates.json 中 `type == "Souvenir"` 的纪念包内容——只看
  `skins.json` 的 `souvenir` 标记会把「AK-47 | 红线」这类箱子皮肤也算进来。

用法：
    python scripts/build_cs2_item_variants.py                # 直接读官方地址
    python scripts/build_cs2_item_variants.py skins.json crates.json  # 用本地快照
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

import requests


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "resources" / "cs2_item_variants.json"
SKINS_SOURCE = "https://raw.githubusercontent.com/ByMykel/CSGO-API/main/public/api/zh-CN/skins.json"
CRATES_SOURCE = "https://raw.githubusercontent.com/ByMykel/CSGO-API/main/public/api/en/crates.json"


def _load(source: str) -> list[dict[str, Any]]:
    if source.startswith(("http://", "https://")):
        response = requests.get(source, timeout=180)
        response.raise_for_status()
        payload = response.json()
    else:
        payload = json.loads(Path(source).read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise RuntimeError(f"unexpected catalog payload: {source}")
    return [item for item in payload if isinstance(item, dict)]


def build_variants(
    skins: list[dict[str, Any]],
    crates: list[dict[str, Any]],
) -> dict[str, list[str]]:
    stattrak = sorted(
        str(item["id"]) for item in skins if item.get("stattrak") and item.get("id")
    )
    souvenir_ids: set[str] = set()
    for crate in crates:
        if str(crate.get("type", "")) != "Souvenir":
            continue
        for key in ("contains", "contains_rare"):
            for entry in crate.get(key) or []:
                if isinstance(entry, dict) and entry.get("id"):
                    souvenir_ids.add(str(entry["id"]))
    return {"stattrak": stattrak, "souvenir": sorted(souvenir_ids)}


def main() -> None:
    skins_source = sys.argv[1] if len(sys.argv) > 1 else SKINS_SOURCE
    crates_source = sys.argv[2] if len(sys.argv) > 2 else CRATES_SOURCE
    variants = build_variants(_load(skins_source), _load(crates_source))
    payload = {
        "source": SKINS_SOURCE,
        "crates_source": CRATES_SOURCE,
        **variants,
    }
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"stattrak={len(variants['stattrak'])} souvenir={len(variants['souvenir'])} -> {OUTPUT}")


if __name__ == "__main__":
    main()
