async page => {
  const trendPath = '/api/user/steam/type-trend/v2/item/details'
  await page.getByRole('combobox').first().click({ force: true })
  const responsePromise = page.waitForResponse(
    response => response.url().includes(trendPath) && response.request().method() === 'POST',
    { timeout: 25000 },
  )
  await page.getByRole('option', { name: '近1年', exact: true }).click()
  const response = await responsePromise
  const body = await response.json()
  if (!body?.success || !Array.isArray(body.data)) {
    throw new Error(body?.errorMsg || 'SteamDT trend request failed')
  }
  return JSON.stringify(body.data)
}
