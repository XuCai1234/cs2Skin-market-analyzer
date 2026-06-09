# 悠悠有品 CS2 饰品分析 — 开发全记录

## 时间线总览

| 日期 | 阶段 | 核心产出 |
|------|------|---------|
| 初始 | V1 | CLI 分析工具 + Flask Web 基础 + SteamDT 比价 |
| 2026-06-06 | V2 | 暗色电竞风网页 + 搜索补全 + DeepSeek AI 分析 |
| 2026-06-08 | V3 | 真实市场分析 — AI Prompt 重构 + 价格分层 + 趋势形态识别 |
| 2026-06-08 | V4 | 用户系统 + 收藏 + 历史 + 安全加固 |
| 2026-06-08 | V5 | 管理后台 + Docker 部署 + GitHub 推送 |
| 2026-06-10 | 修复 | Token 过期更新 + 文档完善 |

---

## V1：项目基础（已有）

**Git commit:** `7aca298`

### 功能
- CLI 单次/交互查询：`python -m src.cli "AK-47 | 红线"`
- 悠悠有品 API 封装（AES+RSA 加密、UK 令牌、PC/Android 平台切换）
- SteamDT 多平台比价（BUFF/C5/HALOSKINS/YOUPIN/STEAM）
- Flask Web 服务器（`/api/analyze` + 静态文件）
- Chart.js 30 日价格走势图
- Pydantic v2 数据模型
- Rich CLI 渲染（表格/面板/颜色）

### 文件
```
src/
├── cli.py              # CLI 入口
├── web_server.py       # Flask 服务器
├── refresh_token.py    # Token 管理
├── api/
│   ├── client.py       # 悠悠有品 API 客户端
│   ├── steamdt.py      # SteamDT 客户端
│   └── crypt.py        # RSA+AES 加密
├── analyzer/
│   ├── analyzer.py     # 核心分析引擎
│   ├── scoring.py      # 评分函数
│   └── util.py         # 工具函数
├── models/
│   └── models.py       # Pydantic 数据模型
└── web/
    ├── index.html      # 前端页面
    └── (style.css, app.js 内联)
```

---

## V2：暗色电竞风网页 + 搜索补全 + AI（2026-06-06）

**Git commit:** `7aca298`

### 前端重构（暗色电竞风）
- 设计灵感：CS2 电竞主题，深黑底 `#06060a` + 霓虹青/品红/紫渐变
- 字体：Rajdhani（标题）+ Inter（正文）Google Fonts CDN
- 粒子背景 Canvas（60 个紫色粒子 + 近距离连线）
- 卡片 hover 上浮 + 顶部渐变光线
- 按钮紫色渐变 + hover 辉光动画
- 入场动画：卡片依次 fadeInUp，staggered delay
- 响应式适配移动端

**文件变更：** `src/web/index.html` `src/web/style.css` `src/web/app.js`（拆分为三个独立文件）

### 搜索自动补全
- 后端新增 `GET /api/suggest?keyword=awp` 端点
- 前端 300ms 防抖输入 → 异步拉取 → 渲染下拉列表
- 键盘导航：↑↓ 切换 / Enter 确认 / Esc 关闭
- 点击外部关闭
- 搜索框 `z-index: 200` 始终可点击，下拉面板 `z-index: 300`
- 下拉面板 max-height 400px 独立滚动
- 匹配文字高亮青色显示

### 客户端 DeepSeek AI 分析
- 用户自备 DeepSeek API Key，存储于浏览器 `localStorage`
- API Key 跟随用户账号隔离：`deepseek_api_key_<uid>`
- 前端直连 `api.deepseek.com`（CORS 支持），不经过后端中转
- SSE 流式读取 + 打字机效果渲染
- 模型：`deepseek-chat`，`max_tokens: 800`，`temperature: 0.7`
- AI 报告开关 checkbox（默认开启，刷新保持）

### Bug 修复
- z-index 层叠混乱 → 搜索框/下拉/结果分离 z-index 架构
- `overflow: hidden` 下拉面板被裁切 → 移除父容器 `overflow: hidden`
- `PriceTrendResponse` null 值崩溃 → `field_validator` 兜底 + 入口拦截
- `app_version` 过低导致 85100 错误 → 自动重试 `_bump_version`
- 图表过于复杂 → 回退为简洁单线+填充

---

## V3：真实市场分析（2026-06-08）

**Git commit:** `555841d`

### AI Prompt 重构
**旧版**：把已有数据喂给 AI 复述一遍

