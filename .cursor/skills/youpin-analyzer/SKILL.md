---
name: 悠悠有品分析
description: Analyze CS2 skin market data from youpin898.com. Search skins, fetch real-time prices, calculate discount rate, supply-demand ratio, 7/30-day trends, volatility, and output investment advice. Use when the user wants to analyze CS2 skins, check market prices, or get investment recommendations on the 悠悠有品 platform.
---

# 悠悠有品 CS2 饰品市场分析

## Quick Start

Run the analyzer from its project directory:

```bash
cd e:\claude项目\youpin-cs2-analyzer
$env:PYTHONIOENCODING = "utf-8"
$env:YOUPIN_COOKIE = "<your_youpin_token>"
python -m src.cli "<skin_name>"
```

## Output Sections

1. **基础信息** — Name, template ID, current price, Steam price, lowest listing
2. **市场情况** — Discount rate, listings/demand, supply-demand ratio, liquidity score
3. **趋势分析** — 7/30-day avg prices, price changes, volatility, data samples
4. **风险评级** — 低/中/高
5. **操作建议** — 适合入手/观望/不建议买入/建议出售 + one-line summary

## Skin Name Examples

- `AWP | 二西莫夫 (久经沙场)`
- `awp 死神`
- `蝴蝶刀（★） | 蓝钢 (久经沙场)`
- `AK-47 | 红线 (崭新出厂)`

Partial names work — fuzzy matching picks the best result.

## Troubleshooting

- **429/85100 error**: Token expired. Get a fresh token from youpin898.com.
   1. Open https://www.youpin898.com in your browser and log in.
   2. Open Developer Tools (F12) → Application/Storage → Cookies.
   3. Copy the `token` cookie value and set it as `YOUPIN_COOKIE`.
- **Unicode error**: Set `$env:PYTHONIOENCODING = "utf-8"` before running.