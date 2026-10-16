import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:5080',
        changeOrigin: true,
      },
    },
    watch: {
      // 编辑器以"临时文件 + 重命名"方式写盘，chokidar 会撞上 EBUSY（Windows 竞态）
      ignored: ['**/.ValvePanel.tsx.*.tmpdir/**', '**/*.tmpdir/**', '**/*.tmp'],
      awaitWriteFinish: {
        stabilityThreshold: 200,
        pollInterval: 50,
      },
    },
  },
})
