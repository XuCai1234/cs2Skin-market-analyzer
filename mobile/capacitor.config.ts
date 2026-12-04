import type { CapacitorConfig } from '@capacitor/cli';

// 默认加载线上站点：前端与 API 同源，Cookie / CSP / 相对路径 /api 全部原样可用。
// 想连本机开发服务器时：CAP_SERVER_URL=http://192.168.x.x:5080 npx cap sync android
const serverUrl = process.env.CAP_SERVER_URL ?? 'https://cs2ins.site';

const config: CapacitorConfig = {
  appId: 'site.cs2ins.sentinel',
  appName: 'CS2饰品哨兵',
  webDir: '../frontend/dist',
  server: {
    url: serverUrl,
    cleartext: serverUrl.startsWith('http://'),
  },
  android: {
    allowMixedContent: false,
    backgroundColor: '#0b0e14',
  },
};

export default config;
