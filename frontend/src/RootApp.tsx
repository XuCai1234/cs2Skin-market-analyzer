import App from './App'
import { AdminApp } from './admin/AdminApp'

export function RootApp() {
  return window.location.pathname.startsWith('/admin') ? <AdminApp /> : <App />
}
