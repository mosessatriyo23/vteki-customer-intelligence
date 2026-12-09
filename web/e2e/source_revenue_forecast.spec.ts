// MOCK-ONLY: no Neon, cloud, or credentials. The /api/forecasts/revenue body is an
// independent re-derivation from fixtures/demo_packages/SINTETIS-demo100-20261203.zip
// (see generatorZip.ts revenueForecastFromZip); expected numbers are computed here too.
import { expect, test, type Page } from '@playwright/test'
import { loadGeneratorPackage, revenueForecastFromZip, standardMockResponse } from './generatorZip'

const pkg = loadGeneratorPackage()
const forecast = revenueForecastFromZip(3)
const idr = (n: number) => new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(n)

async function open(page: Page, { roles = ['admin'], revenue }: { roles?: string[]; revenue?: { status: number; body: unknown } } = {}) {
  const calls: string[] = []
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
    if (url.pathname === '/api/auth/me') return json({ id: 1, email: 'user@example.com', roles })
    if (url.pathname === '/api/forecasts/revenue') {
      calls.push(url.search)
      if (revenue) return json(revenue.body, revenue.status)
    }
    return json(standardMockResponse(url.pathname, url.searchParams, pkg) ?? [])
  })
  await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-mock'))
  await page.goto('/')
  return calls
}

const panel = (page: Page) => page.getByRole('region', { name: 'Proyeksi pendapatan', exact: true })

test.describe('Revenue forecast panel (mock-only, values from generator ZIP)', () => {
  test('oracle is derived from the pinned generator package', () => {
    expect(forecast.source.source_batch_id).toBe(pkg.batchId)
    expect(forecast.projections).toHaveLength(3)
  })

  test('dashboard shows method, horizon, input window, range, limitations and batch label', async ({ page }) => {
    const calls = await open(page)
    const region = panel(page)
    await expect(region).toBeVisible()
    expect(new URLSearchParams(calls[0]).get('source_batch_id')).toBe(pkg.batchId)
    await expect(region).toContainText(`Dataset generator · batch ${pkg.batchId.slice(0, 8)}…`)
    await expect(region).toContainText('Pendapatan, bukan laba')
    await expect(region).toContainText(forecast.method_version)
    await expect(region).toContainText(`${forecast.input_window.from} s.d. ${forecast.input_window.to}`)
    await expect(region).toContainText(forecast.input_window.months_used.join(', '))
    const rows = region.getByRole('table', { name: /Proyeksi baseline 3 bulan/ }).locator('tbody tr')
    await expect(rows).toHaveCount(3)
    for (const [i, p] of forecast.projections.entries()) {
      await expect(rows.nth(i)).toContainText(`${p.month} (+${p.horizon})`)
      await expect(rows.nth(i)).toContainText(idr(p.point_forecast))
      if (p.interval_low !== null && p.interval_high !== null) {
        await expect(rows.nth(i)).toContainText(`${idr(p.interval_low)} – ${idr(p.interval_high)}`)
      }
    }
    const history = region.getByRole('table', { name: 'Pendapatan bulanan teramati' }).locator('tbody tr')
    await expect(history).toHaveCount(forecast.monthly_history.length)
    for (const [i, h] of forecast.monthly_history.entries()) {
      await expect(history.nth(i)).toContainText(h.revenue === null ? 'Tidak ada data' : idr(h.revenue))
    }
    const chosen = region.getByRole('table', { name: /Backtest rolling-origin/ }).getByRole('row', { name: new RegExp(forecast.method) })
    await expect(chosen).toContainText('Ya')
    await expect(region.getByRole('img', { name: /Grafik pendapatan bulanan/ })).toBeVisible()
    await expect(region).toContainText('Belum tersedia — Segment-level forecast')
  })

  for (const [status, detail, message] of [
    [401, 'Not authenticated', null],
    [403, 'Forbidden', 'Peran Anda tidak memiliki akses'],
    [404, 'Source batch is not on the revenue-forecast allowlist', 'tidak tersedia'],
    [409, 'Insufficient history: Seasonal-naive baseline needs ...', 'Riwayat belum mencukupi'],
    [409, 'Source batch provenance is incomplete or inconsistent', 'Provenance batch'],
    [500, 'boom', 'HTTP 500'],
  ] as const) {
    test(`HTTP ${status} ${detail.slice(0, 24)} shows an honest state, never 0`, async ({ page }) => {
      await open(page, { revenue: { status, body: { detail } } })
      if (status === 401) {
        await expect(page.getByRole('heading', { name: 'Masuk ke platform' })).toBeVisible()
        expect(await page.evaluate(() => window.localStorage.getItem('vteki.access-token'))).toBeNull()
        return
      }
      const region = panel(page)
      await expect(region.getByRole('alert')).toContainText(message!)
      await expect(region.getByRole('table')).toHaveCount(0)
      await expect(region).not.toContainText('Rp 0')
      await expect(region).not.toContainText('Rp0')
    })
  }

  test('malformed or foreign-batch response is rejected', async ({ page }) => {
    await open(page, { revenue: { status: 200, body: { ...forecast, source: { ...forecast.source, source_batch_id: 'f'.repeat(64) } } } })
    await expect(panel(page).getByRole('alert')).toContainText('Respons proyeksi tidak valid')
    await expect(panel(page).getByRole('table')).toHaveCount(0)
  })

  test('operator (LP/RM) does not request the forecast', async ({ page }) => {
    const calls = await open(page, { roles: ['operator'] })
    await expect(panel(page)).toContainText('Peran Anda tidak memiliki akses')
    expect(calls).toHaveLength(0)
  })

  test('renders enterprise KPI summary, Actual vs Forecast Trend chart, breakdown bar chart, and zero console errors on desktop and mobile', async ({
    page,
  }) => {
    const consoleErrors: string[] = []
    page.on('pageerror', (err) => consoleErrors.push(err.message))
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text())
    })

    // Desktop viewport check
    await page.setViewportSize({ width: 1280, height: 800 })
    await open(page)
    const region = panel(page)
    await expect(region).toBeVisible()

    const kpiStrip = region.getByLabel('Ringkasan metrik proyeksi pendapatan')
    await expect(kpiStrip).toBeVisible()
    const total3m = forecast.projections.reduce((acc, p) => acc + p.point_forecast, 0)
    await expect(kpiStrip).toContainText(idr(total3m))
    await expect(kpiStrip).toContainText(idr(forecast.projections[0].point_forecast))

    await expect(
      region.getByRole('img', { name: 'Grafik tren aktual versus proyeksi pendapatan bulanan' }),
    ).toBeVisible()
    await expect(
      region.getByRole('img', { name: 'Grafik pendapatan bulanan teramati dan proyeksi' }),
    ).toBeVisible()
    await expect(region.getByLabel('Perbandingan galat MAE metode backtest')).toBeVisible()

    const desktopOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2,
    )
    expect(desktopOverflow).toBe(false)

    // Mobile viewport check
    await page.setViewportSize({ width: 390, height: 844 })
    await expect(region).toBeVisible()
    await expect(kpiStrip).toBeVisible()
    await expect(
      region.getByRole('img', { name: 'Grafik tren aktual versus proyeksi pendapatan bulanan' }),
    ).toBeVisible()

    expect(consoleErrors).toEqual([])
  })
})
