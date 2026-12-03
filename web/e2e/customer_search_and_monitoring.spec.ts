import { expect, test } from '@playwright/test'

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
      return route.fulfill({ json: [] })
    })

    await page.goto('/')
    await page.locator('button.nav-item[title="Customer 360"]').click()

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
    await expect(page.getByRole('alert').filter({ hasText: 'Simulated search failure' })).toBeVisible()
    await page.getByRole('button', { name: 'Coba lagi' }).click()
    await expect(page.getByText('SINTETIS-B').first()).toBeVisible()

    // Monitoring cards: error state + retry -> clean empty state
    await page.locator('button.nav-item[title="Pemantauan & Riwayat Aktivitas"]').click()
    await page.getByRole('button', { name: 'Muat ulang' }).click()
    await expect(page.getByText('Belum ada metrik model drift dari API.')).toBeVisible()
    await expect(
      page.getByText('Belum ada hasil kampanye untuk ditampilkan. Hasil muncul setelah simulasi kampanye selesai.'),
    ).toBeVisible()
  })
})
