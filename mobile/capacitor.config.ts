import type { CapacitorConfig } from '@capacitor/cli';

// 默认打包本地资源（独立应用，不加载线上网页）。
// 联调时才用：CAP_SERVER_URL=http://192.168.x.x:5080 npx cap sync android
const devServerUrl = process.env.CAP_SERVER_URL;

const config: CapacitorConfig = {
  appId: 'site.cs2ins.sentinel',
  appName: 'CS2饰品哨兵',
  // 由 `npm run build:app` 生成（VITE_APP_SHELL=1 + VITE_API_BASE）
  webDir: '../frontend/dist-app',
  ...(devServerUrl
    ? { server: { url: devServerUrl, cleartext: devServerUrl.startsWith('http://') } }
    : {}),
  android: {
    allowMixedContent: false,
    backgroundColor: '#0b0e14',
  },
};

export default config;
