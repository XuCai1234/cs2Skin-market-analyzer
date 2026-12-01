# 服务器部署

服务器项目目录：`/opt/youpin/youpin-cs2-analyzer123`

## 架构约定

- Nginx 负责 HTTPS，所有页面、静态资源和 API 统一反向代理到 `127.0.0.1:5080`。
- `web` 容器同时提供 Vite 构建产物和 Flask API。
- 不要让 Nginx 直接读取宿主机 `frontend/dist`，否则可能出现前端和 API 版本不一致。
- 服务器仓库归 `ubuntu` 用户所有，Git 命令应以 `ubuntu` 用户执行。

Nginx 配置模板位于 `deploy/nginx/cs2ins.site.conf`。更新配置前必须先备份现有文件并执行 `nginx -t`。

## 标准更新

```bash
cd /opt/youpin/youpin-cs2-analyzer123
sudo -u ubuntu -H git status
sudo -u ubuntu -H git pull --ff-only
docker compose build
docker compose up -d
docker compose ps
docker compose logs --tail=100 web
curl -fsS http://127.0.0.1:5080/ >/dev/null
curl -fsS https://cs2ins.site/ >/dev/null
```

任何一步失败都应停止部署。不要使用 `git reset --hard`、`docker compose down`或删除 volume 作为常规修复。

## Python 依赖源

Dockerfile 使用腾讯云 PyPI 镜像，并增加下载超时和重试，避免服务器直连 PyPI 时把网络超时误报为“找不到依赖版本”。

## 从本机推不上去时（GitHub 不可达）

本机到 `github.com:443` 可能被重置、也没有可用的凭据助手。这时不要卡在 `git push`，
用 `git bundle` 把提交带到服务器；效果与 `git pull` 等价、**不改写历史**，等网络恢复后
本机再 `git push origin master` 对齐即可。

```bash
# 本机：只打包「服务器当前 HEAD..master」的增量（<base> 换成服务器上的 short sha）
git bundle create /tmp/youpin.bundle <base>..master

# 传到服务器：本地路径要用 Windows 绝对路径（MSYS 的 /tmp 与 scp 看到的不是同一个目录）
scp "C:/Users/<user>/AppData/Local/Temp/youpin.bundle" youpin-server:/tmp/youpin.bundle

# 服务器：以 ubuntu 用户快进。用 root 跑会让新文件和 .git/index 变成 root 所有，
# 之后 ubuntu 的 git pull 会写不进去。
cd /opt/youpin/youpin-cs2-analyzer123
sudo -u ubuntu -H git fetch /tmp/youpin.bundle master
sudo -u ubuntu -H git merge --ff-only FETCH_HEAD
sudo -u ubuntu -H git log --oneline -2
rm -f /tmp/youpin.bundle
```

校验点：`sudo -u ubuntu -H git status` 只应出现既有未跟踪文件；`git rev-parse --short HEAD`
应等于本机最新提交。

## Playwright 浏览器：服务器构建跳过下载

服务器访问浏览器 CDN（`cdn.playwright.dev` 会 307 到 `playwright.download.prss.microsoft.com`）
返回 400，`playwright install chromium` 会卡十几分钟再失败。因此服务器构建**不下载浏览器**，
改为复用镜像/宿主机已有的 `/ms-playwright`：

- `Dockerfile` 拆成两段：`playwright install-deps chromium`（系统库，总是执行）+
  `playwright install chromium`（`PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1` 时跳过）。
- `docker-compose.yml` 两个服务都挂 `./ms-playwright:/ms-playwright:ro`，并把该构建参数默认设为 `1`。

换服务器或首次部署时准备一次目录（版本必须与 `frontend` 依赖里的 chromium 修订号一致）：

```bash
cd /opt/youpin/youpin-cs2-analyzer123
docker create --name pw-extract youpin-cs2-analyzer123-web:latest
docker cp pw-extract:/ms-playwright ./ms-playwright
docker rm -f pw-extract
du -sh ./ms-playwright          # 约 660MB，应包含 chromium-<rev>
```

验证容器内可用（约 10 秒）：

```bash
docker compose exec -T web python -c "import time; from src.api.steamdt_web import SteamDTWebTrendClient; t=time.time(); d=SteamDTWebTrendClient().get_trends('AK-47 | Redline (Field-Tested)'); print(len(d['hourly']), len(d['daily']), round(time.time()-t,1))"
```

在网络能直连 CDN 的机器上仍可走原路径：`PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=0 docker compose build`。
