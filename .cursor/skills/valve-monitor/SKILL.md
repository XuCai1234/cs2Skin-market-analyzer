---
name: V社动向监控
description: Monitor Valve / CS2 official developer activity (Steam news API, counter-strike.net blog, Reddit) and judge the likely impact on the CS2 skin market. Use when the user asks what Valve changed recently, wants CS2 update alerts, market-impact forecasts from official announcements, or emails about V社动向 / CS2 市场预警.
---

# V社动向监控（CS2 市场预警）

抓取 Valve 官方动向 → 去重入库 → AI 生成中文市场影响研判 → 按影响级别邮件推送。

## 快速开始

在本机项目目录运行：

```powershell
cd E:\claude项目\youpin-cs2-analyzer
$env:PYTHONIOENCODING = "utf-8"
```

> 下面的命令会自动加载项目 `.env`，不必手动导出 `DEEPSEEK_API_KEY`。
> 即使 Windows 用户环境里残留了旧 Key，`.env` 中的有效值也会生效。

### 1. 只看采集结果（不写库、不研判）

```powershell
.venv\Scripts\python.exe -m src.api.valve_monitor
```

按来源打印抓到的条数与前几条标题，用于确认数据源是否通。

### 2. 完整跑一轮（采集 + 研判 + 邮件）

```powershell
.venv\Scripts\python.exe -c "import json; from src.services.valve_monitor_service import check_updates; print(json.dumps(check_updates(), ensure_ascii=False, indent=2))"
```

返回字段：`fetched` / `inserted` / `duplicated` / `analyzed` / `repaired` / `sources` / `pending_notify` / `threshold` / `ai_used` / `ai_degraded` / `email_configured` / `email_sent` / `errors`。

其中 `ai_used` 是真正经过 DeepSeek 研判的条数，`ai_degraded` 是退化为关键词规则的条数——**`ai_degraded > 0` 就说明 Key 或网络有问题**。

### 3. 只验证邮件模板（不发信）

```powershell
.venv\Scripts\python.exe -c "import json; from src.services.valve_monitor_service import check_updates; print(json.dumps(check_updates(dry_run_email=True), ensure_ascii=False, indent=2))"
```

`dry_run_email=True` 只构建内容、不发送，也不会把记录标记为已推送。

### 4. 查已入库的动向

```powershell
# 最新 20 条
.venv\Scripts\python.exe -c "import json; from src.db import list_valve_updates; print(json.dumps(list_valve_updates(limit=20), ensure_ascii=False, indent=2))"

# 只看高影响
.venv\Scripts\python.exe -c "import json; from src.db import list_valve_updates; print(json.dumps(list_valve_updates(impact_level='high'), ensure_ascii=False, indent=2))"
```

也可以直接看 Web 接口（服务已启动时）：

- `GET /api/valve-updates?limit=20&impact_level=high`
- `GET /api/valve-updates/latest`

两个接口都是公开的，不要求登录。

## 数据源

| 来源 | 说明 | 稳定性 |
|------|------|--------|
| `steam_news` | Steam 官方 News API（appid=730），**主干**；已过滤第三方转载，只保留 Valve 官方公告 | 高，无 Key |
| `cs_blog` | counter-strike.net/news 官方博客（React SPA，回退 steamcommunity.com JSON 接口） | 中，依赖页面结构 |
| `reddit` | r/GlobalOffensive → r/cs2 Atom RSS | 中，受限流与可达性影响 |

单个来源失败不影响其他来源；采集层任何异常都返回空列表并记 `logger.warning`。

> **实测网络提示**：国内网络下 `steamcommunity.com` 与 `www.reddit.com` **通常不可达**，
> 实际往往只有 `steam_news` 可用；`api.steampowered.com` 本身也会偶发超时。
> 源整体失败后进入**阶梯冷却**（15 分钟 → 1 小时 → 上限 6 小时，任一请求成功即清零），
> 因此不会每轮都耗尽超时，也不会因一次偶发超时让主干源长时间静默。
> 若需完整三源覆盖，建议部署到网络通畅的服务器。

## 影响级别

