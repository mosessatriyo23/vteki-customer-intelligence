// MOCK-ONLY: deterministic verification of partial data loading, HTTP 500/503/401/403,
// network failure, graceful degradation, and per-section retry without synthetic fallbacks.
import { expect, test, type Page } from '@playwright/test'
import { loadGeneratorPackage, standardMockResponse } from './generatorZip'

const pkg = loadGeneratorPackage()

type RouteFailure =
  | { status: number; body?: unknown }
  | { abort: 'failed' | 'timedout' }

async function openWithOverrides(
  page: Page,
  overrides: Record<string, RouteFailure | (() => RouteFailure | null)> = {},
) {
  const counts: Record<string, number> = {}
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    counts[path] = (counts[path] ?? 0) + 1
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })

    if (path === '/api/auth/me') {
      return json({ id: 1, email: 'admin@example.com', roles: ['admin'] })
    }

    const spec = overrides[path]
    const resolved = typeof spec === 'function' ? spec() : spec
    if (resolved) {
      if ('abort' in resolved) return route.abort(resolved.abort)
      return json(resolved.body ?? { detail: 'Internal server error' }, resolved.status)
    }

    return json(standardMockResponse(path, url.searchParams, pkg) ?? [])
  })
  await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-mock'))
  await page.goto('/')
  return counts
}

