# DeepSeek Harness 项目交接（2026-10-08）

## 给接手代理的第一条指令

先读项目根目录 `AGENTS.md`，并在执行命令、改文件、操作 Git、Docker 或 SSH 前，向用户确认“本机”还是“服务器”。本次交接仅检查并写入 **Windows 本机项目** `E:\claude项目\youpin-cs2-analyzer`，没有访问或验证服务器。不要把本机状态当成线上状态。

“DeepSeek Harness”在本次对话中指接手项目的代理运行环境；仓库里的 `src/ai/analyzer.py` 则是产品调用 DeepSeek API 生成分析文案的功能，两者不是同一组件。目前没有发现专门的 Harness 配置或迁移任务定义。接手后先让用户说明具体要继续的任务。

## 项目现状

- 产品：CS2 饰品行情分析。SteamDT 是主要行情来源；悠悠有品接口用于可选搜索和商品映射。提供 React Web、Flask API、CLI、原生微信小程序和管理后台。
- 后端入口：`src/web_server.py`；Gunicorn 导出入口：`src/wsgi.py`；独立采集进程：`src/collector.py`。本机小程序联调入口：`src/miniprogram_local.py`。
- 主要业务：`src/services/market_service.py`、`opportunity_service.py`、`item_resolver.py`；评分指标位于 `src/analyzer/`；SQLite 访问集中在 `src/db.py`。
- Web：`frontend/`（React 19 + TypeScript + Vite），构建产物由 Flask 提供；`src/web/` 是旧版页面及回退资源。小程序：`miniprogram/`，访问 `/api/mp/v1/*`，收藏保存在设备本地。
- 产品 AI：`src/ai/analyzer.py` 调用 DeepSeek Chat API；市场数值先由代码计算，AI 用于解释。相关访问控制在 `src/services/ai_access.py` 与 `/api/ai-analysis`。
- 部署：`docker-compose.yml` 含 `web`、`collector` 两个服务，SQLite 和会话密钥持久化在 `data/`。服务器位置及部署约束见 `AGENTS.md`、`docs/server-deployment.md`。

## 交接时的 Git 状态（本机，2026-10-08）

- 分支 `master`，HEAD `88b2507`；本机 `origin/master` 指向 `f67d002`，本地领先 1 个提交。这只是本地远端跟踪引用的状态，未执行 `git fetch`，不能证明远端此刻仍在该提交。
- 有 **36 个已跟踪文件未提交修改**，没有暂存修改；还有若干未跟踪文件/目录。不要在未盘点前切分支、重置、清理或覆盖。
- 主要未提交工作：小程序搜索/详情/机会榜界面调整；`src/miniprogram_api.py` 新增历史同步状态、后台回填与实时行情失败时的本地历史回退；`src/db.py` 调整回填任务恢复；`src/services/background_tasks.py` 增加独立回填线程池；对应测试和小程序类型更新。
- 关键未跟踪源码：`src/miniprogram_local.py`、`miniprogram/utils/trend.ts`。另有 `promo-video/`、`miniprogram/.cloudbase/`、`frontend/.playwright-cli/` 和本机日志；应分别判断是否需要纳入版本控制。**不要盲目 `git add .`**。
- 本次仅新增本交接文档；未 commit、push 或部署。

## 验证结果（本机当前工作树）

| 检查 | 结果 |
| --- | --- |
| `uv run --with pytest pytest -q` | 102 passed，6 subtests passed，1 条依赖库 `pydantic_settings` 警告 |
| `frontend/`：`npm run lint` | 通过 |
| `frontend/`：`npm run build` | 通过 |
| `miniprogram/`：`npm run typecheck` | 通过 |

这些检查没有覆盖真实 SteamDT 请求、小程序真机体验、Docker 容器和线上站点；上述项目仍需按下一任务单独验证。

## 接手时优先处理

1. 先运行 `git status --short --branch`、`git diff --stat`，阅读当前 diff，确认用户希望保留和完成的未提交工作；不要将已有改动误认成新任务。
2. 如果继续小程序历史回填，重点审查 `src/miniprogram_api.py`、`src/db.py`、`src/services/background_tasks.py`、`src/services/market_service.py` 与 `tests/test_miniprogram_api.py`；核实后台任务在多进程、重启、外部数据源失败时的状态一致性，以及缓存价格的时间标注。
3. 对小程序做开发者工具和真机验证时，按 `miniprogram/README.md` 配置 AppID 与合法 request 域名；本机调试地址不能自动代表真机可用。
4. 若用户要求提交或部署，先确认目标环境和改动边界。服务器操作必须遵守 `AGENTS.md` 的状态检查、异常中止和高风险操作批准规则。

## 文档与事实边界

- 当前入门文档是 `README.md`；小程序说明是 `miniprogram/README.md`；部署说明是 `docs/server-deployment.md`。
- `docs/architecture.md`、`docs/roadmap.md`、`DEVELOPMENT.md`、`CLAUDE.md` 保留了早期单页前端、旧 AI 调用方式和旧进度描述，**不能直接当作当前实现事实**。以当前代码和测试为准；更新文档时先核对实际行为。
- 产品的价格、库存、历史覆盖率受第三方接口、配额、延迟和数据缺口影响。缓存回退不等同实时行情；投资或交易结论须明确数据时间与来源。
- 不输出、提交或修改 `.env`、Cookie、API Key、SSH 私钥、数据库凭证与 `data/` 用户数据。示例配置只看 `.env.example`。

## 建议的技能（如接手 Harness 支持 Skill 工具）

- `handoff`：继续跨会话交接时使用；按项目规则将交接 Markdown 命名为“日期+概述”。
- `python-patterns` / `python-testing`：修改 Python 服务和测试时按需使用。
- 微信开发者工具相关技能：仅在实际编译、调试或真机预览小程序时按任务选择；先读其根入口 `wechatide-skill`。

## 参考入口

`AGENTS.md`、`README.md`、`miniprogram/README.md`、`docs/server-deployment.md`、`pyproject.toml`、`frontend/package.json`、`miniprogram/package.json`、`docker-compose.yml`。详细 API 以实际 Flask 路由和 `docs/api.md` 对照核实。
