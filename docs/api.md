# API 接口文档

## 1. 悠悠有品 API（内部封装）

所有悠悠有品接口通过 `YouPinClient`（`src/api/client.py`）调用，需要 `YOUPIN_COOKIE` Bearer Token 认证。

### 1.1 搜索饰品

```
POST https://api.youpin898.com/api/homepage/pc/goods/market/querySaleTemplate
Headers: Authorization=Bearer {token}, platform=pc, uk={uk_token}
Body: {"keyWords": "AK-47 | 红线", "listType": "10"}
```

返回字段：
| 字段 | 类型 | 说明 |
|------|------|------|
| id | int | 模板 ID |
| commodityName | str | 中文名称 |
| commodityHashName | str | 英文市场名（用于 SteamDT 比价） |
| price | str | 当前售价 |
| steamPrice | str | Steam 参考价 |
| onSaleCount | int | 在售数量 |
| onLeaseCount | int | 租赁/求购数量 |

### 1.2 获取在售列表

```
POST https://api.youpin898.com/api/homepage/pc/goods/market/queryOnSaleCommodityList
Body: {"gameId":"730","listType":"10","templateId":"48357","pageIndex":1,"pageSize":20}
Headers: platform=pc, uk={uk}
```

返回 `{ TotalCount: int, Data: [{price, userId}, ...] }`。

### 1.3 获取价格趋势

```
POST https://api.youpin898.com/api/youpin/price/trend/data
Body: {"gameId":"730","templateId":"48357","days":30}
```

返回 `{ tradeDataList: [{localDate: "2026-06-05", price: "127.90"}, ...] }`。

### 1.4 设备注册（UK 令牌）

```
POST https://api.youpin898.com/api/deviceW2
Body: { encryptedData: "...", encryptedAesKey: "..." }
```

RSA + AES-ECB 加密握手，返回 `{ u: "..." }` 用作 30 秒有效的 `uk` header。

---

## 2. SteamDT API（开放平台）

### 2.1 单品价格查询

```
GET https://open.steamdt.com/open/cs2/v1/price/single
Headers: Authorization=Bearer {api_key}
Params: marketHashName=AK-47 | Redline (Field-Tested)
```

**速率限制**：60 次/分钟

**返回结构**：
```json
{
  "success": true,
  "data": [
    {
      "platform": "BUFF",
      "sellPrice": 202.00,
      "sellCount": 10625,
      "biddingPrice": 195.50,
      "biddingCount": 320
    },
    { "platform": "C5", "sellPrice": 206.98, ... },
    { "platform": "YOUPIN", "sellPrice": 207.97, ... },
    { "platform": "STEAM", "sellPrice": 299.63, ... }
  ]
}
```

---

## 3. Web 服务器 API

本地 Flask 服务，`http://127.0.0.1:5080`。

### AI 分析

```
POST /api/ai-analysis
Content-Type: application/json
X-DeepSeek-Api-Key: 可选，本次请求的个人 Key

{
  "context_id": "由 /api/analyze 返回的 ai_context_id",
  "length": "concise|detailed",
  "perspective": "balanced|buyer|seller"
}
```

无需登录即可调用。已登录用户按账号计额度（默认每天 100 次，`AI_DAILY_LIMIT`）；未登录访客按 IP 计额度（默认每天 100 次、每分钟 10 次，分别由 `AI_ANON_DAILY_LIMIT`、`AI_ANON_RATE_LIMIT_PER_MINUTE` 控制），全部按北京时间零点重置。相同行情的缓存报告不扣次数。免费额度耗尽后，可通过 `X-DeepSeek-Api-Key` 请求头为当前请求临时提供个人 Key；服务端不持久化该请求头。

### 3.0 长期市场机会

```
GET /api/opportunities
    ?category=overall|undervalued|supply|stable
    &price_min=0&price_max=5000
    &min_score=0&min_confidence=60
    &sort=score|confidence|price_asc|price_desc|updated
    &page=1&page_size=20
```

返回公共候选池的缓存榜单、候选数量、有效样本数、更新时间和数据新鲜度。单项包含机会分、置信度、评分分项、90/180/365 日指标、风险标签、入选理由及最近趋势。置信度低于 60 的项目会标记为数据不足。

饰品接口的 `name` 使用已核实目录中的中文展示名，`market_hash_name` 保持英文市场标识。旧机会快照在读取时会更新展示名与图片地址。`GET /api/history` 另返回 `display_name`，原始 `keyword` 保持不变，供重新查询使用；无可核实译名时保留原名。

### 3.1 首页

```
GET /
→ 返回 src/web/index.html
```

