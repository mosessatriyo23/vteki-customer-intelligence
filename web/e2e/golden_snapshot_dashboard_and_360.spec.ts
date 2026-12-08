import { expect, test } from '@playwright/test'

const PR94_BATCH_ID = '96c661afeeadbafd9e892ef0c271e30beac5f5d4ca9dbafc962e5f4d2a43d1ea'

function makeSubset100Snapshots() {
  const lifecycles = ['Active', 'Loyal', 'At Risk', 'New']
  const rfms = ['555', '444', '332', '221']
  return Array.from({ length: 100 }, (_, i) => {
    const idx = String(i + 1).padStart(4, '0')
    return {
      golden_customer_id: `11111111-2222-4333-8444-00000000${idx}`,
      cutoff_at: '2026-09-06T23:59:59+07:00',
      generated_at: '2026-12-03T10:00:00+00:00',
      identity_registry_version: 'vteki-identity-v1.1',
      rule_version: 'c360-development-v1',
      source_batch_id: PR94_BATCH_ID,
      identity_status: 'PROVISIONAL',
      source_identity_count: 1,
      transaction_count: 5 + (i % 4),
      retained_revenue: 1000000 + i * 10000,
      visit_count: 3 + (i % 3),
      renewal_count: i % 2,
      lifecycle: lifecycles[i % lifecycles.length],
      rfm_code: rfms[i % rfms.length],
    }
  })
}

async function setupMockApi(
  page: import('@playwright/test').Page,
  snapshots: ReturnType<typeof makeSubset100Snapshots>,
) {
  let fixtureSampleCalls = 0
  const goldenRequests: string[] = []

  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname

    if (path === '/api/auth/login') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          access_token: 'test-token-golden',
          token_type: 'bearer',
          expires_in: 1800,
          user: { id: 1, email: 'admin@example.com', roles: ['admin'] },
        }),
      })
    }
    if (path === '/api/auth/me') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ id: 1, email: 'admin@example.com', roles: ['admin'] }),
      })
    }
    if (path === '/api/customers/fixture-sample') {
      fixtureSampleCalls += 1
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ total: 0, catalog_total: 0, offset: 0, limit: 100, segments: [], items: [] }),
      })
    }
    if (path === '/api/customers/golden') {
      goldenRequests.push(url.search)
      const batchParam = url.searchParams.get('source_batch_id')
      const statusParam = url.searchParams.get('identity_status')
      const filtered = snapshots.filter(
        (s) =>
          (!batchParam || s.source_batch_id === batchParam) &&
          (!statusParam || s.identity_status === statusParam),
      )
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(filtered),
      })
    }
    if (path.startsWith('/api/customers/golden/') && path.endsWith('/provenance')) {
      const goldenId = path.split('/')[4]
      const snap = snapshots.find((s) => s.golden_customer_id === goldenId) ?? snapshots[0]
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          golden_customer_id: goldenId,
          source: 'customer360.profile_snapshots',
          snapshot: snap,
          mapping: [],
          reviews: [],
          audit: [],
        }),
      })
    }
    if (path === '/api/customers') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' })
    }
    if (path === '/api/monitoring/dashboard') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ drift: [], campaign_measurements: [], audit: [], pipeline_runs: [] }),
      })
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' })
  })

  return {
    getFixtureSampleCalls: () => fixtureSampleCalls,
    getGoldenRequests: () => goldenRequests,
  }
}

