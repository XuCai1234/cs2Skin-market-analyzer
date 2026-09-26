async page => {
  const trendPath = '/api/user/steam/type-trend/v2/item/details'
  const readRange = async (name, typeDay) => {
    await page.getByRole('combobox').first().click({ force: true })
    const responsePromise = page.waitForResponse(
      response => {
        if (!response.url().includes(trendPath) || response.request().method() !== 'POST') {
          return false
        }
        try {
          return String(response.request().postDataJSON()?.typeDay) === typeDay
        } catch {
          return false
        }
      },
      { timeout: 25000 },
    )
    await page.getByRole('option', { name, exact: true }).click()
    const response = await responsePromise
    const body = await response.json()
    if (!body?.success || !Array.isArray(body.data)) {
      throw new Error(body?.errorMsg || `SteamDT ${name} trend request failed`)
    }
    return body.data
  }

  // 近3个月返回小时点，近1年返回日点。两者一次同步，
  // 前者用于 30/90 日图，后者用于半年/一年图。
  const hourly = await readRange('近3个月', '4')
  const daily = await readRange('近1年', '6')
  return JSON.stringify({ hourly, daily })
}