### 3.2 分析接口

```
GET /api/analyze?keyword={饰品名}&market_hash_name={可选，指定磨损}
```

`market_hash_name` 可选。若该磨损在 SteamDT 暂无报价，会自动回退到同饰品更常见的磨损（久经沙场优先），并在响应中返回 `wear_fallback: {"from": 原磨损, "to": 实际磨损}`。

**成功响应** (200)：
```json
{
  "success": true,
  "data": {
    "name": "AK-47 | 红线 (略有磨损)",
    "template_id": 1243,
    "current_price": 997.50,
    "steam_price": 1414.47,
    "discount_rate": 0.295,
    "lowest_price": 997.50,
    "avg_price_7d": 1007.00,
    "avg_price_30d": 1014.33,
    "change_7d": -0.0149,
    "change_30d": -0.0289,
    "volatility": 0.0245,
    "sell_count": 1335,
    "buy_count": 102,
    "supply_demand_ratio": 13.09,
    "total_trades_30d": 30,
    "liquidity_score": 55,
    "risk_level": "低",
    "suggestion": "适合入手",
    "summary": "当前 AK-47 | 红线 价格 ¥997.50，折扣 29.5%，风险 低，建议入手。",
    "platform_prices": [
      {
        "platform": "BUFF",
        "sell_price": 1024.00,
        "sell_count": 1140,
        "bidding_price": 0,
        "bidding_count": 0
      }
    ],
    "trend_data": [
      { "localDate": "2026-05-30", "price": 998.00 },
      { "localDate": "2026-06-05", "price": 997.50 }
    ]
  }
}
```

**错误响应** (404)：
```json
{ "success": false, "error": "未找到匹配的饰品: xxx" }
```

**错误响应** (500)：
```json
{ "success": false, "error": "API 错误信息" }
```

### 3.3 V社动向接口

```
GET /api/valve-updates
    ?limit=50&offset=0
    &source=steam_news|cs_blog|reddit
    &impact_level=high|medium|low|none
```

公开接口，无需登录。返回按抓取时间倒序的 Valve 官方动向（`steam_news` 已过滤第三方转载）。`limit` 上限 200，非法 `impact_level` 返回 400。

**成功响应** (200)：
```json
{
  "success": true,
  "data": {
    "items": [
      {
        "id": 1,
        "source": "steam_news",
        "title": "Counter-Strike 2 Update",
        "url": "https://store.steampowered.com/news/app/730/view/...",
        "summary": "Added a ping icon for dropped defuse kits. Reduced the time for AUG reload by half second.",
        "ai_analysis": "本次更新包含两项关键改动……存在不确定性。",
        "impact_level": "high",
        "score": 92,
        "tags": ["official", "update", "item", "cs2"],
        "published_at": "2026-07-29T00:38:24Z",
        "fetched_at": "2026-10-11 17:49:37"
      }
    ],
    "limit": 50,
    "offset": 0,
    "count": 1
  }
}
```

```
GET /api/valve-updates/latest
```

返回最新一条高影响（`high`）动向；无高影响记录时退回最新一条。无任何记录时 `data` 为 `null`。

**影响级别说明**

| 级别 | 含义 |
|------|------|
| `high` | 直接牵动饰品供需或交易规则：新箱子、大行动、交易规则变更、封禁潮、经济系统调整 |
| `medium` | 影响玩法热度从而间接影响需求：武器平衡、地图轮换、段位匹配、反作弊 |
| `low` | 界面、性能、本地化等弱相关改动 |
| `none` | 与饰品市场无关 |

`ai_analysis` 以 `【AI 研判不可用` 开头时，表示该条未经 DeepSeek 研判、内容为关键词规则判定，后续采集轮次会自动补算升级为真实 AI 分析。AI 研判仅供研究参考，不构成投资建议。

### 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `current_price` | float | 当前售价 (RMB) |
| `steam_price` | float | Steam 参考价 (RMB) |
| `discount_rate` | float | 折扣率，正数=比 Steam 便宜 |
| `change_7d` / `change_30d` | float | 7/30 日价格变化率 |
| `volatility` | float | 30 日价格波动率（变异系数） |
| `supply_demand_ratio` | float | 供需比，>10 供过于求 |
| `liquidity_score` | int | 流动性评分 0-100 |
| `risk_level` | str | 风险等级：`低` `中` `高` |
| `suggestion` | str | 建议：`适合入手` `观望` `不建议买入` `建议出售` |
| `trend_data` | array | 每日均价数组（前端按日聚合为图表） |
| `platform_prices` | array | SteamDT 多平台比价数据 |