| 级别 | 含义 |
|------|------|
| `high` | 直接牵动饰品供需或交易规则：新箱子、大行动、交易规则变更、封禁潮、经济系统调整 |
| `medium` | 影响玩法热度从而间接影响需求：武器平衡、地图轮换、段位匹配、反作弊 |
| `low` | 界面、性能、本地化等弱相关改动 |
| `none` | 与饰品市场无关 |

邮件只推送影响级别 **≥ `VALVE_MONITOR_IMPACT_THRESHOLD`**（默认 `medium`）的动向。

## 配置

在 `.env` 中设置（完整清单见 `.env.example`）：

| 变量 | 默认 | 说明 |
|------|------|------|
| `ENABLE_VALVE_MONITOR` | `false` | 是否随 Web 服务启动定时监控 |
| `VALVE_MONITOR_INTERVAL_MINUTES` | `60` | 采集间隔（小时级） |
| `VALVE_MONITOR_IMPACT_THRESHOLD` | `medium` | 触发邮件的最低影响级别 |
| `VALVE_MONITOR_AI_MODEL` | `deepseek-chat` | 研判所用模型 |
| `DEEPSEEK_API_KEY` | 空 | 未配置或失效（401）时，该条退化为关键词规则研判 |
| `VALVE_MONITOR_SOURCE_COOLDOWN_SECONDS` | `21600` | 源失败冷却上限（秒）；设 `0` 关闭冷却 |
| `SMTP_HOST` / `SMTP_PORT` | `smtp.qq.com` / `465` | 465 走 SSL，587 走 STARTTLS |
| `SMTP_USER` / `SMTP_PASS` | 空 | `SMTP_PASS` 填**授权码**，不是登录密码 |
| `MAIL_TO` | 空 | 收件人，英文逗号分隔多个 |

## 降级行为（重要）

设计上宁可少报也不误报，失败一律转成状态而不是异常：

- **`DEEPSEEK_API_KEY` 缺失或失效（如 401）**：不影响入库，`ai_analysis` 以固定前缀 `【AI 研判不可用，本条为关键词规则判定】` 开头，并计入 `ai_used` / `ai_degraded`。
- **AI 降级可自愈**：带该前缀（或旧版「规则研判：」）的行会在后续轮次自动补算，Key 恢复后升级为真实 AI 研判；每轮最多补算 3 条，避免 Key 长期失效时空转。
- **未配置 SMTP**：`email_sent=false`，`errors` 含「SMTP 未配置，跳过推送」，记录保持 `notified=0`，配置好后下一轮补发。
- **某个采集源不可用**：该来源记 0 条，其余来源正常工作，并进入阶梯冷却。
- **AI 返回非法 JSON**：丢弃 AI 结果，回退关键词规则研判。
- **单轮调度失败**：`service_heartbeats` 记 `valve_monitor=degraded`，线程不退出，下一轮重试。
- **AI 降级会上报心跳**：`ai_degraded > 0` 时心跳状态为 `degraded`，不会让人误以为看到的是 AI 研判。

## 故障排查

- **`email_sent=false` 且 `email_configured=false`**：`SMTP_HOST`/`SMTP_USER`/`SMTP_PASS`/`MAIL_TO` 有缺项。QQ 邮箱必须用授权码。
- **`ai_degraded > 0`，或分析以「【AI 研判不可用」开头**：DeepSeek Key 未配置、失效（HTTP 401）或网络不通。检查 `.env` 中的 `DEEPSEEK_API_KEY`；服务模块已会自动加载 `.env` 兜底，避免 Windows 用户环境里的旧 Key 被误用。
- **`fetched=0`**：先跑 `python -m src.api.valve_monitor` 确认是网络问题还是某个源单独挂了。
- **中文乱码**：先设 `$env:PYTHONIOENCODING = "utf-8"`。
- **重复条目**：按 `(source, external_id)` 唯一约束去重，重复采集会记 `duplicated` 而不是重复入库。

## 免责

AI 研判仅供研究参考，**不构成任何投资建议**，也不承诺涨跌。邮件正文已包含该声明。
