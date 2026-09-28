# 悠悠有品 CS2 饰品市场分析工具

## 项目简介

一款 CS2 饰品市场数据分析工具。以 **SteamDT（steamdt.com）** API 作为核心行情来源，结合本地饰品目录和 SQLite 历史数据库，自动完成饰品搜索、多平台比价、价格趋势分析、风险评估和 AI 投资建议输出。**悠悠有品（youpin898.com）**仅作为可选的中文搜索和商品 ID 映射来源。

提供三种使用界面：

- **CLI 命令行** (`src/cli.py`)：适合脚本/终端快速查询
- **Web 网页** (`src/web_server.py` + `src/web/`)：浏览器可视化，暗色电竞风
- **管理员后台** (`/admin`)：用户治理、业务统计、采集健康和操作审计

## 技术栈

| 类别 | 选择 |
|------|------|
| 语言 | Python >= 3.11 |
| HTTP 客户端 | `requests` |
| 数据模型 | `pydantic >= 2.5` |
| CLI 渲染 | `rich`（表格、面板、颜色） |
| Web 框架 | `flask >= 3.0` |
| 数据库 | SQLite |
| 前端 | 纯 HTML + JS + Chart.js CDN |
| 加密 | `pycryptodome`（RSA + AES-ECB） |
| AI | DeepSeek Chat API（客户端直连） |
| 部署 | Docker + Gunicorn |
| 包管理 | `uv` |
| 构建 | `setuptools` |

## 项目结构

```
youpin-cs2-analyzer/
├── pyproject.toml                     # 项目元数据与依赖声明
├── uv.lock                            # 锁定的依赖版本
├── .gitignore
├── CLAUDE.md                          # 本文档
├── Dockerfile                         # Docker 镜像构建
├── docker-compose.yml                 # Docker Compose 配置
├── Procfile                           # Railway/Render 部署
├── requirements.txt                   # pip 依赖
├── runtime.txt                        # Python 版本声明
├── .env.example                       # 环境变量模板
├── docs/
│   ├── architecture.md                # 架构与数据流
│   ├── roadmap.md                     # 路线图与进度
│   └── api.md                         # API 接口文档
├── .cursor/
│   └── skills/
│       └── youpin-analyzer/
│           └── SKILL.md               # Cursor/Claude Code Skill 描述
├── .claude/
│   └── settings.local.json            # 本地密钥（不提交）
├── data/
│   └── app.db                         # SQLite 数据库（自动创建）
├── src/
│   ├── cli.py                         # CLI 入口（交互/单次模式）
│   ├── web_server.py                  # Web API 服务器（Flask 主入口）
│   ├── refresh_token.py               # Token 管理辅助脚本
│   ├── db.py                          # 数据库初始化 + CRUD 操作
│   ├── auth.py                        # 用户认证蓝图（注册/登录/登出）
│   ├── admin.py                       # 管理后台蓝图（用户管理/统计）
│   ├── scheduler.py                   # 后台定时任务（价格快照）
│   ├── api/
│   │   ├── client.py                  # 悠悠有品 API 客户端
│   │   ├── steamdt.py                 # SteamDT 开放平台客户端
│   │   └── crypt.py                   # RSA+AES 加密模块
│   ├── analyzer/
│   │   ├── analyzer.py                # 核心分析引擎
│   │   ├── scoring.py                 # 评分函数（风险/建议）
│   │   └── util.py                    # 通用工具（名称标准化等）
│   ├── models/
│   │   └── models.py                  # Pydantic 数据模型
│   └── web/
│       ├── index.html                 # 主页
│       ├── style.css                  # 暗色电竞风样式
│       ├── app.js                     # 前端逻辑（搜索/图表/AI）
│       ├── admin.html                 # 管理后台页面
│       └── admin_login.html           # 管理员登录页
```

## API 路由

### 前端页面
| 路由 | 方法 | 说明 |
|------|------|------|
| `/` | GET | 主页 |
| `/static/<file>` | GET | 静态文件 |
| `/admin/` | GET | 管理后台（需管理员权限） |

