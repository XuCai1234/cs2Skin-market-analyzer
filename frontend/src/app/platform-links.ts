/** 各平台入口；能定位到具体饰品的平台优先拼搜索链接 */
export const PLATFORM_HOME: Record<string, string> = {
  BUFF: 'https://buff.163.com/',
  C5: 'https://www.c5game.com/',
  HALOSKINS: 'https://www.haloskins.com/',
  YOUPIN: 'https://www.youpin898.com/',
  STEAM: 'https://steamcommunity.com/market/',
}

export function platformUrl(platform: string, marketHashName: string): string {
  const name = encodeURIComponent(marketHashName || '')
  const key = platform.toUpperCase()
  if (key === 'STEAM') return 'https://steamcommunity.com/market/listings/730/' + name
  if (key === 'BUFF') return 'https://buff.163.com/market/csgo#tab=selling&page_num=1&search=' + name
  if (key === 'YOUPIN') return 'https://www.youpin898.com/market/search?keyword=' + name
  return PLATFORM_HOME[key] ?? PLATFORM_HOME.STEAM
}
