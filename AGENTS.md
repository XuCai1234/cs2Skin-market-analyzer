# 悠悠分析师 Codex 工作规则

## 项目环境

本地环境：
- Windows 本机项目
- 用于开发、修改、测试

线上环境：
- SSH Host: youpin-server
- 项目目录：
  /opt/youpin/youpin-cs2-analyzer123

---

## 最高优先级：先确认操作环境

如果用户明确说：

- “本机”
- “本机模式”
- “本地模式”

则只允许操作 Windows 本地项目。

如果用户明确说：

- “服务器”
- “服务器模式”
- “云服务器”
- “线上”
- “线上模式”

则允许通过 SSH 操作腾讯云服务器。

如果用户没有明确说明操作环境，必须先询问：

> 这次要操作本机项目，还是云服务器？

在用户明确回答之前：

- 不修改文件
- 不执行 SSH
- 不执行 Docker 操作
- 不执行 Git pull / push
- 不执行部署
- 不重启服务

不得自行猜测操作环境。

---

## 推荐工作流

正常开发流程：

本机开发
→ 本机测试
→ git diff 检查
→ commit
→ push
→ 切换服务器模式
→ SSH 到腾讯云
→ git pull
→ docker compose build
→ docker compose up -d
→ 检查容器状态
→ 检查日志
→ 检查网站是否正常

除非是紧急线上故障，否则不要直接在生产服务器上开发新功能。

---

## 本机模式

本机模式下：

- 只操作当前 Windows 项目
- 不允许 SSH 到云服务器
- 可以修改代码
- 可以运行测试
- 可以运行 Git 命令
- 可以 commit / push

修改完成后：

1. 检查 git diff
2. 运行必要测试
3. 告诉用户改了什么
4. 再决定是否 commit / push

---

## 服务器模式

服务器模式下，所有远程操作通过：

ssh youpin-server "命令"

线上项目目录：

/opt/youpin/youpin-cs2-analyzer123

执行服务器操作前，先检查：

git status
git branch --show-current
git rev-parse --short HEAD
docker compose ps

先汇报状态，再进行修改或部署。

---

## 标准服务器部署流程

默认按以下顺序：

1. git status
2. git branch --show-current
3. git rev-parse --short HEAD
4. 确认工作区没有异常修改
5. git pull
6. docker compose build
7. docker compose up -d
8. docker compose ps
9. docker compose logs --tail=100 web
10. 检查网站和接口是否正常

如果某一步报错：

- 停止后续操作
- 分析原因
- 告诉用户
- 不要擅自执行破坏性修复

---

## 服务器安全规则

未经用户明确批准，禁止执行：

- 修改 .env
- 删除 data/
- rm -rf
- git reset --hard
- git clean
- docker system prune
- docker volume prune
- docker compose down
- 删除数据库
- 删除 Docker volume
- reboot
- shutdown
- 修改 SSH 配置
- 修改防火墙
- 修改服务器网络配置

---

## 敏感信息保护

以下内容不得输出到聊天、提交到 Git 或随意修改：

- .env
- API Key
- YOUPIN_COOKIE
- SteamDT API Key
- SSH 私钥
- 数据库凭证
- data/ 目录中的用户数据

---

## Git 原则

推荐：

本机修改
→ 测试
→ commit
→ push
→ 服务器 git pull
→ Docker 重新部署

尽量避免：

服务器直接改代码
→ 造成服务器与 GitHub / 本机代码不一致

如果发现服务器存在未提交修改：

- 停止 git pull
- 不覆盖
- 先告诉用户修改内容
- 等待用户决定

---

## Codex 行为原则

如果任务涉及：

- 修改代码
- 运行命令
- Git
- Docker
- SSH
- 部署
- 修改配置

必须先确认是“本机”还是“服务器”。

如果只是：

- 解释代码
- 分析报错
- 阅读代码
- 给建议

可以直接分析，不需要询问环境。

高风险操作必须再次向用户确认。

---

## 防复发规则（2026-12 复盘，必须遵守）

> 每条的现象 / 根因 / 证据 / 验证见 [docs/2026-12-06-问题复盘与防复发规则.md](docs/2026-12-06-问题复盘与防复发规则.md)。