### 饰品数据
| 路由 | 方法 | 说明 |
|------|------|------|
| `/api/suggest?keyword=` | GET | 搜索建议（自动补全） |
| `/api/analyze?keyword=` | GET | 完整分析数据 |

### 用户认证
| 路由 | 方法 | 说明 |
|------|------|------|
| `/api/auth/register` | POST | `{username, password}` 注册 |
| `/api/auth/login` | POST | `{username, password}` 登录 |
| `/api/auth/logout` | POST | 登出 |
| `/api/auth/password` | POST | 修改当前用户密码 |
| `/api/auth/me` | GET | 当前用户信息 |

### 收藏
| 路由 | 方法 | 说明 |
|------|------|------|
| `/api/favorites` | GET | 收藏列表 |
| `/api/favorites` | POST | `{template_id, name, ...}` 添加 |
| `/api/favorites/<tid>` | DELETE | 取消收藏 |
| `/api/favorites/check/<tid>` | GET | 是否已收藏 |

### 历史记录
| 路由 | 方法 | 说明 |
|------|------|------|
| `/api/history` | GET | 搜索历史（去重，最近50条） |

### 管理后台 API
| 路由 | 方法 | 说明 |
|------|------|------|
| `/admin/api/session` | GET | 管理员身份与 CSRF Token |
| `/admin/api/overview` | GET | 业务概览和趋势 |
| `/admin/api/users` | GET | 分页、搜索和筛选用户 |
| `/admin/api/users/<id>/status` | PATCH | 封禁或解封用户 |
| `/admin/api/users/<id>/reset-password` | POST | 生成一次性临时密码 |
| `/admin/api/users/<id>` | DELETE | 高级物理删除 |
| `/admin/api/health` | GET | 数据库、采集器和任务健康状态 |
| `/admin/api/audit` | GET | 管理操作审计日志 |
| `/admin/api/stats` | GET | 旧版兼容统计接口 |

## 核心功能

1. **饰品搜索** — 通过中文名/英文名模糊匹配目标饰品，实时自动补全下拉列表
2. **多平台比价** — SteamDT 聚合 BUFF/C5/HALOSKINS/YOUPIN/STEAM 五平台价格
3. **价格趋势** — 最多 365 天历史价格走势图表（Chart.js），7/30 日均价、涨跌幅、波动率
4. **供需分析** — 在售/求购数量、供需比、在售价格分层
5. **风险评估** — 基于趋势+供需+流动性的三维风险评级（低/中/高）
6. **投资建议** — 适合入手/观望/不建议买入/建议出售
7. **AI 分析报告** — DeepSeek Chat 实时生成专业行情分析（可开关）
8. **用户系统** — 注册/登录/登出，多用户隔离
9. **收藏管理** — 收藏商品，点击快速分析
10. **搜索历史** — 去重保存，侧边栏快速回顾
11. **管理后台** — 管理员查看用户和数据统计

## 环境变量

| 变量 | 说明 | 必须 |
|------|------|------|
| `YOUPIN_COOKIE` 或 `YOUPIN_TOKEN` | 悠悠有品 JWT Token；仅用于可选中文搜索和商品 ID 映射 | 否 |
| `ENABLE_YOUPIN_SOURCE` | 是否启用可选悠悠数据源（默认 `true`，仍需配置 Token） | 否 |
| `STEAMDT_API_KEY` | SteamDT 开放平台 API Key；核心行情分析必需 | **是** |
| `STEAMDT_PRICE_CACHE_TTL_SECONDS` | SteamDT 实时价格进程内缓存时间（默认 30 秒） | 否 |
| `ENABLE_PRICE_COLLECTOR` | 是否启用后台价格采集（默认 `false`） | 否 |
| `PRICE_COLLECTION_INTERVAL_MINUTES` | 后台价格采集间隔（默认 60 分钟） | 否 |
| `PORT` | Web 端口（默认 5080） | 否 |
| `PYTHONIOENCODING` | 设为 `utf-8` 避免 Windows 控制台乱码 | Windows 推荐 |

> Token 会自动从 `.claude/settings.local.json` 读取，也支持环境变量直接设置。