**新版**：市场快照 + 六部分结构化分析要求
```
【市场快照】
- 饰品信息 / 价格快照 / 供需数据 / 在售分层 / 多平台比价 / 趋势形态

分析要求：
1. 价格定位  2. 趋势判断  3. 供需格局
4. 跨平台套利  5. 风险预警  6. 操作建议
```

### 后端数据增强
- `discount_level` — 深度折扣 / 正常折扣 / 溢价
- `price_tiers` — 前 20 条在售列表，等分 5 档价格分层
- `trend_pattern` — 持续上涨/震荡上行/横盘震荡/筑底横盘/持续下跌……
- `multi_platform_spread` — 最低/最高平台名及价差百分比
- 参数 `max_tokens` 升至 1200，`temperature` 降至 0.5

### 图表优化（后回退）
- 7 日均线叠加（金线虚线）
- 涨跌分段着色（`segment.borderColor`）
- 极值点标记（红高点/绿低点）
- 十字准线插件（`Chart.register`）
- 双 Y 轴（左右价格/涨跌幅%）
- 日涨跌柱状图
- 后因 API 只有 ~7 天数据回退

**文件变更：** `src/analyzer/analyzer.py` `src/models/models.py` `src/web/app.js` `src/web_server.py`

---

## V4：用户系统 + 收藏 + 历史（2026-06-08）

**Git commit:** `555841d`

### 数据库（SQLite）
```
表结构：
- users (id, username, password_hash, is_admin, created_at)
- search_history (id, user_id, keyword, result_json, created_at)
- favorites (id, user_id, template_id, name, current_price, steam_price, added_at)
- price_snapshots (id, template_id, price, captured_at)
```

**文件：** `src/db.py` — 数据库初始化 + 全部 CRUD 操作

### 用户认证
- Flask Blueprint `/api/auth/`
- 注册 `/register` — 用户名≥2 字符，密码≥4 字符
- 登录 `/login` — werkzeug `scrypt` 哈希验证
- 登出 `/logout` — 清除 session
- 获取当前用户 `/me`
- `@login_required` 装饰器
- Session 配置：`HttpOnly` + `SameSite=Lax` + 24h 过期

**文件：** `src/auth.py`

### 收藏功能
- 分析结果页 "⭐ 收藏" 按钮（已收藏 "★ 已收藏"）
- 侧边栏收藏面板（与历史记录同风格）
- 点击收藏商品直接填入搜索框并触发分析
- API：`GET/POST/DELETE /api/favorites`，`GET /check/<tid>`

### 历史记录
- 每次搜索自动保存到 SQLite
- 同一用户+同一关键词去重（保留最新）
- 最近 50 条倒序展示
- 点击历史项重新分析

### 安全加固
- `app.secret_key` — 随机 32 字节
- CSP 安全头：限制脚本/样式/字体/连接来源
- `X-Frame-Options: DENY` — 防点击劫持
- `X-Content-Type-Options: nosniff`
- `X-XSS-Protection: 1; mode=block`
- `Referrer-Policy: strict-origin-when-cross-origin`
- 全局 IP 速率限制：120 请求/分钟
- 认证接口速率限制：30 次/分钟
- `data/` 目录已 gitignore

### API Key 隔离
- `localStorage` key 从 `deepseek_api_key` 改为 `deepseek_api_key_<uid>`
- 退出登录时隐藏 API Key 区域
- 注册新账号不会看到旧账号的 Key

---

## V5：管理后台 + Docker 部署（2026-06-08）

**Git commit:** `555841d`

### 管理后台（`/admin`）
- 管理员登录页（暗色电竞风）
- 统计数据：总用户数 / 总搜索次数 / 总收藏数
- 用户列表：ID / 用户名 / 注册时间 / 搜索次数 / 收藏数 / 角色 / 删除
- 管理员不能删除自己
- 用户 `is_admin` 字段手动在 SQLite 中标记

**文件：** `src/admin.py` `src/web/admin.html` `src/web/admin_login.html`

### Docker 部署
```
Dockerfile         — Python 3.11-slim + pip + gunicorn
docker-compose.yml — web 服务 + 环境变量 + data 卷持久化
Procfile           — Railway/Render 自动识别
requirements.txt   — pip 依赖
runtime.txt        — Python 版本声明
.dockerignore      — 排除 data/ .git/ .env 等
.env.example       — 环境变量模板
```

### 配置改造
- `host: 127.0.0.1` → `0.0.0.0`（外网可访问）
- `port: 5080` → `os.environ.get("PORT", 5080)` — 环境变量控制
- 启动时加载 `_ensure_keys()` 并注册所有 Blueprint

---

## 修复记录

