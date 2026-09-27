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

Dockerfile 默认使用腾讯云 PyPI 镜像，并增加下载超时和重试。如需临时替换：

```bash
docker compose build --build-arg PIP_INDEX_URL=https://pypi.org/simple
```