## 常用命令

```bash
# CLI 单次分析
cd E:\claude项目\youpin-cs2-analyzer
$env:PYTHONIOENCODING = "utf-8"
python -m src.cli "AK-47 | 红线 (崭新出厂)"

# CLI 交互模式
python -m src.cli

# 启动 Web 服务器（自动打开浏览器）
python -m src.web_server

# Token 管理（过期后更新）
python src/refresh_token.py --interactive

# 安装依赖
uv sync

# ── Docker 部署 ──

# 构建镜像
docker build -t youpin-analyzer .

# 运行容器
docker run -d -p 5080:5080 \
  -e YOUPIN_COOKIE="eyJ..." \
  -e STEAMDT_API_KEY="16f9..." \
  -v $(pwd)/data:/app/data \
  --name youpin-app \
  youpin-analyzer

# Docker Compose
cp .env.example .env  # 编辑 .env 填入真实值
docker-compose up -d

# 创建管理员
docker exec -it youpin-app python -c "
import sqlite3; from werkzeug.security import generate_password_hash
db = sqlite3.connect('/app/data/app.db')
pw = generate_password_hash('你的密码')
try: db.execute('INSERT INTO users (username,password_hash,is_admin) VALUES (?,?,1)', ('admin', pw))
except: db.execute('UPDATE users SET is_admin=1 WHERE username=?', ('admin',))
db.commit(); db.close()
"
# 然后访问 http://你的IP:5080/admin/ 管理员登录
```

## 数据来源

- **本地饰品目录** — `resources/cs2_item_catalog.json`，用于中英文名称、磨损和图片匹配，不包含实时价格
- **steamdt.com** — 核心行情来源，提供多平台实时价格和最多一年日 K 线历史；数据会按需写入本地 SQLite
- **youpin898.com** — 可选来源，仅用于中文搜索补全和悠悠商品 ID 映射；故障不影响核心行情分析
- **Steam 市场公开搜索** — 本地目录和悠悠搜索无结果时，用于解析 `market_hash_name`
- **api.deepseek.com** — DeepSeek AI（客户端直连，用户自备 Key），只负责分析报告，不提供原始行情

## 密钥管理

密钥存储在 `.claude/settings.local.json`（已 gitignore），格式：

```json
{
  "env": {
    "YOUPIN_COOKIE": "eyJ...",
    "STEAMDT_API_KEY": "16f9..."
  }
}
```

### Token 过期处理

仅在启用悠悠可选数据源时需要维护 JWT Token。Token 过期后：

1. 运行 `python src/refresh_token.py --interactive`
2. 自动打开浏览器 → 登录 youpin898.com
3. Console 运行 `copy(localStorage.token)` 复制
4. 粘贴到终端 → 自动保存

## 安全措施

- 密码使用 werkzeug `scrypt` 哈希存储
- Session cookie 设置 `HttpOnly` + `SameSite=Lax`
- 全局 IP 速率限制（120 请求/分钟）
- 认证接口速率限制（30 次/分钟）
- CSP 安全头（限制脚本/样式/连接来源）
- `X-Frame-Options: DENY` — 防止点击劫持
- `X-Content-Type-Options: nosniff`
- API Key 跟随用户账号隔离存储（localStorage）
- 数据目录已 gitignore

## 当前状态

- [x] CLI 单次/交互分析
- [x] SteamDT 多平台比价
- [x] 最多 365 天价格趋势 + Chart.js 图表
- [x] 供需比与流动性评分
- [x] 风险评估与投资建议
- [x] Web 可视化界面（暗色电竞风）
- [x] Token 自动加载与持久化
- [x] 搜索自动补全下拉列表
- [x] AI 分析报告（DeepSeek Chat，流式输出，可开关）
- [x] 用户注册/登录系统
- [x] 收藏商品管理
- [x] 搜索历史记录（去重）
- [x] 管理后台（用户管理/统计）
- [x] Docker 部署支持
- [ ] 单元测试
- [ ] HTTPS 部署配置
- [ ] GitHub Actions CI/CD
