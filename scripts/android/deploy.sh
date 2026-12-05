#!/usr/bin/env bash
# 服务器部署：先做安全检查，再 pull + 重建 + 重启 + 验证。
# 用法：bash scripts/android/deploy.sh
#
# 只在"本机提交并推送完成"之后运行；服务器工作区有未提交修改时会直接中止。

set -euo pipefail

HOST="youpin-server"
DIR="/opt/youpin/youpin-cs2-analyzer123"

echo "==> [1/5] 部署前状态检查"
ssh "$HOST" "cd $DIR && git status --short && echo '--- branch:' && git branch --show-current && echo '--- head:' && git rev-parse --short HEAD"

DIRTY="$(ssh "$HOST" "cd $DIR && git status --porcelain | grep -v '^??' | wc -l")"
if [ "$DIRTY" -gt 0 ]; then
  echo "!! 服务器存在未提交修改，已中止。请先确认后再手动处理。" >&2
  exit 1
fi

echo "==> [2/5] 拉取代码"
ssh "$HOST" "cd $DIR && git pull --ff-only"

echo "==> [3/5] 重建镜像"
ssh "$HOST" "cd $DIR && docker compose build"

echo "==> [4/5] 重启容器"
ssh "$HOST" "cd $DIR && docker compose up -d"

echo "==> [5/5] 健康检查"
sleep 8
ssh "$HOST" "cd $DIR && docker compose ps --format 'table {{.Name}}\\t{{.Status}}'"
curl -s -o /dev/null -w "  站点 https://cs2ins.site -> %{http_code}\n" https://cs2ins.site/
curl -s -H "Origin: https://localhost" -o /dev/null -D - https://cs2ins.site/api/valve-updates/latest \
  | grep -i "access-control-allow-origin" || echo "  !! 未返回 CORS 头，检查 .env 的 APP_ORIGINS"