### Token 过期（2026-06-10）
- 84103 错误 = JWT Token 过期
- 用户手动浏览器登录 youpin898.com 获取新 Token
- 更新 `settings.local.json`

### App 版本过低（2026-06-10）
- 85100 错误 = `App-Version` header 太旧
- 新增 `_bump_version()` 函数，自动增加版本号重试
- 但最终发现：**Flask 多线程与 Python 第三方直连的环境变量同步存在问题**

### 搜索功能异常
- `python -m src.web_server` 运行时标准输出/错误编码乱码
- Flask test_client 内联测试正常 → 说明是进程间环境变量传播问题
- `PYTHONIOENCODING=utf-8` 必须显式设置

---

## 技术栈总览

| 层 | 技术 |
|----|------|
| 后端框架 | Flask 3.0 + Gunicorn |
| 数据库 | SQLite（4 张表） |
| 密码哈希 | werkzeug `scrypt` |
| 数据模型 | Pydantic v2 |
| HTTP 客户端 | `requests` |
| 加密 | `pycryptodome`（RSA + AES-ECB） |
| AI | DeepSeek Chat API（客户端直连） |
| 前端 | 纯 HTML + JS + Chart.js 4.4 CDN |
| 字体 | Inter + Rajdhani (Google Fonts) |
| 包管理 | `uv` |
| 构建 | `setuptools` |
| 部署 | Docker + Gunicorn + Procfile |

## 项目文件树（最终态）

```
youpin-cs2-analyzer/
├── CLAUDE.md                         # 项目文档
├── DEVELOPMENT.md                    # 本文档
├── Dockerfile                        # Docker 镜像构建
├── docker-compose.yml                # Docker Compose 配置
├── Procfile                          # Railway/Render 部署
├── pyproject.toml                    # 项目元数据与依赖
├── uv.lock                           # 锁定依赖版本
├── requirements.txt                  # pip 依赖
├── runtime.txt                       # Python 版本
├── .env.example                      # 环境变量模板
├── .gitignore
├── .dockerignore
├── docs/
│   ├── architecture.md
│   ├── roadmap.md
│   └── api.md
├── .cursor/skills/youpin-analyzer/SKILL.md
├── .claude/settings.local.json       # 本地密钥（不提交）
├── data/
│   └── app.db                        # SQLite 数据库
├── src/
│   ├── __init__.py
│   ├── cli.py                        # CLI 入口
│   ├── web_server.py                 # Flask 主入口
│   ├── refresh_token.py              # Token 管理
│   ├── db.py                         # 数据库模块
│   ├── auth.py                       # 用户认证蓝图
│   ├── admin.py                      # 管理后台蓝图
│   ├── scheduler.py                  # 定时价格快照
│   ├── api/
│   │   ├── __init__.py
│   │   ├── client.py                 # 悠悠有品 API 客户端
│   │   ├── steamdt.py                # SteamDT 客户端
│   │   └── crypt.py                  # RSA+AES 加密
│   ├── analyzer/
│   │   ├── __init__.py
│   │   ├── analyzer.py               # 核心分析引擎
│   │   ├── scoring.py                # 评分函数
│   │   └── util.py                   # 工具函数
│   ├── models/
│   │   ├── __init__.py
│   │   └── models.py                 # Pydantic 数据模型
│   └── web/
│       ├── index.html                # 主页
│       ├── style.css                 # 暗色电竞风样式
│       ├── app.js                    # 前端逻辑
│       ├── admin.html                # 管理后台页面
│       └── admin_login.html          # 管理员登录页
```

## Git 提交记录

```
9b287f9 docs: 更新 CLAUDE.md
c537214 fix: Dockerfile 改用 pip + .env.example + rich 依赖
555841d feat: V4+V5 — 用户系统 + 收藏 + 历史 + AI开关 + 管理后台 + Docker部署
7aca298 feat: V2 — 暗色电竞风网页 + 搜索补全 + 客户端 DeepSeek AI 分析
```

---

## 已知问题与待办

- [ ] **Token 过期** — 悠悠有品 JWT 有效期约 10 天，过期后需手动更新
- [ ] **单元测试** — 覆盖率为 0，需补充 pytest
- [ ] **HTTPS 部署** — 需 Nginx/Caddy 反向代理 + Let's Encrypt 证书
- [ ] **GitHub Actions CI/CD** — 自动构建 Docker 镜像
- [ ] **多饰品对比** — 同时分析 2-4 个饰品
- [ ] **价格预警通知** — 设定目标价，跌破/涨到时推送
- [ ] **WebSocket 实时更新** — 秒级价格变化推送
