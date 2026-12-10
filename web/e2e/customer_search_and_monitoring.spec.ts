// MOCK-ONLY: all /api responses are mocked; Golden/decision shapes come from e2e/generatorZip.ts.
import { expect, test } from '@playwright/test'
import { loadGeneratorPackage, standardMockResponse } from './generatorZip'

const generatorPkg = loadGeneratorPackage()
const fallback = (url: URL) => ({ json: standardMockResponse(url.pathname, url.searchParams, generatorPkg) ?? [] })

const CUSTOMERS = [
  {
    id: 5,
    customer_code: 'SINTETIS-A',
    full_name: 'SINTETIS-A',
    email: 'sintetis.a@example.com',
    segment: 'SINTETIS_CAPSTONE',
    ltv: null,
    churn_risk: null,
    next_best_action: null,
    created_at: '2026-12-02T12:00:00Z',
    golden_customer_id: 'aba55f0c-9737-46f5-82da-ee5ff4cf782a',
  },
  {
    id: 6,
    customer_code: 'SINTETIS-B',
    full_name: 'SINTETIS-B',
    email: 'sintetis.b@example.com',
    segment: 'GROWTH',
    ltv: null,
    churn_risk: null,
    next_best_action: null,
    created_at: '2026-12-02T12:00:00Z',
    golden_customer_id: 'd6adc13d-7618-4c4b-8a5f-bb999a6ad236',
  },
]