1. **口径单一真源**：最低价、在售量、涨跌幅、历史聚合只在后端算一次，前端只消费。新字段必须注释「是否含无效报价 / 是否含全部平台」。
2. **开关先做依赖审计**：关掉某模块前，列出全部依赖点（装饰器、`api.me()`、菜单、额度、测试），逐条给替代路径；补一条「开关关闭后核心功能仍可用」的回归用例。
3. **降级必须可见**：冷却、回退、离群过滤、额度耗尽，都要有 ①状态字段 ②页面状态行 ③日志带具体原因（哪个源 / 哪一档 / 什么错）。禁止静默兜底。
4. **Tailwind 类名只写完整字面量**，禁止拼接（`lg:pl-52${...}` 会让规则根本不生成）；构建后 `grep` 产物 CSS 验证关键类名。
5. **两套构建不混**：网页 `npm run build`，App `npm run build:app`；出包只跑 `bash scripts/android/build-apk.sh`。
6. **App 规格常量只定义一次**：方块 34×34 / 圆角 10、图标 16、顶栏标题 15、页面标题 28、顶栏高 56、卡片圆角 16。新页面必须复用 `AppHeader` / `AppShell`；**禁止「套个壳直接用 Web 页面」**，必须写 `APP_SHELL` 分支。
7. **App 壳滚动模型固定**：外层 `100dvh` + `overflow:hidden`，内容区 `flex-1 overflow-y-auto`，底栏是普通 flex 子项（不 `fixed`、不加 `backdrop-blur`）；切页只回内层滚动容器。
8. **价格可信 > 挂单完整**：最低价只用 `ask_valid` 报价；在售 / 求购数量可含全部平台。两种用途不许混用同一口径。
9. **提交前三件套**：`python -m unittest discover -s tests -t tests`、`npm run lint && npm run build`、`git status`（确认没有 `.env` / `data/` / `CON` / `.tmp/` / 临时脚本）。
10. **发版后对账**：输出「本机 / GitHub / 服务器」三方 HEAD 对照表，三者不一致不算发完。
11. **疑难 bug 留一篇文档**：现象 / 根因（带证据）/ 修复 / 验证 / 已知取舍，放进 `docs/`。

### 推送链路（屡次失败的那个坑）

- 本机 `github.com` 常被 DNS 污染（会解析到 `20.6.7.17`），但 `api.github.com` 可能仍是 200，**别被误导成凭据问题**。
- push 前先探：`curl -s -o /dev/null -w '%{http_code}' https://github.com`；返回 `000` 就不要重试，先让用户开代理。
- 代理默认 `127.0.0.1:7890`；命令行 git 只认 `http.proxy` / 环境变量 / 系统代理，不读浏览器设置。
- 临时推送：`git -c http.proxy=http://127.0.0.1:7890 -c https.proxy=http://127.0.0.1:7890 push origin master`
- `CON` 是 push 失败时留下的残留文件（Windows 保留名），永远不要提交。

### 真机 / 发版 6 项验收

状态栏安全区、输入法弹出、底部 Tab 遮挡、文字重叠、转场动效、窄屏单列。

---

## 安卓客户端（mobile/）

> 完整流程与环境常量见 [docs/安卓客户端-工作流.md](docs/安卓客户端-工作流.md)，日常只用两条命令。

| 场景 | 命令 |
|---|---|
| 改前端 → 出包 →（自动推送到手机） | `bash scripts/android/build-apk.sh` |
| 改后端 → 部署服务器 | `bash scripts/android/deploy.sh` |

### APK 安装：用户自己完成

- **不要执行 `adb install`**，不要因安装失败反复重试
- **不要提醒用户开启「USB 安装」**、不要给手机端安装步骤的劝告
- 构建成功即视为该步骤结束，只告知 APK 路径
- 仅当用户主动要求排查安装问题时才处理

### 必须记住的三条

- Gradle 只认 `D:/Tools/jdk21-temurin`（需 jmods + jlink）；`D:/Tools/jdk21`（JBR）和 Android Studio 内置 JBR 25 都会在 JdkImageTransform 阶段失败
- Web 与 App 是两套构建：`npm run build`（网页，**不含**移动端 UI） vs `npm run build:app`（APK，含移动端 UI）
- `android.overridePathCheck=true` 不能删（仓库路径含中文）

产物：`mobile/android/app/build/outputs/apk/debug/app-debug.apk`

### 已踩过的坑（不要重复排查）

- **中文路径**：仓库位于 `E:\claude项目\`，AGP 会拒绝。`gradle.properties` 中的 `android.overridePathCheck=true` 不能删。
- **Gradle 分发包**：wrapper 直连官方源/腾讯镜像可能拿到损坏 zip。gradle-9.8.2 已预置到 `~/.gradle/wrapper/dists/gradle-9.8.2-all/`，不要随便改版本。
- **依赖仓库**：`mobile/android/build.gradle` 已让阿里云镜像（google/public/gradle-plugin）优先，不要移除。
- **JDK**：只切 `JAVA_HOME` 而不改 `org.gradle.java.home` 会在 JdkImageTransform 阶段失败。
- **UI 一致性**：机会 / V社 曾直接复用 Web 组件、只套 AppShell 顶栏，导致字号 / 圆角 / 控件三套标准。App 页面必须有 `APP_SHELL` 分支，并只用第 6 条里的规格常量。
- **底栏抖动**：`fixed` 底栏 + 整页滚动 + `window.scrollTo` 在 WebView 里必然抖一下，按第 7 条改「固定一屏 + 内部滚动」。
- **状态栏遮挡**：WebView 是全屏的，顶栏要 `padding-top: max(env(safe-area-inset-top), 1.75rem)`，抽屉 / 面板同样要补。

### 当前形态

- App 打包本地资源（`frontend/dist-app`），跨域访问 `https://cs2ins.site`
- 后端 CORS 由 `.env` 的 `APP_ORIGINS` 控制，未配置时完全无操作，Web 端不受影响
- App 内已隐藏账号体系（登录/注册/收藏/历史）；**Web 与微信小程序保留账号，不要砍**
- **暂不做 APP 备案、不上架**，不要再提醒备案流程
