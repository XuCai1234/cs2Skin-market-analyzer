"""Sync the local CS2 skin catalog to compact WebP assets.

Metadata comes from ByMykel/CSGO-API. The referenced images are Valve/Steam
game assets; the upstream repository's MIT license does not grant rights to
Valve artwork.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO
import json
from pathlib import Path
import re
import tempfile
import time
from typing import Any

import requests
from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "resources" / "cs2_item_catalog.json"
MANIFEST_PATH = ROOT / "resources" / "cs2_item_images.json"
OUTPUT_DIR = ROOT / "frontend" / "public" / "skins"
SKINS_URL = "https://raw.githubusercontent.com/ByMykel/CSGO-API/main/public/api/en/skins.json"
ALL_URL = "https://raw.githubusercontent.com/ByMykel/CSGO-API/main/public/api/en/all.json"
PLACEHOLDER_PATH = ROOT / "frontend" / "public" / "empty-weapon.webp"
PHASE_RE = re.compile(
    r"^(?P<finish>Doppler|Gamma Doppler) "
    r"(?P<phase>Black Pearl|Ruby|Sapphire|Emerald|Phase [1-4])$"
)


def _fetch_json(url: str) -> Any:
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return response.json()


def _source_lookup(skins: list[dict[str, Any]], all_items: dict[str, Any]) -> tuple[dict[str, str], dict[str, str], dict[tuple[str, str], str], dict[str, str]]:
    by_id: dict[str, str] = {}
    direct: dict[str, str] = {}
    phases: dict[tuple[str, str], str] = {}
    vanilla: dict[str, str] = {}
    for skin in skins:
        name, image = str(skin.get("name", "")), str(skin.get("image", ""))
        if not name or not image:
            continue
        source_id = str(skin.get("id", ""))
        if source_id:
            by_id[source_id] = image
        phase = str(skin.get("phase") or "")
        if phase:
            phases[(name.casefold(), phase.casefold())] = image
        else:
            direct[name.casefold()] = image
    for item in all_items.values():
        if not isinstance(item, dict):
            continue
        name, image = str(item.get("name", "")), str(item.get("image", ""))
        if name and image:
            vanilla[name.casefold()] = image
    return by_id, direct, phases, vanilla


def _match_source(item: dict[str, Any], by_id: dict[str, str], direct: dict[str, str], phases: dict[tuple[str, str], str], vanilla: dict[str, str]) -> str | None:
    if source_id := str(item.get("source_id", "")):
        if image := by_id.get(source_id):
            return image
    weapon, finish = item["weapon"], item["skin_en"]
    full_name = f"{weapon} | {finish}"
    if image := direct.get(full_name.casefold()):
        return image
    if finish == "Vanilla":
        return vanilla.get(weapon.casefold())
    phase_match = PHASE_RE.fullmatch(finish)
    if phase_match:
        base_name = f"{weapon} | {phase_match.group('finish')}"
        return phases.get((base_name.casefold(), phase_match.group("phase").casefold()))
    return None


def _write_placeholder() -> None:
    """生成不代表任何具体饰品的中性占位图。"""
    image = Image.new("RGBA", (512, 384), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    line = (113, 128, 150, 150)
    fill = (39, 48, 62, 90)
    draw.rounded_rectangle((116, 76, 396, 308), radius=34, fill=fill, outline=line, width=6)
    draw.ellipse((213, 125, 299, 211), outline=line, width=10)
    draw.line((256, 211, 256, 248), fill=line, width=10)
    draw.ellipse((249, 267, 263, 281), fill=line)
    image.save(PLACEHOLDER_PATH, format="WEBP", quality=82, method=4)


def _download_one(source_url: str, destination: Path, force: bool) -> tuple[str, bool]:
    if destination.exists() and not force:
        return str(destination), False
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            response = requests.get(source_url, timeout=30)
            response.raise_for_status()
            with Image.open(BytesIO(response.content)) as source:
                image = source.convert("RGBA")
                if image.size != (512, 384):
                    image.thumbnail((512, 384), Image.Resampling.LANCZOS)
                    canvas = Image.new("RGBA", (512, 384), (0, 0, 0, 0))
                    canvas.alpha_composite(image, ((512 - image.width) // 2, (384 - image.height) // 2))
                    image = canvas
                destination.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".webp.tmp", delete=False) as temp:
                    temp_path = Path(temp.name)
                try:
                    image.save(temp_path, format="WEBP", quality=82, method=4)
                    temp_path.replace(destination)
                finally:
                    temp_path.unlink(missing_ok=True)
            return str(destination), True
        except Exception as error:  # retry transient CDN and decoding failures
            last_error = error
            time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(f"failed to download {source_url}: {last_error}")


def _validate(catalog: list[dict[str, str]], manifest: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    entries = manifest.get("items", [])
    if len(entries) != len(catalog):
        errors.append(f"manifest count {len(entries)} != catalog count {len(catalog)}")
    seen_paths: set[str] = set()
    for entry in entries:
        relative_path = str(entry.get("image_url", "")).removeprefix("/")
        path = ROOT / "frontend" / "public" / relative_path
        if relative_path in seen_paths:
            errors.append(f"duplicate image path: {relative_path}")
        seen_paths.add(relative_path)
        if not path.exists():
            errors.append(f"missing image: {relative_path}")
            continue
        try:
            with Image.open(path) as image:
                if image.format != "WEBP" or image.size != (512, 384):
                    errors.append(f"invalid image: {relative_path} ({image.format}, {image.size})")
        except Exception as error:
            errors.append(f"unreadable image: {relative_path}: {error}")
    return errors


def sync(force: bool = False, workers: int = 12) -> None:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    skins = _fetch_json(SKINS_URL)
    all_items = _fetch_json(ALL_URL)
    by_id, direct, phases, vanilla = _source_lookup(skins, all_items)

    entries: list[dict[str, str]] = []
    jobs: list[tuple[str, Path]] = []
    missing: list[str] = []
    for item in catalog:
        source_url = _match_source(item, by_id, direct, phases, vanilla)
        if not source_url:
            missing.append(f"{item['weapon']} | {item['skin_en']}")
            continue
        relative = Path("skins") / f"{item['slug']}.webp"
        entries.append({
            "source_id": item.get("source_id", ""),
            "weapon": item["weapon"],
            "weapon_cn": item["weapon_cn"],
            "skin_en": item["skin_en"],
            "skin_cn": item["skin_cn"],
            "market_skin_en": item.get("market_skin_en", item["skin_en"]),
            "market_skin_cn": item.get("market_skin_cn", item["skin_cn"]),
            "phase": item.get("phase", ""),
            "image_url": "/" + relative.as_posix(),
        })
        jobs.append((source_url, ROOT / "frontend" / "public" / relative))
    if missing:
        raise RuntimeError(f"{len(missing)} catalog items have no image source: {missing[:10]}")

    downloaded = 0
    failed_jobs: list[tuple[str, Path]] = []
    with ThreadPoolExecutor(max_workers=max(1, min(workers, 24))) as pool:
        futures = {
            pool.submit(_download_one, url, path, force): (url, path)
            for url, path in jobs
        }
        for index, future in enumerate(as_completed(futures), 1):
            try:
                _, changed = future.result()
                downloaded += int(changed)
            except Exception as error:
                url, path = futures[future]
                failed_jobs.append((url, path))
                print(f"deferred retry: {path.name}: {error}", flush=True)
            if index % 100 == 0 or index == len(futures):
                print(f"processed {index}/{len(futures)} (downloaded {downloaded})", flush=True)
    for source_url, destination in failed_jobs:
        _download_one(source_url, destination, force=True)
        downloaded += 1
    if failed_jobs:
        print(f"recovered {len(failed_jobs)} deferred downloads", flush=True)

    _write_placeholder()
    manifest = {
        "source": "https://github.com/ByMykel/CSGO-API",
        "source_metadata": [SKINS_URL, ALL_URL],
        "format": "webp",
        "width": 512,
        "height": 384,
        "quality": 82,
        "items": entries,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    errors = _validate(catalog, manifest)
    if errors:
        raise RuntimeError("validation failed:\n" + "\n".join(errors[:20]))
    print(f"validated {len(entries)} images; manifest: {MANIFEST_PATH}")


def check() -> None:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    errors = _validate(catalog, manifest)
    if not PLACEHOLDER_PATH.exists():
        errors.append("missing neutral placeholder")
    if errors:
        raise RuntimeError("validation failed:\n" + "\n".join(errors[:20]))
    print(f"validated {len(manifest['items'])} images")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="validate local assets without network access")
    parser.add_argument("--force", action="store_true", help="redownload existing images")
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    check() if args.check else sync(force=args.force, workers=args.workers)


if __name__ == "__main__":
    main()
