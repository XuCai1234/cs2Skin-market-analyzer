"""从 Firecrawl 保存的 CS.MONEY 中英文武器目录生成本地搜索目录。"""
from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / ".firecrawl"
OUTPUT = ROOT / "resources" / "cs2_item_catalog.json"
CARD = re.compile(
    r"\[(?P<name>[^\]]+)\]\(https://wiki\.cs\.money(?P<locale>/zh)?/weapons/"
    r"(?P<weapon>[^/]+)/(?P<skin>[^)\s]+)\)",
    re.DOTALL,
)


def cards(path: Path) -> dict[tuple[str, str], tuple[str, str]]:
    result: dict[tuple[str, str], tuple[str, str]] = {}
    for match in CARD.finditer(path.read_text(encoding="utf-8")):
        lines = [
            line.strip().replace("\\", "")
            for line in match.group("name").splitlines()
        ]
        lines = [line for line in lines if line and line not in {"复制", "Copy"}]
        if len(lines) < 2:
            continue
        weapon, skin = lines[0], lines[-1]
        result[(match.group("weapon"), match.group("skin"))] = (weapon, skin)
    return result


def main() -> None:
    catalog: list[dict[str, str]] = []
    for chinese_path in sorted(SOURCE.glob("wiki.cs.money-zh-weapons-*.md")):
        slug = chinese_path.name.removeprefix("wiki.cs.money-zh-weapons-").removesuffix(".md")
        english_path = SOURCE / f"wiki.cs.money-weapons-{slug}.md"
        if not english_path.exists():
            continue
        chinese, english = cards(chinese_path), cards(english_path)
        for key in sorted(chinese.keys() & english.keys()):
            weapon_cn, skin_cn = chinese[key]
            weapon_en, skin_en = english[key]
            catalog.append({
                "weapon": weapon_en,
                "weapon_cn": weapon_cn,
                "skin_cn": skin_cn,
                "skin_en": skin_en,
                "slug": f"{key[0]}/{key[1]}",
            })
    catalog.sort(key=lambda item: (item["weapon"], item["skin_en"]))
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"generated {len(catalog)} items: {OUTPUT}")


if __name__ == "__main__":
    main()
