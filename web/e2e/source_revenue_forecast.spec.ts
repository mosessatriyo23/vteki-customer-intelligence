// MOCK-ONLY: no Neon, cloud, or credentials. The /api/forecasts/revenue body is an
// independent re-derivation from fixtures/demo_packages/SINTETIS-demo100-20261205.zip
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

  test('renders V-TEKI KPI summary, Actual vs Forecast trend & breakdown charts, responsive layout, and zero console errors', async ({ page }) => {
    const consoleErrors: string[] = []
    const pageErrors: string[] = []
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text())
    })
    page.on('pageerror', (err) => pageErrors.push(err.message))

    await page.setViewportSize({ width: 1280, height: 800 })
    await open(page)
    const region = panel(page)
    await expect(region).toBeVisible()

    const totalProjection = forecast.projections.reduce((acc, p) => acc + p.point_forecast, 0)
    const summary = region.getByRole('region', { name: 'Ringkasan proyeksi pendapatan' })
    await expect(summary).toBeVisible()
    await expect(summary).toContainText(idr(totalProjection))
    await expect(summary).toContainText(idr(forecast.projections[0].point_forecast))

    await expect(region.getByRole('img', { name: /Grafik tren pendapatan aktual dibandingkan proyeksi baseline/ })).toBeVisible()
    await expect(region.getByRole('img', { name: /Grafik pendapatan bulanan teramati dan proyeksi/ })).toBeVisible()
    await expect(region.getByLabel('Perbandingan galat MAE backtest')).toBeVisible()

    const desktopOverflow = await region.evaluate((el) => el.scrollWidth > el.clientWidth + 1)
    expect(desktopOverflow).toBe(false)

    await page.setViewportSize({ width: 390, height: 844 })
    await expect(summary).toBeVisible()
    const mobileOverflow = await region.evaluate((el) => el.scrollWidth > el.clientWidth + 1)
    expect(mobileOverflow).toBe(false)

    expect(consoleErrors).toEqual([])
    expect(pageErrors).toEqual([])
  })

  test('HTTP 408 timeout shows clear guidance, preserves other dashboard sections, and recovers charts on retry', async ({ page }) => {
    let shouldFail = true
    let callsAfterRetry = 0
    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url())
      const json = (body: unknown, status = 200) =>
        route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
      if (url.pathname === '/api/auth/me') return json({ id: 1, email: 'user@example.com', roles: ['admin'] })
      if (url.pathname === '/api/forecasts/revenue') {
        if (shouldFail) return json({ detail: 'Request timeout' }, 408)
        callsAfterRetry += 1
      }
      return json(standardMockResponse(url.pathname, url.searchParams, pkg) ?? [])
    })
    await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-mock'))
    await page.goto('/')

    const region = panel(page)
    await expect(region.getByRole('alert')).toContainText('Waktu permintaan proyeksi habis (HTTP 408)')
    await expect(region.getByRole('table')).toHaveCount(0)
    await expect(region).not.toContainText('Rp 0')
    // Other dashboard sections remain visible and usable during forecast timeout
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()

    shouldFail = false
    await region.getByRole('button', { name: 'Coba Lagi Proyeksi' }).click()
    await expect(region.getByRole('alert')).toHaveCount(0)
    await expect(region.getByRole('img', { name: /Grafik tren pendapatan aktual dibandingkan proyeksi baseline/ })).toBeVisible()
    await expect(region.getByRole('img', { name: /Grafik pendapatan bulanan teramati dan proyeksi/ })).toBeVisible()
    expect(callsAfterRetry).toBeGreaterThanOrEqual(1)
  })

  test('charts render with valid non-zero SVG bounding boxes across 1440px, 1366px, 768px, and 375px viewports', async ({ page }) => {
    await open(page)
    const region = panel(page)
    const trendChart = region.getByRole('img', { name: /Grafik tren pendapatan aktual dibandingkan proyeksi baseline/ })
    const barChart = region.getByRole('img', { name: /Grafik pendapatan bulanan teramati dan proyeksi/ })

    for (const vp of [
      { width: 1440, height: 900 },
      { width: 1366, height: 768 },
      { width: 768, height: 1024 },
      { width: 375, height: 812 },
    ]) {
      await page.setViewportSize(vp)
      await expect(trendChart).toBeVisible()
      await expect(barChart).toBeVisible()
      const trendBox = await trendChart.boundingBox()
      const barBox = await barChart.boundingBox()
      expect(trendBox).not.toBeNull()
      expect(barBox).not.toBeNull()
      expect(trendBox!.width).toBeGreaterThan(150)
      expect(trendBox!.height).toBeGreaterThan(100)
      expect(barBox!.width).toBeGreaterThan(150)
      expect(barBox!.height).toBeGreaterThan(100)
      const overflow = await region.evaluate((el) => el.scrollWidth > el.clientWidth + 1)
      expect(overflow).toBe(false)
    }
  })

  test('ForecastRunsPanel form renders with uniform V-TEKI controls, submits scenario, and stays overflow-free across 4 viewports', async ({ page }) => {
    let submittedPayload: Record<string, unknown> | null = null
    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url())
      const json = (body: unknown, status = 200) =>
        route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
      if (url.pathname === '/api/auth/me') return json({ id: 1, email: 'user@example.com', roles: ['admin'] })
      if (url.pathname === '/api/forecasts/revenue/runs' && route.request().method() === 'GET') {
        return json({ runs: [{ run_id: 1, forecast_id: 'abc1234567890000', created_at: '2026-12-10T00:00:00Z', has_scenario: false }] })
      }
      if (url.pathname === '/api/forecasts/revenue/runs' && route.request().method() === 'POST') {
        submittedPayload = JSON.parse(route.request().postData() ?? '{}') as Record<string, unknown>
        return json({
          run_id: 2,
          forecast_id: 'def9876543210000',
          created_at: '2026-12-10T01:00:00Z',
          result: {
            segments: {
              status: 'AVAILABLE',
              basis: 'Segmentasi berdasarkan snapshot RFM/Lifecycle terbaru.',
              reconciliation: { matches_company_total: true },
              unmapped_revenue: 0,
              no_snapshot_revenue: 0,
              items: [
                { segment: 'Active', status: 'FORECASTED', observed_total: 12000000, projections: [{ point_forecast: 4200000 }] },
              ],
            },
            scenario: {
              status: 'AVAILABLE',
              label: 'ASSUMPTION_ONLY',
              projection: { incremental_total: 12500000 },
              note: 'Hanya asumsi skenario pengguna.',
            },
          },
        }, 201)
      }
      return json(standardMockResponse(url.pathname, url.searchParams, pkg) ?? [])
    })
    await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-mock'))
    await page.goto('/')

    const formSection = page.getByRole('region', { name: 'Simpan forecast & skenario kampanye' })
    await expect(formSection).toBeVisible()

    const batchInput = formSection.getByLabel(/ID batch sumber/i)
    const horizonSelect = formSection.getByLabel(/Horizon \(bulan\)/i)
    const audienceInput = formSection.getByLabel(/Ukuran audiens rencana/i)
    const incrementalInput = formSection.getByLabel(/Asumsi incremental per pelanggan/i)
    const submitBtn = formSection.getByRole('button', { name: 'Hitung & simpan forecast' })

    // Uniform 40px control height across input and select
    const batchBox = await batchInput.boundingBox()
    const horizonBox = await horizonSelect.boundingBox()
    expect(batchBox).not.toBeNull()
    expect(horizonBox).not.toBeNull()
    expect(Math.abs(batchBox!.height - horizonBox!.height)).toBeLessThanOrEqual(2)

    await audienceInput.fill('50')
    await incrementalInput.fill('250000')
    await submitBtn.click()

    await expect(formSection.getByText(/run #2/i)).toBeVisible()
    await expect(formSection.getByLabel('Skenario kampanye')).toContainText('ASSUMPTION_ONLY')
    expect(submittedPayload).toMatchObject({
      source_batch_id: pkg.batchId,
      horizon_months: 3,
      scenario: {
        planned_audience_size: 50,
        assumed_incremental_revenue_per_customer: 250000,
      },
    })

    for (const vp of [
      { width: 1440, height: 900 },
      { width: 1366, height: 768 },
      { width: 768, height: 1024 },
      { width: 375, height: 812 },
    ]) {
      await page.setViewportSize(vp)
      const overflow = await formSection.evaluate((el) => el.scrollWidth > el.clientWidth + 1)
      expect(overflow).toBe(false)
    }
  })

  test('preserves valid forecast data when manual refresh fails with HTTP 504 and recovers on retry', async ({ page }) => {
    let failForecast = false
    await page.route('**/api/**', (route) => {
      const url = new URL(route.request().url())
      const json = (body: unknown, status = 200) =>
        route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
      if (url.pathname === '/api/auth/me') {
        return json({ id: 1, email: 'analyst@example.com', roles: ['analyst'] })
      }
      if (url.pathname === '/api/forecasts/revenue') {
        if (failForecast) return json({ detail: 'Gateway timeout' }, 504)
        return json(forecast)
      }
      return json(standardMockResponse(url.pathname, url.searchParams, pkg) ?? [])
    })
    await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-stale-preserve'))
    await page.goto('/')

    const region = panel(page)
    const trendChart = region.getByRole('img', { name: /Grafik tren pendapatan aktual dibandingkan proyeksi baseline/ })
    await expect(trendChart).toBeVisible()

    // Trigger refresh that fails with HTTP 504; previously valid chart must remain visible
    failForecast = true
    await region.getByRole('button', { name: 'Muat ulang' }).click()
    await expect(region.getByRole('alert')).toContainText(/HTTP 504|Gateway timeout/i)
    await expect(trendChart).toBeVisible()

    // Retry recovers and clears alert
    failForecast = false
    await region.getByRole('button', { name: 'Coba Lagi Proyeksi' }).click()
    await expect(region.getByRole('alert')).toHaveCount(0)
    await expect(trendChart).toBeVisible()
  })
})