test.describe('Golden Snapshot Integration — Dashboard & Customer 360', () => {
  test('renders 100 PROVISIONAL Golden snapshots on Dashboard and Customer 360 without fixture fallback', async ({
    page,
  }) => {
    const snapshots = makeSubset100Snapshots()
    const tracker = await setupMockApi(page, snapshots)

    await page.goto('/')
    await page.getByLabel('Email').fill('admin@example.com')
    await page.getByRole('textbox', { name: 'Kata sandi' }).fill('TestPass123!')
    await page.getByRole('button', { name: 'Masuk' }).click()
    await expect(page.getByRole('button', { name: 'Keluar' })).toBeVisible()

    // Dashboard separates CRM customers from Golden customers and shows Model Approval summary
    await expect(page.locator('.metric-grid')).toContainText('Pelanggan CRM')
    await expect(page.locator('.metric-grid')).toContainText('Pelanggan Golden')
    await expect(page.getByLabel('Ringkasan Model & Status Approval')).toBeVisible()

    // Dashboard Golden summary panel assertions
    const dashPanel = page.locator('.golden-dashboard-panel')
    await expect(dashPanel).toBeVisible()
    await expect(dashPanel).toContainText('Ringkasan Pelanggan Terpadu (100)')
    await expect(dashPanel).toContainText('GOLDEN SNAPSHOT · HASIL INGEST SCHEMA-V2')
    await expect(dashPanel).toContainText('PROVISIONAL (100)')
    await expect(dashPanel).toContainText('96c661afeead')
    await expect(dashPanel).toContainText('vteki-identity-v1.1')
    await expect(dashPanel).toContainText('c360-development-v1')
    await expect(dashPanel).toContainText('Nilai pelanggan (CLV) & Churn')
    await expect(dashPanel).toContainText('Belum ada skor yang disetujui untuk NBA')
    await expect(dashPanel).toContainText('Active')
    await expect(dashPanel).toContainText('RFM 555')

    // Zero legacy fixture calls on Production path
    expect(tracker.getFixtureSampleCalls()).toBe(0)

    // Navigate directly to Golden 360 from Dashboard
    await page.getByRole('button', { name: /Buka Golden 360/i }).click()
    await expect(page.getByRole('tab', { name: /Golden Snapshot \(100\)/i })).toHaveAttribute(
      'aria-selected',
      'true',
    )

    // Pagination for subset 100
    const custPagination = page.locator('.customer-layout .pagination-bar')
    await expect(custPagination).toContainText('1–10 dari 100 pelanggan (halaman 1/10)')
    await custPagination.getByRole('button', { name: 'Berikutnya', exact: true }).click()
    await expect(custPagination).toContainText('11–20 dari 100 pelanggan (halaman 2/10)')

    // Profile 360 Golden Snapshot section assertions
    const profile = page.locator('.profile-panel')
    await expect(profile).toContainText('Nama pelanggan belum terhubung')
    await expect(profile).toContainText('RINGKASAN GOLDEN SNAPSHOT (SCHEMA-V2)')
    await expect(profile).toContainText('customer360.profile_snapshots')
    await expect(profile).toContainText('PROVISIONAL')
    await expect(profile).toContainText('Cutoff data')
    await expect(profile).toContainText('Jumlah transaksi')
    await expect(profile).toContainText('Retained revenue')
    await expect(profile).toContainText('Jumlah kunjungan')
    await expect(profile).toContainText('Renewal')
    await expect(profile).toContainText('Kode RFM')
    await expect(profile).toContainText('Nilai pelanggan: Belum tersedia')
    await expect(profile).toContainText('Belum tersedia')

    // Filter by source_batch_id and identity_status triggers API query params
    await page.getByLabel('Filter source batch').selectOption(PR94_BATCH_ID)
    await page.getByLabel('Filter status identitas').selectOption('PROVISIONAL')
    await expect
      .poll(() =>
        tracker
          .getGoldenRequests()
          .some((q) => q.includes(`source_batch_id=${PR94_BATCH_ID}`) && q.includes('identity_status=PROVISIONAL')),
      )
      .toBe(true)

    expect(tracker.getFixtureSampleCalls()).toBe(0)
  })

  test('shows honest empty state on Dashboard when 0 Golden snapshots exist in DB', async ({ page }) => {
    const tracker = await setupMockApi(page, [])

    await page.goto('/')
    await page.getByLabel('Email').fill('admin@example.com')
    await page.getByRole('textbox', { name: 'Kata sandi' }).fill('TestPass123!')
    await page.getByRole('button', { name: 'Masuk' }).click()
    await expect(page.getByRole('button', { name: 'Keluar' })).toBeVisible()

    const dashPanel = page.locator('.golden-dashboard-panel')
    await expect(dashPanel).toContainText('Belum ada Golden snapshot hasil ingest schema-v2')
    expect(tracker.getFixtureSampleCalls()).toBe(0)
  })
})