test.describe('Customer search & Monitoring states', () => {
  test('empty CRM database stays empty and never requests fixture data', async ({ page }) => {
    let fixtureRequested = false
    await page.addInitScript(() => {
      window.localStorage.setItem('vteki.access-token', 'mock-admin-token')
    })
    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url())
      if (url.pathname.endsWith('/api/auth/me')) {
        return route.fulfill({ json: { id: 5, email: 'demo@example.com', roles: ['admin'] } })
      }
      if (url.pathname.endsWith('/api/customers/fixture-sample')) {
        fixtureRequested = true
        return route.fulfill({ status: 500, json: { detail: 'fixture must not be called' } })
      }
      if (url.pathname.endsWith('/api/customers')) return route.fulfill({ json: [] })
      return route.fulfill(fallback(url))
    })

    await page.goto('/')
    await page.locator('button.nav-item[title="Customer 360"]').click()
    await page.getByRole('tab', { name: /Data Sistem/ }).click()
    await expect(page.getByText(/Belum ada data pelanggan CRM asli/)).toBeVisible()
    await expect(page.getByText('Fixture Customer')).toHaveCount(0)
    expect(fixtureRequested).toBe(false)
  })

  test('Customer search calls backend API, handles no-match, clear, filter, and API error retry', async ({
    page,
  }) => {
    let failNextSearch = false
    let failNextMonitoring = true

    await page.addInitScript(() => {
      window.localStorage.setItem('vteki.access-token', 'mock-admin-token')
    })

    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url())
      if (url.pathname.endsWith('/api/auth/me')) {
        return route.fulfill({ json: { id: 5, email: 'christ.decider@vteki.demo', roles: ['admin'] } })
      }
      if (url.pathname.endsWith('/api/customers')) {
        const q = (url.searchParams.get('q') ?? '').toLowerCase()
        const seg = url.searchParams.get('segment') ?? ''
        if (failNextSearch) {
          failNextSearch = false
          return route.fulfill({ status: 500, json: { detail: 'Simulated search failure' } })
        }
        const filtered = CUSTOMERS.filter((c) => {
          const matchQ =
            !q ||
            c.customer_code.toLowerCase().includes(q) ||
            c.full_name.toLowerCase().includes(q) ||
            (c.golden_customer_id ?? '').toLowerCase().includes(q)
          const matchSeg = !seg || c.segment === seg
          return matchQ && matchSeg
        })
        return route.fulfill({ json: filtered })
      }
      if (url.pathname.endsWith('/api/monitoring/dashboard')) {
        if (failNextMonitoring) {
          failNextMonitoring = false
          return route.fulfill({ status: 500, json: { detail: 'Monitoring temporarily unavailable' } })
        }
        return route.fulfill({ json: { drift: [], campaign_measurements: [], audit: [], pipeline_runs: [] } })
      }
      return route.fulfill(fallback(url))
    })

    await page.goto('/')
    await page.locator('button.nav-item[title="Customer 360"]').click()
    await page.getByRole('tab', { name: /Data Sistem/ }).click()

    // Match via Enter & Search button
    const searchInput = page.getByLabel('Search customers')
    await searchInput.fill('SINTETIS-A')
    await page.getByRole('button', { name: 'Cari', exact: true }).click()
    await expect(page.getByText('SINTETIS-A').first()).toBeVisible()
    await expect(page.getByText('SINTETIS-B')).toHaveCount(0)

    // No match shows clean empty state
    await searchInput.fill('TIDAK-ADA-999')
    await searchInput.press('Enter')
    await expect(page.getByText('Tidak ada pelanggan dengan kata kunci “TIDAK-ADA-999”.')).toBeVisible()

    // Clear button restores results
    await page.getByLabel('Bersihkan pencarian').click()
    await expect(page.getByText('SINTETIS-B').first()).toBeVisible()

    // Combined filter + search
    await page.getByLabel('Filter segmen').selectOption('GROWTH')
    await searchInput.fill('SINTETIS')
    await page.getByRole('button', { name: 'Cari', exact: true }).click()
    await expect(page.getByText('SINTETIS-B').first()).toBeVisible()
    await expect(page.getByText('SINTETIS-A')).toHaveCount(0)

    // API error shows error alert + retry works without fake data
    failNextSearch = true
    await page.getByRole('button', { name: 'Cari', exact: true }).click()
    const searchAlert = page.getByRole('alert').filter({ hasText: 'Simulated search failure' })
    await expect(searchAlert).toBeVisible()
    await searchAlert.getByRole('button', { name: 'Coba lagi' }).click()
    await expect(page.getByText('SINTETIS-B').first()).toBeVisible()

    // Sidebar navigation: no truncated menu labels, clean active state on Customer 360, no horizontal overflow
    await page.locator('button.nav-item[title="Customer 360"]').click()
    const sidebarMetrics = await page.evaluate(() => {
      const aside = document.querySelector('aside.sidebar') as HTMLElement | null
      const scrollArea = document.querySelector('.sidebar-scroll') as HTMLElement | null
      const items = Array.from(document.querySelectorAll('aside.sidebar button.nav-item')) as HTMLElement[]
      const itemChecks = items.map((btn) => {
        const span = btn.querySelector('span') as HTMLElement | null
        const svg = btn.querySelector('svg') as SVGElement | null
        const btnRect = btn.getBoundingClientRect()
        const spanRect = span?.getBoundingClientRect()
        const svgRect = svg?.getBoundingClientRect()
        return {
          label: span?.textContent?.trim() ?? '',
          active: btn.classList.contains('active'),
          truncatedX: span ? span.scrollWidth > span.clientWidth + 1 : false,
          overflowRight: spanRect && btnRect ? spanRect.right > btnRect.right + 1 : false,
          svgWidth: svgRect ? Math.round(svgRect.width) : 0,
          height: Math.round(btnRect.height),
          top: Math.round(btnRect.top),
          bottom: Math.round(btnRect.bottom),
        }
      })
      const overlaps = itemChecks.slice(1).some((cur, idx) => cur.top < itemChecks[idx].bottom - 1)
      return {
        sidebarWidth: aside ? Math.round(aside.getBoundingClientRect().width) : 0,
        scrollAreaOverflowX: scrollArea ? scrollArea.scrollWidth > scrollArea.clientWidth + 1 : false,
        overlaps,
        itemChecks,
      }
    })
    expect(sidebarMetrics.sidebarWidth).toBeGreaterThanOrEqual(280)
    expect(sidebarMetrics.scrollAreaOverflowX).toBe(false)
    expect(sidebarMetrics.overlaps).toBe(false)
    for (const item of sidebarMetrics.itemChecks) {
      expect(item.truncatedX, `Label terpotong: ${item.label}`).toBe(false)
      expect(item.overflowRight, `Label keluar container: ${item.label}`).toBe(false)
      expect(item.svgWidth, `Ikon mengecil pada: ${item.label}`).toBeGreaterThanOrEqual(17)
    }
    expect(sidebarMetrics.itemChecks.some((i) => i.label === 'Rekomendasi Tindakan Berikutnya')).toBe(true)
    expect(sidebarMetrics.itemChecks.some((i) => i.label === 'Pemantauan & Riwayat Aktivitas')).toBe(true)
    expect(sidebarMetrics.itemChecks.some((i) => i.label === 'Customer 360' && i.active)).toBe(true)

    // Monitoring cards: error state + retry -> clean empty state
    await page.locator('button.nav-item[title="Pemantauan & Riwayat Aktivitas"]').click()
    await page.getByRole('button', { name: 'Muat ulang' }).click()
    await expect(page.getByText('Belum ada metrik model drift dari API.')).toBeVisible()
    await expect(
      page.getByText('Belum ada hasil kampanye untuk ditampilkan. Hasil muncul setelah simulasi kampanye selesai.'),
    ).toBeVisible()
  })
})
