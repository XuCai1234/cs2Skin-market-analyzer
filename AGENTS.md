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

## 安卓客户端（mobile/）

### APK 安装：用户自己完成

- **不要执行 `adb install`**，不要因安装失败反复重试
- **不要提醒用户开启「USB 安装」**、不要给手机端安装步骤的劝告
- 构建成功即视为该步骤结束，只告知 APK 路径
- 仅当用户主动要求排查安装问题时才处理

### 构建环境（本机固定，不要再改）

| 项 | 值 |
|---|---|
| Gradle 用 JDK | `D:\Tools\jdk21-temurin`（Temurin 21，**必须带 jlink + jmods**） |
| 不可用于构建 | `D:\Tools\jdk21`（JBR 版缺 jmods/jlink）；Android Studio 内置 JBR 25 同样不行 |
| Android SDK | `D:\Sdk`，写在 `mobile/android/local.properties` |
| 工程 | `mobile/`（Capacitor 9），原生工程 `mobile/android/` |

### 构建命令

在 `mobile/android` 目录执行：

```bash
JAVA_HOME='D:/Tools/jdk21-temurin' /d/Tools/jdk21-temurin/bin/java.exe \
  -Dorg.gradle.appname=gradlew \
  -classpath 'gradle/wrapper/gradle-wrapper.jar' \
  org.gradle.wrapper.GradleWrapperMain --console=plain assembleDebug
```

不要用 `cmd //c gradlew.bat`（在本机 shell 里不会真正执行）。

产物：`mobile/android/app/build/outputs/apk/debug/app-debug.apk`

### 已踩过的坑（不要重复排查）

- **中文路径**：仓库位于 `E:\claude项目\`，AGP 会拒绝。`gradle.properties` 中的 `android.overridePathCheck=true` 不能删。
- **Gradle 分发包**：wrapper 直连官方源/腾讯镜像可能拿到损坏 zip。gradle-9.8.2 已预置到 `~/.gradle/wrapper/dists/gradle-9.8.2-all/`，不要随便改版本。
- **依赖仓库**：`mobile/android/build.gradle` 已让阿里云镜像（google/public/gradle-plugin）优先，不要移除。
- **JDK**：只切 `JAVA_HOME` 而不改 `org.gradle.java.home` 会在 JdkImageTransform 阶段失败。

### 当前形态

- Capacitor 壳，`server.url = https://cs2ins.site`，前端与 API 同源，未做 CORS / Token 改造
- 想改为本地打包（离线可用）需先做后端 Token 认证 + CORS，再改 `mobile/capacitor.config.ts`
- **暂不做 APP 备案、不上架**，用户明确要求先"能跑起来"，不要再提醒备案流程
