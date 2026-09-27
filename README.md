# CS2 饰品市场分析工具

面向 CS2 饰品的本地市场分析应用，提供价格搜索、多平台比价、历史趋势、机会评分、收藏与分析记录。项目包含 React Web 前端、Flask API、命令行工具和微信小程序客户端。

> 本项目仅用于技术研究和市场数据展示，不构成投资、交易或收益承诺。饰品价格波动较大，请自行核验数据并承担决策风险。

## 功能

- 饰品搜索、中文名称匹配与图片展示
- SteamDT 多平台价格、挂单和历史趋势分析
- 折扣率、波动率、流动性和供需指标
- 长期市场机会评分与风险标签
- DeepSeek AI 辅助分析（可选）
- 用户注册、收藏、搜索历史与管理后台
- Web、CLI 和微信小程序客户端
- SQLite 持久化与 Docker Compose 部署

## 技术栈

- 后端：Python 3.11、Flask、Pydantic、SQLite
- 前端：React 19、TypeScript、Vite、Tailwind CSS、Chart.js
- 部署：Docker、Gunicorn、Nginx
- 小程序：原生微信小程序 + TypeScript

## 快速开始

### Docker Compose

需要安装 Docker，并准备 SteamDT API Key。

```powershell
Copy-Item .env.example .env
```

编辑 `.env`，至少填写：

```dotenv
STEAMDT_API_KEY=your_key_here
```

然后启动：

```powershell
docker compose up --build -d
```

访问 `http://127.0.0.1:5080`。运行数据保存在本地 `data/`，该目录不会提交到 Git。

### 本机开发

需要 Python 3.11+、[uv](https://docs.astral.sh/uv/) 和 Node.js 24+。

```powershell
Copy-Item .env.example .env
uv sync

Set-Location frontend
npm ci
npm run build
Set-Location ..

uv run python -m src.web_server
```

前后端分离开发时，在一个终端启动 Flask，另一个终端运行：

```powershell
Set-Location frontend
npm run dev
```

Vite 会把 `/api` 请求代理到 `http://127.0.0.1:5080`。

### CLI

```powershell
uv run python -m src.cli "AK-47 | 红线"
```

不传饰品名时会进入交互模式。

## 配置

| 环境变量 | 必需 | 说明 |
| --- | --- | --- |
| `STEAMDT_API_KEY` | 推荐 | SteamDT 开放平台凭证；多平台行情和历史数据需要它 |
| `DEEPSEEK_API_KEY` | 否 | 启用 AI 辅助分析 |
| `SECRET_KEY` | 生产必需 | Flask Session 签名密钥；应使用独立的长随机值 |
| `YOUPIN_COOKIE` | 否 | 旧版悠悠有品数据源凭证；不要提交或分享 |
| `DATABASE_URL` | 否 | 默认 `sqlite:///data/app.db` |
| `ENABLE_PRICE_COLLECTOR` | 否 | 是否启用价格采集任务 |
| `ENABLE_OPPORTUNITY_COLLECTOR` | 否 | 是否启用机会榜采集任务 |
| `ENABLE_YOUPIN_SOURCE` | 否 | 是否允许使用旧版悠悠有品数据源 |
| `SESSION_COOKIE_SECURE` | 否 | HTTPS 部署时设为 `true` |
| `AI_DAILY_LIMIT` | 否 | 每个登录用户每日免费 AI 次数，默认 `100` |
| `AI_RATE_LIMIT_PER_MINUTE` | 否 | 每账号每分钟 AI 请求上限，默认 `5` |
| `AI_MAX_CONCURRENCY` | 否 | 全站同时执行的 AI 请求数，默认 `2` |
| `AI_CACHE_TTL_SECONDS` | 否 | AI 报告缓存时间，默认 6 小时 |
| `REGISTER_RATE_LIMIT` | 否 | 同一 IP 在注册窗口内的尝试次数，默认 `5` |

完整示例见 [`.env.example`](.env.example)。`.env`、数据库和本地密钥均已被 `.gitignore` 排除。

AI 分析要求登录。每个账号默认每天可使用站点 DeepSeek Key 分析 100 次，按北京时间零点重置；缓存命中不扣次数，失败调用会退回额度。额度耗尽后，用户可以为单次请求临时提供自己的 DeepSeek API Key，该 Key 不写入数据库或浏览器持久化存储。

## 测试与检查

```powershell
uv run --with pytest pytest -q

Set-Location frontend
npm run lint
npm run build
```

## 项目结构

```text
src/          Flask API、分析逻辑、数据采集与 CLI
frontend/     React Web 前端
miniprogram/  微信小程序客户端
tests/        Python 测试
resources/    饰品目录、图片映射与种子数据
docs/         架构、API、路线图和部署文档
deploy/       Nginx 等部署配置
```

进一步阅读：

- [架构说明](docs/architecture.md)
- [API 文档](docs/api.md)
- [开发记录](DEVELOPMENT.md)
- [服务器部署](docs/server-deployment.md)
- [微信小程序](miniprogram/README.md)

## 数据来源与合规说明

- SteamDT 数据需通过其开放平台凭证访问，请遵守对应服务条款和限流要求。
- 旧版悠悠有品数据源依赖非公开客户端接口，可能随时失效，也可能受到平台协议限制；公开部署前应取得授权或禁用、移除该数据源。
- `frontend/public/skins/` 中的饰品图片源自 Valve/Steam 托管资源。详细来源及权利说明见 [`resources/CS2_IMAGE_SOURCES.md`](resources/CS2_IMAGE_SOURCES.md)。
- 本项目与 Valve、Steam、Counter-Strike、悠悠有品、SteamDT、DeepSeek 均无隶属或官方合作关系；相关名称、商标和素材归各自权利人所有。
- 请勿提交 `.env`、Cookie、API Key、数据库、用户数据或真实小程序 AppID。

## 许可证

当前仓库尚未附带开源许可证。代码可见不代表获得复制、修改或分发许可；第三方数据、商标和图片也不因本仓库公开而获得重新授权。
