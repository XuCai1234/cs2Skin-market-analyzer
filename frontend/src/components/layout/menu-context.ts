import { createContext, useContext } from 'react'

/** App 壳页面自带顶栏时，用它打开全局导航抽屉 */
export const MenuContext = createContext<() => void>(() => {})

export function useOpenMenu() {
  return useContext(MenuContext)
}
