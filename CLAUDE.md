# 悠悠有品 CS2 饰品市场分析工具

## 项目简介

一款 CS2 饰品市场数据分析工具，通过调用**悠悠有品（youpin898.com）**和 **SteamDT（steamdt.com）**两个平台的 API，自动化完成饰品搜索、多平台比价、价格趋势分析、风险评估和投资建议输出。

提供两种使用界面：

- **CLI 命令行** (`src/cli.py`)：适合脚本/终端快速查询
- **Web 网页** (`src/web_server.py` + `src/web/index.html`)：浏览器可视化，含趋势图和多平台比价表格

## 技术栈

| 类别 | 选择 |
|------|------|
| 语言 | Python >= 3.11 |
| HTTP 客户端 | `requests` |
| 数据模型 | `pydantic >= 2.5` |
| CLI 渲染 | `rich`（表格、面板、颜色） |
| Web 框架 | `flask >= 3.0` |
| 前端 | 纯 HTML + JS + Chart.js CDN |
| 加密 | `pycryptodome`（RSA + AES-ECB） |
| 包管理 | `uv` |
| 构建 | `setuptools` |

## 项目结构

```
youpin-cs2-analyzer/
├── pyproject.toml                     # 项目元数据与依赖声明
├── uv.lock                            # 锁定的依赖版本
├── .gitignore
├── CLAUDE.md                          # 本文档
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
├── src/
│   ├── cli.py                         # CLI 入口（交互/单次模式）
│   ├── web_server.py                  # Web API 服务器（Flask）
│   ├── refresh_token.py               # Token 管理辅助脚本
│   ├── api/
│   │   ├── client.py                  # 悠悠有品 API 客户端
│   │   ├── steamdt.py                 # SteamDT 开放平台客户端
│   │   └── crypt.py                   # RSA+AES 加密模块
│   ├── analyzer/
│   │   └── analyzer.py                # 核心分析引擎
│   ├── models/
│   │   └── models.py                  # Pydantic 数据模型
│   └── web/
│       └── index.html                 # 前端页面（单文件）
```

## 核心功能

1. **饰品搜索** — 通过中文名/英文名模糊匹配目标饰品
2. **多平台比价** — SteamDT 聚合 BUFF/C5/HALOSKINS/YOUPIN/STEAM 五平台价格
3. **价格趋势** — 30 天历史价格走势，7/30 日均价、涨跌幅、波动率
4. **供需分析** — 在售/求购数量、供需比
5. **风险评估** — 基于趋势+供需+流动性的三维风险评级（低/中/高）
6. **投资建议** — 适合入手/观望/不建议买入/建议出售

## 环境变量

| 变量 | 说明 | 必须 |
|------|------|------|
| `YOUPIN_COOKIE` 或 `YOUPIN_TOKEN` | 悠悠有品 JWT Token（从浏览器 Cookie 获取） | **是** |
| `STEAMDT_API_KEY` | SteamDT 开放平台 API Key | 否（无则跳过多平台比价） |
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
```

## 数据来源

- **youpin898.com** — 悠悠有品平台（价格、在售、趋势数据）
- **steamdt.com** — 开放平台（多平台比价，60次/分钟速率限制）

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

悠悠有品 JWT Token 有效期约 10 天。过期后：

1. 运行 `python src/refresh_token.py --interactive`
2. 自动打开浏览器 → 登录 youpin898.com
3. Console 运行 `copy(localStorage.token)` 复制
4. 粘贴到终端 → 自动保存

## 当前状态

- [x] CLI 单次/交互分析
- [x] SteamDT 多平台比价
- [x] 30 天价格趋势 + Chart.js 图表
- [x] 供需比与流动性评分
- [x] 风险评估与投资建议
- [x] Web 可视化界面
- [x] Token 自动加载与持久化
- [ ] 单元测试
- [ ] CLI --help 参数支持
- [ ] 部署脚本
