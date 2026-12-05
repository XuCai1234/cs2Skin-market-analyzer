import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { RootApp } from './RootApp.tsx'
import { APP_SHELL } from './lib/env'

// App 壳启用 Stitch 设计令牌与字体；Web 构建保持原样。
if (APP_SHELL) document.documentElement.classList.add('theme-stitch')

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RootApp />
  </StrictMode>,
)
