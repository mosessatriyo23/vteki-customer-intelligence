// MOCK-ONLY: no Neon, cloud, or credentials. Every /api response is mocked with the exact
// shapes of api/golden_customers.py; all values are derived at test time from
// fixtures/demo_packages/SINTETIS-demo100-20261205.zip (see e2e/generatorZip.ts).
import { readFileSync } from 'node:fs'
import { expect, test, type Page } from '@playwright/test'
import { apiRow, consentFromZip, loadGeneratorPackage, pageFor, summaryFor, ZIP_SHA256, type GoldenRow } from './generatorZip'

const basePkg = loadGeneratorPackage()
const pkg = basePkg

// Live Neon state reported 2026-12-08: all 100 Golden APPROVED, and core.customers holds the
// generator CRM rows linked to their Golden IDs with segment = lifecycle.
const approvedRows = pkg.rows.map((row) => ({ ...row, identity_status: 'APPROVED' }))
function coreCustomersFrom(rows: GoldenRow[]) {
  return rows.map((row, index) => ({
    id: index + 1,
    customer_code: row.crm_customer_code,
    full_name: row.crm_customer_name,
    email: '',
    segment: row.lifecycle,
    ltv: null,
    churn_risk: null,
    next_best_action: null,
    created_at: row.cutoff_at,
    golden_customer_id: row.golden_customer_id,
  }))
}
const idr = (amount: number) =>
  new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(amount)

type Overrides = {
  page?: (search: URLSearchParams) => { status: number; body: unknown } | null
  summary?: () => { status: number; body: unknown } | null
  provenance?: (goldenId: string) => { status: number; body: unknown } | null
  coreCustomers?: unknown[]
  rows?: GoldenRow[]
  // Raw override per exact path (status + body), e.g. to fail /api/customers.
  raw?: Record<string, { status: number; body: unknown }>
}

async function mockApi(page: Page, overrides: Overrides = {}) {
  const pkg = overrides.rows ? { ...basePkg, rows: overrides.rows } : basePkg
  const calls = { fixture: 0, page: [] as string[], summary: [] as string[], golden: [] as string[] }
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
    const raw = overrides.raw?.[path]
    if (raw) return json(raw.body, raw.status)
    if (path === '/api/auth/me') return json({ id: 1, email: 'admin@example.com', roles: ['admin'] })
    if (path === '/api/customers/fixture-sample') {
      calls.fixture += 1
      return json({ detail: 'fixture must not be called' }, 500)
    }
    if (path === '/api/customers/golden/page') {
      calls.page.push(url.search)
      const custom = overrides.page?.(url.searchParams)
      if (custom) return json(custom.body, custom.status)
      return json(pageFor(pkg.rows, pkg.batchId, url.searchParams))
    }
    if (path === '/api/customers/golden/summary') {
      calls.summary.push(url.search)
      const custom = overrides.summary?.()
      if (custom) return json(custom.body, custom.status)
      return json(summaryFor(pkg.rows, pkg.batchId, url.searchParams.get('identity_status')))
    }
    if (path.startsWith('/api/customers/golden/') && path.endsWith('/provenance')) {
      const goldenId = decodeURIComponent(path.split('/')[4])
      const custom = overrides.provenance?.(goldenId)
      if (custom) return json(custom.body, custom.status)
      const row = pkg.rows.find((candidate) => candidate.golden_customer_id === goldenId) ?? pkg.rows[0]
      return json({
        golden_customer_id: goldenId,
        source: 'customer360.profile_snapshots',
        snapshot: apiRow(row),
        mapping: row.crm_customer_code
          ? [{ source_customer_id: row.crm_customer_code, source_batch_id: pkg.batchId, registry_version: pkg.registry, assignment_type: 'NEW', assigned_at: row.cutoff_at }]
          : [],
        review_audit: [],
        audit: [],
      })
    }
    if (path === '/api/customers/golden') {
      calls.golden.push(url.search)
      const limit = Number(url.searchParams.get('limit') ?? 50)
      const batch = url.searchParams.get('source_batch_id')
      return json(pkg.rows.filter((row) => !batch || row.source_batch_id === batch).slice(0, limit).map(apiRow))
    }
    if (path === '/api/customers') return json(overrides.coreCustomers ?? [])
    const consent = path.match(/^\/api\/customers\/golden\/([^/]+)\/consent$/)
    if (consent) return json(consentFromZip(decodeURIComponent(consent[1])))
    if (path === '/api/monitoring/dashboard') return json({ drift: [], campaign_measurements: [], audit: [], pipeline_runs: [] })
    if (path === '/api/decisions/summary') {
      return json({
        window_limit: 500, window_size: 0, total_evaluated: 0, by_status: {}, top_actions: [], no_action_count: 0,
        active_count: 0, no_action_ratio: null, suppression_breakdown: [], serving_ready_count: 0,
        expected_value_count: 0, expected_value_total: null, simulated_count: 0, is_simulated: false,
        score_overview: { records: 0, high_churn_count: null, avg_clv_amount: null, clv_count: 0, simulated_count: 0, is_simulated: false },
      })
    }
    if (path === '/api/monitoring/metrics') {
      return json({
        window_limit: 500, window_size: 0, total_evaluated: 0, top_actions: [], suppression_breakdown: [],
        no_action_vs_active: { no_action: 0, active: 0, no_action_ratio: null },
        ev_projection: { serving_ready_count: 0, expected_value_count: 0, expected_value_total: null, scope: 'serving_ready_only' },
        is_simulated: false, simulated_count: 0,
      })
    }
    if (path === '/api/forecasts') {
      return json({ status: 'AWAITING_OUTCOMES', label: 'ASSUMPTION_ONLY', horizons_months: [1, 2, 3], currency: 'IDR', scenarios: null, reason: 'Belum ada hasil kampanye' })
    }
    return json([])
  })
  return calls
}

