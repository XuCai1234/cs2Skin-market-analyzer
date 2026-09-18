# CS2 分析助手（微信小程序）

原生 TypeScript 小程序客户端，仅访问 `/api/mp/v1/*` 接口，与 Web 端路由和会话隔离。

## 配置

1. 复制 `project.config.example.json` 为 `project.config.json`。
2. 将 `appid` 替换为有权限的小程序 AppID。
3. 开发阶段默认请求 `http://127.0.0.1:5080`。可在开发者工具 Storage 中写入 `apiBaseUrl`覆盖。
4. 真机或发布前，将 HTTPS 服务域名配置为小程序合法请求域名。

未提供 AppID 时，本目录不会自动生成可导入的 `project.config.json`。