test.describe('Partial data loading, HTTP 500 graceful degradation, and per-section retry', () => {
  test('1. all endpoints succeed: no partial loading banner shown', async ({ page }) => {
    await openWithOverrides(page)
    await expect(page.getByRole('region', { name: 'Proyeksi pendapatan', exact: true })).toBeVisible()
    await expect(page.locator('.api-alert')).toHaveCount(0)
  })

  test('2. Golden Customer fails (500), Monitoring succeeds: mentions only Golden Customer and keeps other sections', async ({ page }) => {
    await openWithOverrides(page, {
      '/api/customers/golden': { status: 500, body: { detail: 'Internal server error' } },
    })
    const alert = page.locator('.api-alert')
    await expect(alert).toBeVisible()
    await expect(alert).toContainText('Sebagian data belum dapat dimuat (Golden Customer). Bagian lain tetap ditampilkan.')
    await expect(alert).not.toContainText('monitoring')
    await expect(alert).not.toContainText('/customers/golden')
    await expect(page.getByRole('region', { name: 'Proyeksi pendapatan', exact: true })).toBeVisible()
  })

  test('3. Monitoring fails (500), Golden Customer succeeds: mentions only monitoring and keeps Golden Customer', async ({ page }) => {
    await openWithOverrides(page, {
      '/api/monitoring/dashboard': { status: 500, body: { detail: 'Internal server error' } },
    })
    const alert = page.locator('.api-alert')
    await expect(alert).toBeVisible()
    await expect(alert).toContainText('Sebagian data belum dapat dimuat (monitoring). Bagian lain tetap ditampilkan.')
    await expect(alert).not.toContainText('Golden Customer')
    await expect(page.getByRole('region', { name: 'Proyeksi pendapatan', exact: true })).toBeVisible()
  })

  test('4. Golden Customer and Monitoring both fail (500): shows exact partial message and keeps dashboard usable', async ({ page }) => {
    await openWithOverrides(page, {
      '/api/customers/golden': { status: 500, body: { detail: 'Internal server error' } },
      '/api/monitoring/dashboard': { status: 500, body: { detail: 'Internal server error' } },
    })
    const alert = page.locator('.api-alert')
    await expect(alert).toBeVisible()
    await expect(alert).toContainText(
      'Sebagian data belum dapat dimuat (Golden Customer, monitoring). Bagian lain tetap ditampilkan.',
    )
    await expect(page.getByRole('button', { name: 'Coba Lagi Golden Customer' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Coba Lagi Monitoring' })).toBeVisible()
    await expect(page.getByRole('region', { name: 'Proyeksi pendapatan', exact: true })).toBeVisible()
  })

  test('5. another section (campaigns) fails while Golden Customer and Monitoring succeed', async ({ page }) => {
    await openWithOverrides(page, {
      '/api/campaigns': { status: 503, body: { detail: 'Service unavailable' } },
    })
    const alert = page.locator('.api-alert')
    await expect(alert).toBeVisible()
    await expect(alert).toContainText('Sebagian data belum dapat dimuat (kampanye). Bagian lain tetap ditampilkan.')
    await expect(alert).not.toContainText('Golden Customer')
    await expect(alert).not.toContainText('monitoring')
  })

  test('6. all core workspace endpoints fail: shows full-failure error state, not partial loading message', async ({ page }) => {
    await openWithOverrides(page, {
      '/api/customers': { status: 500 },
      '/api/customers/golden': { status: 500 },
      '/api/campaigns': { status: 500 },
      '/api/governance/identity-reviews': { status: 500 },
      '/api/governance/nba-decisions': { status: 500 },
      '/api/monitoring/dashboard': { status: 500 },
      '/api/model-predictions/runs': { status: 500 },
      '/api/decisions/summary': { status: 500 },
      '/api/monitoring/metrics': { status: 500 },
      '/api/forecasts': { status: 500 },
    })
    const alert = page.locator('.api-alert')
    await expect(alert).toBeVisible()
    await expect(alert).toContainText('Seluruh data dashboard belum dapat dimuat')
    await expect(alert).not.toContainText('Sebagian data belum dapat dimuat')
  })

  test('7. HTTP 401 on Golden Customer expires session cleanly without partial banner', async ({ page }) => {
    await openWithOverrides(page, {
      '/api/customers/golden': { status: 401, body: { detail: 'Invalid or expired access token' } },
    })
    await expect(page.getByRole('heading', { name: 'Masuk ke platform' })).toBeVisible()
    expect(await page.evaluate(() => window.localStorage.getItem('vteki.access-token'))).toBeNull()
  })

  test('8. HTTP 403 on Golden Customer shows partial banner without logout, retry button, or technical leakage', async ({ page }) => {
    await openWithOverrides(page, {
      '/api/customers/golden': { status: 403, body: { detail: 'Forbidden' } },
    })
    const alert = page.locator('.api-alert')
    await expect(alert).toContainText('Sebagian data belum dapat dimuat (Golden Customer). Bagian lain tetap ditampilkan.')
    await expect(page.getByRole('button', { name: 'Coba Lagi Golden Customer' })).toHaveCount(0)
    await expect(page.getByRole('heading', { name: 'Masuk ke platform' })).toHaveCount(0)
  })

  test('9. network disconnect on monitoring degrades gracefully without breaking dashboard', async ({ page }) => {
    await openWithOverrides(page, {
      '/api/monitoring/dashboard': { abort: 'failed' },
    })
    const alert = page.locator('.api-alert')
    await expect(alert).toContainText('Sebagian data belum dapat dimuat (monitoring). Bagian lain tetap ditampilkan.')
    await expect(page.getByRole('region', { name: 'Proyeksi pendapatan', exact: true })).toBeVisible()
  })

  test('10. per-section retry recovers Golden Customer without reloading other sections', async ({ page }) => {
    let goldenAttempts = 0
    const counts = await openWithOverrides(page, {
      '/api/customers/golden': () => {
        goldenAttempts += 1
        return goldenAttempts === 1 ? { status: 500 } : null
      },
    })
    const alert = page.locator('.api-alert')
    await expect(alert).toContainText('Sebagian data belum dapat dimuat (Golden Customer). Bagian lain tetap ditampilkan.')
    const campaignsBefore = counts['/api/campaigns'] ?? 0

    await page.getByRole('button', { name: 'Coba Lagi Golden Customer' }).click()
    await expect(alert).toHaveCount(0)
    expect(goldenAttempts).toBe(2)
    expect(counts['/api/campaigns']).toBe(campaignsBefore)
  })

  test('11. retry fails again: keeps error state for monitoring and preserves valid sections', async ({ page }) => {
    let monAttempts = 0
    await openWithOverrides(page, {
      '/api/monitoring/dashboard': () => {
        monAttempts += 1
        return { status: 503 }
      },
    })
    const alert = page.locator('.api-alert')
    await expect(alert).toContainText('Sebagian data belum dapat dimuat (monitoring). Bagian lain tetap ditampilkan.')

    await page.getByRole('button', { name: 'Coba Lagi Monitoring' }).click()
    await expect(alert).toContainText('Sebagian data belum dapat dimuat (monitoring). Bagian lain tetap ditampilkan.')
    expect(monAttempts).toBeGreaterThanOrEqual(2)
    await expect(page.getByRole('region', { name: 'Proyeksi pendapatan', exact: true })).toBeVisible()
  })

  test('12. NBA and Model 503 + Forecasting 503 degrade gracefully and recover independently on per-section retry', async ({ page }) => {
    let failNba = true
    let failModel = true
    let failForecast = true
    const counts = await openWithOverrides(page, {
      '/api/governance/nba-decisions': () => (failNba ? { status: 503, body: { detail: 'Database busy' } } : null),
      '/api/model-predictions/runs': () => (failModel ? { status: 503, body: { detail: 'Database busy' } } : null),
      '/api/forecasts/revenue': () => (failForecast ? { status: 503, body: { detail: 'Database busy' } } : null),
    })

    const alert = page.locator('.api-alert')
    await expect(alert).toContainText(
      'Sebagian data belum dapat dimuat (keputusan NBA, model). Bagian lain tetap ditampilkan.',
    )
    const forecastRegion = page.getByRole('region', { name: 'Proyeksi pendapatan', exact: true })
    await expect(forecastRegion.getByRole('alert')).toContainText('HTTP 503')
    await expect(forecastRegion.getByRole('button', { name: 'Coba Lagi Proyeksi' })).toBeVisible()

    const goldenBefore = counts['/api/customers/golden'] ?? 0
    failNba = false
    await page.getByRole('button', { name: 'Coba Lagi Keputusan NBA' }).click()
    await expect(alert).toContainText('Sebagian data belum dapat dimuat (model). Bagian lain tetap ditampilkan.')
    await expect(alert).not.toContainText('keputusan NBA')
    expect(counts['/api/customers/golden']).toBe(goldenBefore)

    failModel = false
    await page.getByRole('button', { name: 'Coba Lagi Data Model' }).click()
    await expect(alert).toHaveCount(0)

    failForecast = false
    await forecastRegion.getByRole('button', { name: 'Coba Lagi Proyeksi' }).click()
    await expect(forecastRegion.getByRole('alert')).toHaveCount(0)
    await expect(forecastRegion.getByRole('img', { name: /Grafik pendapatan bulanan teramati dan proyeksi/ })).toBeVisible()
  })

  test('13. summary endpoint failure names exact failed summary section and recovers via independent retry', async ({ page }) => {
    let failDecisionsSummary = true
    const counts = await openWithOverrides(page, {
      '/api/decisions/summary': () => (failDecisionsSummary ? { status: 503, body: { detail: 'Database busy' } } : null),
    })
    const alert = page.locator('.api-alert')
    await expect(alert).toBeVisible()
    await expect(alert).toContainText(
      'Sebagian data belum dapat dimuat (ringkasan dashboard). Bagian lain tetap ditampilkan.',
    )
    await expect(alert).not.toContainText('ringkasan monitoring')
    await expect(alert).not.toContainText('ringkasan proyeksi')

    const goldenBefore = counts['/api/customers/golden'] ?? 0
    const forecastsBefore = counts['/api/forecasts'] ?? 0
    failDecisionsSummary = false
    await page.getByRole('button', { name: 'Coba Lagi Ringkasan Dashboard' }).click()
    await expect(alert).toHaveCount(0)
    expect(counts['/api/customers/golden']).toBe(goldenBefore)
    expect(counts['/api/forecasts']).toBe(forecastsBefore)
  })

  test('wave 3 requests (reviews, models) do not start before wave 1 (customers, golden) settles', async ({ page }) => {
    let wave1Resolved = false
    let wave3StartedBeforeWave1Settled = false

    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url())
      const p = url.pathname
      const json = (body: unknown, status = 200) =>
        route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
      if (p === '/api/auth/me') return json({ id: 1, email: 'admin@example.com', roles: ['admin'] })
      if (p === '/api/customers' || p === '/api/customers/golden') {
        await new Promise((r) => setTimeout(r, 80))
        wave1Resolved = true
        return json(standardMockResponse(p, url.searchParams, pkg) ?? [])
      }
      if (p === '/api/governance/identity-reviews' || p === '/api/model-predictions/runs') {
        if (!wave1Resolved) wave3StartedBeforeWave1Settled = true
        return json(standardMockResponse(p, url.searchParams, pkg) ?? [])
      }
      return json(standardMockResponse(p, url.searchParams, pkg) ?? [])
    })

    await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-wave-order'))
    await page.goto('/')
    await expect(page.getByRole('region', { name: 'Proyeksi pendapatan', exact: true })).toBeVisible()
    await expect.poll(() => wave1Resolved).toBe(true)
    expect(wave3StartedBeforeWave1Settled).toBe(false)
  })

  test('HTTP 504 server timeout on /monitoring/metrics degrades independently and recovers on retry', async ({ page }) => {
    let failMetrics = true
    await openWithOverrides(page, {
      '/api/monitoring/metrics': () => (failMetrics ? { status: 504, body: { detail: 'Gateway timeout' } } : null),
    })

    const alert = page.locator('.api-alert')
    await expect(alert).toBeVisible()
    await expect(alert).toContainText('ringkasan monitoring')
    await expect(alert).not.toContainText('ringkasan dashboard')
    await expect(alert).not.toContainText('ringkasan proyeksi')

    failMetrics = false
    await page.getByRole('button', { name: 'Coba Lagi Ringkasan Monitoring' }).click()
    await expect(alert).toHaveCount(0)
  })
})
