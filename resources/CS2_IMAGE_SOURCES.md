# CS2 image assets

The files under `frontend/public/skins/` are generated from metadata published
by [ByMykel/CSGO-API](https://github.com/ByMykel/CSGO-API). The metadata points
to Valve/Steam-hosted Counter-Strike 2 artwork.

The upstream CSGO-API source code is MIT-licensed. That software license does
not transfer ownership of, or grant a separate license for, Valve artwork and
trademarks. Review Valve's applicable terms before redistributing these assets.

Regenerate and validate the local asset set with:

```powershell
uv run --extra assets python scripts/sync_cs2_images.py
uv run --extra assets python scripts/sync_cs2_images.py --check
```
