# CS2饰品哨兵（微信小程序）

原生 TypeScript 小程序客户端，仅访问 `/api/mp/v1/*` 接口，与 Web 端路由和会话隔离。

## 配置

1. 复制 `project.config.example.json` 为 `project.config.json`。
2. 将 `appid` 替换为有权限的小程序 AppID。
3. 在 `miniprogram/` 运行 `npm ci` 与 `npm run build`，生成开发者工具使用的 JavaScript。
4. 本机先运行 `python -m src.miniprogram_local`，同时启动 API 和后台价格、机会采集器；需要配置 SteamDT API Key。
5. 默认请求 `https://cs2ins.site`。仅开发者工具中的开发版可通过 Storage 的 `apiBaseUrl` 覆盖地址；本机后端地址为 `http://127.0.0.1:5080`，本机可在被忽略的 `project.private.config.json` 设置 `setting.urlCheck: false`。
6. 真机开发版、体验版和正式版固定请求线上 HTTPS 地址，不使用设备上保存的 `apiBaseUrl`。上传前须确认线上接口可用，并将 `https://cs2ins.site` 配置为小程序合法 request 域名。开发者工具关闭域名校验不能代替真机域名配置。

小程序退到后台后不能承担持续定时采集。采集由后端进程执行；本机进程停止后采集也会停止。收藏仅在设备本地保存，不会同步到 Web 账号。

首次查询的商品如果价格或在售数量历史不足，服务端会限量排队回填；详情页显示进度，并在完成后重新获取数据。数据源没有提供的历史在售数量会保持缺失，不会用价格或成交量代替。

未提供 AppID 时，本目录不会自动生成可导入的 `project.config.json`。