async function openCustomer360(page: Page) {
  await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-mock'))
  await page.goto('/customers')
  await expect(page.getByRole('button', { name: 'Keluar' })).toBeVisible()
}

// For flows where the session may end before the shell settles.
async function openCustomerShellOnly(page: Page) {
  await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-mock'))
  await page.goto('/customers')
}

const goldenTab = (page: Page) => page.getByRole('tab', { name: /Golden Snapshot/ })
const table = (page: Page) => page.locator('.customer-layout .customer-table')
const pagination = (page: Page) => page.locator('.customer-layout .pagination-bar')

test.describe('Customer 360 — generator dataset (mock-only, values from generator ZIP)', () => {
  test('generator ZIP is the pinned package', () => {
    expect(pkg.zipSha256).toBe(ZIP_SHA256)
    expect(pkg.batchId).toBe('159972783102139e427e8c3d86c4a398f750e56a866a043e934e90b4d9a09345')
    expect(pkg.rows.length).toBe(pkg.evidence.profiles)
  })

  test('Golden tab is primary, server-paginated, pinned to batch, and honest about CLV', async ({ page }) => {
    const calls = await mockApi(page)
    await openCustomer360(page)
    const total = pkg.evidence.profiles as number
    const pageCount = Math.ceil(total / 10)

    await expect(goldenTab(page)).toHaveAttribute('aria-selected', 'true')
    await expect(goldenTab(page)).toContainText(`(${total.toLocaleString('id-ID')})`)
    await expect(page.getByRole('tab', { name: /Fixture/i })).toHaveCount(0)
    await expect(pagination(page)).toContainText(`1–10 dari ${total} pelanggan (halaman 1/${pageCount})`)

    const headers = table(page).locator('thead th')
    await expect(headers).toContainText(['Lifecycle', 'Tier CLV', 'Pendapatan teramati (bukan CLV)'])
    await expect(headers.filter({ hasText: /^Segmen$/ })).toHaveCount(0)
    await expect(page.locator('.customer-layout')).toContainText('12 bulan')
    await expect(page.locator('.customer-layout')).toContainText('pendapatan, bukan laba')

    const first: GoldenRow = pkg.rows[0]
    const firstRow = table(page).locator('tbody tr').first()
    await expect(firstRow).toContainText(first.crm_customer_name ?? 'Nama pelanggan belum terhubung')
    await expect(firstRow).toContainText(first.lifecycle ?? 'Belum tersedia')
    await expect(firstRow).toContainText(idr(first.retained_revenue))
    const tierCells = table(page).locator('tbody td.clv-tier-cell')
    await expect(tierCells).toHaveCount(10)
    for (const text of await tierCells.allInnerTexts()) expect(text.trim()).toBe('Belum dihitung')
    // Tier is never derived from CRM membership_tier.
    if (first.membership_tier) await expect(firstRow).not.toContainText(first.membership_tier)

    await pagination(page).getByRole('button', { name: 'Berikutnya', exact: true }).click()
    await expect(pagination(page)).toContainText(`11–20 dari ${total} pelanggan (halaman 2/${pageCount})`)
    await expect(table(page).locator('tbody tr').first()).toContainText(pkg.rows[10].golden_customer_id.slice(0, 8))
    expect(calls.page.some((search) => search.includes('offset=10'))).toBe(true)

    for (const search of [...calls.page, ...calls.summary, ...calls.golden]) {
      expect(new URLSearchParams(search).get('source_batch_id')).toBe(pkg.batchId)
    }
    expect(calls.fixture).toBe(0)

    const heading = page.locator('.page-heading')
    await expect(heading).toContainText(`Dataset generator · batch ${pkg.batchId.slice(0, 8)}…`)
    await expect(heading).not.toContainText('Data Contoh / Simulasi Demo')
    await expect(page.locator('.customer-layout')).not.toContainText('Data Contoh / Simulasi Demo')
  })

  test('summary failure shows "tidak diketahui", never 0', async ({ page }) => {
    await mockApi(page, { summary: () => ({ status: 500, body: { detail: 'boom' } }) })
    await openCustomer360(page)
    await expect(goldenTab(page)).toContainText('tidak diketahui')
    await expect(goldenTab(page)).not.toContainText('(0)')
  })

  test('summary with negative total is rejected as unknown', async ({ page }) => {
    await mockApi(page, { summary: () => ({ status: 200, body: { ...summaryFor(pkg.rows, pkg.batchId), total: -1 } }) })
    await openCustomer360(page)
    await expect(goldenTab(page)).toContainText('tidak diketahui')
  })

  test('page with null row or negative revenue is rejected; nothing rendered', async ({ page }) => {
    await mockApi(page, {
      page: (search) => {
        const body = pageFor(pkg.rows, pkg.batchId, search)
        return { status: 200, body: { ...body, items: [null, { ...body.items[1], retained_revenue: -5 }] } }
      },
    })
    await openCustomer360(page)
    await expect(page.locator('.customer-layout [role="alert"]')).toContainText('tidak valid')
    await expect(table(page)).toHaveCount(0)
  })

  test('null retained revenue shows "Belum tersedia", not Rp0', async ({ page }) => {
    await mockApi(page, {
      page: (search) => {
        const body = pageFor(pkg.rows, pkg.batchId, search)
        return { status: 200, body: { ...body, items: body.items.map((item, index) => (index === 0 ? { ...item, retained_revenue: null } : item)) } }
      },
    })
    await openCustomer360(page)
    const firstRow = table(page).locator('tbody tr').first()
    await expect(firstRow.locator('td.observed-revenue-cell')).toHaveText('Belum tersedia')
    await expect(firstRow).not.toContainText(idr(0))
  })

  test('401 on /page expires the session; 403 keeps the user logged in', async ({ page }) => {
    await mockApi(page, { page: () => ({ status: 401, body: { detail: 'expired' } }) })
    await openCustomer360(page)
    await expect(page.getByRole('button', { name: 'Masuk' })).toBeVisible()
    expect(await page.evaluate(() => window.localStorage.getItem('vteki.access-token'))).toBeNull()
  })

  test('403 on /page shows error without logout', async ({ page }) => {
    await mockApi(page, { page: () => ({ status: 403, body: { detail: 'Akses ditolak' } }) })
    await openCustomer360(page)
    await expect(page.locator('.customer-layout [role="alert"]')).toContainText('Akses ditolak')
    await expect(page.getByRole('button', { name: 'Keluar' })).toBeVisible()
  })

  test('401 on /summary expires the session', async ({ page }) => {
    await mockApi(page, { summary: () => ({ status: 401, body: { detail: 'expired' } }) })
    await openCustomer360(page)
    await expect(page.getByRole('button', { name: 'Masuk' })).toBeVisible()
  })

  test('401 on /provenance expires the session', async ({ page }) => {
    await mockApi(page, { provenance: () => ({ status: 401, body: { detail: 'expired' } }) })
    await openCustomer360(page)
    await expect(page.getByRole('button', { name: 'Masuk' })).toBeVisible()
  })

  test('provenance without arrays is shown as unavailable', async ({ page }) => {
    await mockApi(page, {
      provenance: (goldenId) => ({ status: 200, body: { golden_customer_id: goldenId, source: 'customer360.profile_snapshots', snapshot: null } }),
    })
    await openCustomer360(page)
    await expect(page.locator('.profile-panel')).toContainText('Provenance tidak tersedia')
  })

  test('CRM tab shows core.customers rows linked to generator Golden IDs', async ({ page }) => {
    const linked = pkg.rows.filter((row) => row.crm_customer_code).slice(0, 3)
    const coreCustomers = linked.map((row, index) => ({
      id: index + 1,
      customer_code: row.crm_customer_code,
      full_name: row.crm_customer_name,
      email: '',
      segment: 'CRM',
      ltv: null,
      churn_risk: null,
      next_best_action: null,
      created_at: row.cutoff_at,
      golden_customer_id: row.golden_customer_id,
    }))
    const calls = await mockApi(page, { coreCustomers })
    await openCustomer360(page)
    await page.getByRole('tab', { name: /Data Sistem/ }).click()
    const rows = table(page).locator('tbody tr')
    await expect(rows).toHaveCount(linked.length)
    await expect(rows.first()).toContainText(linked[0].crm_customer_name!)
    await expect(rows.first()).toContainText(linked[0].lifecycle ?? 'Belum tersedia')
    await expect(rows.first().locator('td.observed-revenue-cell')).toHaveText(idr(linked[0].retained_revenue))
    expect(calls.fixture).toBe(0)
  })

  test('live state: 100 linked CRM rows and APPROVED Golden work on both tabs with Lifecycle column', async ({ page }) => {
    const total = pkg.evidence.profiles as number
    const calls = await mockApi(page, { rows: approvedRows, coreCustomers: coreCustomersFrom(approvedRows) })
    await openCustomer360(page)

    // Golden tab
    await expect(goldenTab(page)).toContainText(`(${total})`)
    await expect(page.locator('.provenance-strip').first()).toContainText(`APPROVED (${total})`)
    await expect(table(page).locator('thead th').filter({ hasText: /^Segmen$/ })).toHaveCount(0)

    // CRM tab: same table, same columns, rows linked to Golden IDs
    const crmTab = page.getByRole('tab', { name: /Data Sistem/ })
    await expect(crmTab).toContainText(`(${total})`)
    await crmTab.click()
    await expect(table(page).locator('thead th')).toContainText(['Lifecycle', 'Tier CLV', 'Pendapatan teramati (bukan CLV)'])
    await expect(table(page).locator('thead th').filter({ hasText: /^Segmen$/ })).toHaveCount(0)
    await expect(pagination(page)).toContainText(`1–10 dari ${total} pelanggan`)
    const first = approvedRows[0]
    const firstRow = table(page).locator('tbody tr').first()
    await expect(firstRow).toContainText(first.crm_customer_name!)
    await expect(firstRow).toContainText(first.golden_customer_id.slice(0, 8))
    await expect(firstRow).toContainText(first.lifecycle!)
    await expect(firstRow.locator('td.clv-tier-cell')).toHaveText('Belum dihitung')
    await expect(page.locator('.page-heading')).toContainText(`Dataset generator · batch ${pkg.batchId.slice(0, 8)}…`)
    await expect(page.locator('.customer-layout')).not.toContainText('Data Contoh / Simulasi Demo')
    expect(calls.fixture).toBe(0)
  })

  test('profile shows fail-closed consent derived from the ZIP consent events', async ({ page }) => {
    await mockApi(page, { rows: approvedRows, coreCustomers: coreCustomersFrom(approvedRows) })
    await openCustomer360(page)
    const section = page.getByRole('region', { name: 'Consent pelanggan' })
    await expect(section).toContainText('CONSENT (FAIL-CLOSED)')
    const goldenId = approvedRows[0].golden_customer_id
    const expected = consentFromZip(goldenId)
    const labels: Record<string, string> = {
      OPT_IN: 'Diizinkan', OPT_OUT: 'Ditolak', EXPIRED: 'Kedaluwarsa', UNKNOWN: 'Tidak diketahui', NO_RECORD: 'Tidak ada catatan',
    }
    for (const channel of expected.channels) {
      const row = section.locator('tbody tr').filter({ hasText: channel.channel_code }).filter({ hasText: channel.purpose })
      await expect(row).toContainText(labels[channel.effective_state])
    }
  })

  test('CRM row whose Golden snapshot is not loaded falls back to its own lifecycle segment', async ({ page }) => {
    const [linked] = approvedRows
    const crm = { ...coreCustomersFrom([linked])[0], golden_customer_id: null }
    await mockApi(page, { rows: approvedRows, coreCustomers: [crm] })
    await openCustomer360(page)
    await page.getByRole('tab', { name: /Data Sistem/ }).click()
    const row = table(page).locator('tbody tr').first()
    await expect(row.locator('td').nth(2)).toHaveText(linked.lifecycle!)
    await expect(row.locator('td.observed-revenue-cell')).toHaveText('Belum tersedia')
  })

  test('/page failure shows "Total tidak diketahui", not "0 dari 0"', async ({ page }) => {
    await mockApi(page, { page: () => ({ status: 500, body: { detail: 'boom' } }) })
    await openCustomer360(page)
    await expect(pagination(page)).toContainText('Total tidak diketahui')
    await expect(pagination(page)).not.toContainText('0 dari 0')
  })

  test('/customers failure shows CRM count as unknown on tab and dashboard', async ({ page }) => {
    await mockApi(page, { raw: { '/api/customers': { status: 500, body: { detail: 'db down' } } } })
    await openCustomer360(page)
    await expect(page.getByRole('tab', { name: /Data Sistem/ })).toContainText('tidak diketahui')
    await page.getByRole('navigation', { name: 'Main navigation' }).getByText('Ringkasan', { exact: true }).click()
    await expect(page.locator('.metric-grid')).toContainText('Pelanggan CRM')
    await expect(page.locator('.metric-grid article').filter({ hasText: 'Pelanggan CRM' })).toContainText('tidak diketahui')
  })

  test('/customers/golden failure shows Golden count as unknown on dashboard', async ({ page }) => {
    await mockApi(page, { raw: { '/api/customers/golden': { status: 500, body: { detail: 'db down' } } } })
    await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-mock'))
    await page.goto('/')
    await expect(page.locator('.metric-grid article').filter({ hasText: 'Pelanggan Golden' })).toContainText('tidak diketahui')
    await expect(page.locator('.golden-dashboard-panel')).toContainText('tidak diketahui')
  })

  test('dashboard observed revenue is unknown when any row lacks revenue', async ({ page }) => {
    const rows = pkg.rows.map((row, index) => (index === 0 ? { ...row, retained_revenue: null as unknown as number } : row))
    await mockApi(page, { rows })
    await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-mock'))
    await page.goto('/')
    const card = page.locator('.golden-kpi-card').filter({ hasText: 'Pendapatan teramati (bukan CLV)' })
    await expect(card).toContainText('tidak diketahui')
  })

  test('malformed decisions summary and monitoring metrics do not blank the app', async ({ page }) => {
    await mockApi(page, {
      raw: {
        '/api/decisions/summary': { status: 200, body: { is_simulated: false } },
        '/api/monitoring/metrics': { status: 200, body: { is_simulated: false } },
      },
    })
    await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-mock'))
    await page.goto('/')
    await expect(page.locator('.metric-grid')).toBeVisible()
    await page.getByRole('navigation', { name: 'Main navigation' }).getByText('Rekomendasi Tindakan Berikutnya', { exact: true }).click()
    await expect(page.getByLabel('Ringkasan keputusan NBA')).toBeVisible()
    await page.getByRole('navigation', { name: 'Main navigation' }).getByText('Pemantauan & Riwayat Aktivitas', { exact: true }).click()
    await expect(page.getByLabel('Metrik keputusan dan proyeksi')).toBeVisible()
  })

  test('401 on CRM customer provenance expires the session', async ({ page }) => {
    await mockApi(page, {
      rows: approvedRows,
      coreCustomers: coreCustomersFrom(approvedRows.slice(0, 2)),
      raw: { '/api/customers/1/provenance': { status: 401, body: { detail: 'expired' } } },
    })
    await openCustomerShellOnly(page)
    await expect(page.getByRole('button', { name: 'Masuk' })).toBeVisible()
  })

  test('CRM CSV export uses the Lifecycle header', async ({ page }) => {
    await mockApi(page, { rows: approvedRows, coreCustomers: coreCustomersFrom(approvedRows.slice(0, 2)) })
    await openCustomer360(page)
    await page.getByRole('tab', { name: /Data Sistem/ }).click()
    const downloadPromise = page.waitForEvent('download')
    await page.getByRole('button', { name: /Ekspor CSV/i }).click()
    const download = await downloadPromise
    const content = readFileSync((await download.path())!, 'utf8')
    expect(content).toContain('"crm_customer_id","full_name","lifecycle","nilai_pelanggan","golden_customer_id","tercatat"')
    expect(content).toContain(`"${approvedRows[0].lifecycle}"`)
  })

  test('Golden snapshot panel shows the pinned batch as a fixed label, not a dropdown', async ({ page }) => {
    await mockApi(page)
    await openCustomer360(page)
    const panel = page.locator('.golden-panel')
    await expect(panel.getByLabel('Filter batch Golden Snapshot')).toHaveCount(0)
    await expect(panel).toContainText(`Dataset generator · batch ${pkg.batchId.slice(0, 8)}…`)
  })

  test('other pages do not carry the always-on simulation badge', async ({ page }) => {
    await mockApi(page)
    await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-mock'))
    await page.goto('/campaigns')
    await expect(page.getByRole('button', { name: 'Keluar' })).toBeVisible()
    await expect(page.locator('.page-heading')).not.toContainText('Data Contoh / Simulasi Demo')
  })
})
