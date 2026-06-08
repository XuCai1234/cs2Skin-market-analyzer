# 架构设计

## 整体架构

```
                    ┌──────────────────────────────────┐
                    │           用户界面层              │
                    ├──────────────┬───────────────────┤
                    │   CLI (终端)  │   Web (浏览器)     │
                    │   src/cli.py  │   src/web/index.html│
                    └──────┬───────┴──────┬────────────┘
                           │              │
                    ┌──────┴──────┬───────┴────────────┐
                    │          控制器 / API 层          │
                    ├─────────────┬─────────────────────┤
                    │  cli.py     │   web_server.py     │
                    │  (直接调用)  │   (Flask HTTP)      │
                    └──────┬──────┴──────┬──────────────┘
                           │              │
                    ┌──────┴──────────────┴──────────┐
                    │        业务逻辑层               │
                    ├─────────────────────────────────┤
                    │       SkinAnalyzer              │
                    │    (src/analyzer/analyzer.py)   │
                    │  搜索→计算→评分→建议             │
                    └──────┬──────────────────────────┘
                           │
           ┌───────────────┼───────────────┐
           │               │               │
    ┌──────┴──────┐ ┌──────┴──────┐ ┌─────┴──────────┐
    │ YouPinClient│ │SteamDTClient│ │    models.py   │
    │ (悠悠有品API)│ │(SteamDT API)│ │  (Pydantic     │
    │ + crypt.py  │ │             │ │   数据模型)     │
    └──────┬──────┘ └──────┬──────┘ └────────────────┘
           │               │
    ┌──────┴──────┐ ┌──────┴──────┐
    │ youpin898   │ │ steamdt.com │
    │ .com        │ │             │
    └─────────────┘ └─────────────┘
```

## 分层职责

### 1. 表现层（CLI + Web）

| 文件 | 职责 |
|------|------|
| `src/cli.py` | 终端交互：banner、单次查询、REPL 模式、结果渲染 |
| `src/web/index.html` | 浏览器 UI：搜索框、卡片网格、趋势图表（Chart.js）、比价表格 |

### 2. API 层

| 文件 | 职责 |
|------|------|
| `src/web_server.py` | Flask Web 服务：`/api/analyze` 端点、密钥加载、JSON 序列化 |

### 3. 业务逻辑层

| 文件 | 职责 |
|------|------|
| `src/analyzer/analyzer.py` | 核心分析流程：搜索匹配 → 调用 API → 统计计算 → 评分决策 |

核心流程 `analyze(keywords)`：
```
搜索饰品 → 选择最佳匹配 → 获取SteamDT比价 → 获取最低价
→ 获取在售总数 → 获取30天趋势 → 计算折扣率/均价/涨跌幅
→ 计算波动率 → 计算供需比 → 评分流动性 → 判断风险 → 生成建议
```

### 4. 基础设施层

| 文件 | 职责 |
|------|------|
| `src/api/client.py` | 悠悠有品 HTTP 客户端：加密握手、设备指纹、重试、平台切换 |
| `src/api/steamdt.py` | SteamDT HTTP 客户端：单品价格查询、错误处理、限流重试 |
| `src/api/crypt.py` | RSA + AES-ECB 加密：用于悠悠有品 `/api/deviceW2` 握手 |

### 5. 数据模型层

| 文件 | 职责 |
|------|------|
| `src/models/models.py` | Pydantic v2 模型：API 请求响应结构、分析结果结构、枚举类型 |

## 数据流

### 一次分析请求的完整数据流

```
用户输入 "AK-47 红线"
  │
  ▼
1. SkinAnalyzer.analyze()
  │
  ├─ 2. YouPinClient.search("AK-47 红线")
  │     └─ POST /api/homepage/pc/goods/market/querySaleTemplate
  │        → SaleTemplate[] (id, name, price, steamPrice, commodityHashName, ...)
  │
  ├─ 3. _select_template()  模糊匹配最佳结果
  │
  ├─ 4. SteamDTClient.get_price_single(commodityHashName)  [可选，需 Key]
  │     └─ GET /open/cs2/v1/price/single?marketHashName=...
  │        → PlatformPrice[] (platform, sellPrice, sellCount, biddingPrice, ...)
  │
  ├─ 5. YouPinClient.get_lowest_price(templateId)
  │     └─ POST /api/homepage/pc/goods/market/queryOnSaleCommodityList
  │        → OnSaleItem[] → min(price)
  │
  ├─ 6. YouPinClient.get_price_trend(templateId)
  │     └─ POST /api/youpin/price/trend/data
  │        → TradeDataPoint[] (localDate, price)
  │
  └─ 7. 统计计算
        ├─ 折扣率 = 1 - current / steam
        ├─ 7/30日均价 = mean(prices[:N])
        ├─ 涨跌幅 = (last - first) / first
        ├─ 波动率 = stdev(prices) / mean(prices)
        ├─ 供需比 = sellCount / max(buyCount, 1)
        ├─ 流动性 = f(订单量, 交易日样本)
        ├─ 风险 = f(涨跌, 供需比, 流动性)
        └─ 建议 = f(风险, 折扣, 涨幅, 流动性)
           → AnalysisResult
              ├─ CLI: → print_result()
              └─ Web: → JSON → render()
```

## 关键设计决策

### 安全权衡
- **AES-ECB**：悠悠有品 API 协议决定，非项目自主选择。仅用于 `/api/deviceW2` 的短期握手
- **Token 持久化**：存储在 `.claude/settings.local.json`，已被 `.gitignore` 排除，不提交 git

### 性能权衡
- **单次请求聚合**：一次分析 = 4 次 API 调用（搜索+比价+最低价+趋势），约 3-8 秒
- **无缓存**：每次分析实时请求，保证数据新鲜
- **SteamDT 限流**：60次/分钟，当前远未触及

### 前端权衡
- **单文件 HTML**：无需构建工具，双击开箱即用
- **Chart.js CDN**：从 jsdelivr 加载，离线环境需要替换
- **移动端适配**：响应式 CSS，600px 断点
