async page => {
  const trendPath = '/api/user/steam/type-trend/v2/item/details'
  const errors = {}

  // 站点改版公告/ Cookie 横幅会盖住图表控件，点击会被拦截：先关掉再操作。
  const dismissOverlays = async () => {
    for (const label of ['我已知晓', '同意', '关闭此对话框', '关闭提示', '知道了']) {
      const button = page.getByRole('button', { name: label }).first()
      if (await button.count()) {
        try { await button.click({ timeout: 2000 }) } catch { /* 关不掉就继续 */ }
      }
    }
    await page.keyboard.press('Escape').catch(() => {})
  }

  const readRange = async (optionPattern, typeDay) => {
    await dismissOverlays()
    const combos = page.getByRole('combobox')
    const total = await combos.count()
    for (let index = 0; index < total; index += 1) {
      try {
        await combos.nth(index).click({ force: true })
      } catch {
        continue
      }
      const option = page.getByRole('option').filter({ hasText: optionPattern }).first()
      if (await option.count() === 0) {
        await page.keyboard.press('Escape').catch(() => {})
        continue
      }
      const responsePromise = page.waitForResponse((response) => {
        if (!response.url().includes(trendPath) || response.request().method() !== 'POST') {
          return false
        }
        try {
          return String(response.request().postDataJSON()?.typeDay) === typeDay
        } catch {
          return false
        }
      }, { timeout: 25000 })
      await option.click()
      const response = await responsePromise
      const body = await response.json()
      if (!body?.success || !Array.isArray(body.data)) {
        throw new Error(body?.errorMsg || `SteamDT 趋势请求失败（typeDay=${typeDay}）`)
      }
      return body.data
    }
    throw new Error(`未找到区间选项：${optionPattern}`)
  }

  // 近3个月返回小时点，近1年返回日点；某一档取不到时仍返回另一档（partial）。
  let hourly = []
  let daily = []
  try {
    hourly = await readRange(/3\s*个月|quarter/i, '4')
  } catch (error) {
    errors.hourly = String(error?.message || error)
  }
  try {
    daily = await readRange(/1\s*年|一年|12\s*个月|year/i, '6')
  } catch (error) {
    errors.daily = String(error?.message || error)
  }
  return JSON.stringify({ hourly, daily, partial: Boolean(errors.hourly || errors.daily), errors })
}