// MOCK-ONLY: no Neon, cloud, or credentials. Values come from the generator ZIP via e2e/generatorZip.ts.
// Covers the Dashboard entry path (login -> Golden panel -> "Buka Golden 360" -> profile section);
// list/page/summary edge cases live in customer360_generator_dataset.spec.ts.
import { expect, test, type Page } from '@playwright/test'
import { loadGeneratorPackage, standardMockResponse, type GoldenRow } from './generatorZip'

const pkg = loadGeneratorPackage()

async function setupMockApi(page: Page, rows: GoldenRow[]) {
  let fixtureSampleCalls = 0
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
    if (path === '/api/auth/login') {
      return json({
        access_token: 'test-token-golden',
        token_type: 'bearer',
        expires_in: 1800,
        user: { id: 1, email: 'admin@example.com', roles: ['admin'] },
      })
    }
    if (path === '/api/auth/me') return json({ id: 1, email: 'admin@example.com', roles: ['admin'] })
    if (path === '/api/customers/fixture-sample') {
      fixtureSampleCalls += 1
      return json({ detail: 'fixture must not be called' }, 500)
    }
    if (path.startsWith('/api/customers/golden/') && path.endsWith('/provenance')) {
      const goldenId = decodeURIComponent(path.split('/')[4])
      const { membership_tier: _ignored, ...snapshot } = rows.find((r) => r.golden_customer_id === goldenId) ?? rows[0]
      return json({ golden_customer_id: goldenId, source: 'customer360.profile_snapshots', snapshot, mapping: [], review_audit: [], audit: [] })
    }
    if (path === '/api/customers') return json([])
    return json(standardMockResponse(path, url.searchParams, { rows, batchId: pkg.batchId }) ?? [])
  })
  return { getFixtureSampleCalls: () => fixtureSampleCalls }
}

async function login(page: Page) {
  await page.goto('/')
  await page.getByLabel('Email').fill('admin@example.com')
  await page.getByRole('textbox', { name: 'Kata sandi' }).fill('TestPass123!')
  await page.getByRole('button', { name: 'Masuk' }).click()
  await expect(page.getByRole('button', { name: 'Keluar' })).toBeVisible()
}

test.describe('Golden Snapshot Integration — Dashboard & Customer 360', () => {
  test('Dashboard Golden panel opens Golden 360 with generator rows and no fixture fallback', async ({ page }) => {
    const total = pkg.rows.length
    const tracker = await setupMockApi(page, pkg.rows)
    await login(page)

    await expect(page.locator('.metric-grid')).toContainText('Pelanggan CRM')
    await expect(page.locator('.metric-grid')).toContainText('Pelanggan Golden')
    await expect(page.getByLabel('Ringkasan Model & Status Approval')).toBeVisible()

    const dashPanel = page.locator('.golden-dashboard-panel')
    await expect(dashPanel).toContainText(`Ringkasan Pelanggan Terpadu (${total})`)
    await expect(dashPanel).toContainText(`Dataset generator · batch ${pkg.batchId.slice(0, 8)}…`)
    await expect(dashPanel).toContainText(pkg.rows[0].identity_registry_version)
    await expect(dashPanel).toContainText(pkg.rows[0].rule_version)
    await expect(dashPanel).toContainText('Pendapatan teramati (bukan CLV)')
    await expect(dashPanel).not.toContainText('Data Contoh / Simulasi Demo')

    await page.getByRole('button', { name: /Buka Golden 360/i }).click()
    await expect(page.getByRole('tab', { name: new RegExp(`Golden Snapshot \\(${total}\\)`) })).toHaveAttribute('aria-selected', 'true')

    const pagination = page.locator('.customer-layout .pagination-bar')
    await expect(pagination).toContainText(`1–10 dari ${total} pelanggan`)
    await pagination.getByRole('button', { name: 'Berikutnya', exact: true }).click()
    await expect(pagination).toContainText(`11–20 dari ${total} pelanggan`)

    const profile = page.locator('.profile-panel')
    await expect(profile).toContainText('RINGKASAN GOLDEN SNAPSHOT (SCHEMA-V2)')
    for (const label of ['Cutoff data', 'Jumlah transaksi', 'Jumlah kunjungan', 'Renewal', 'Kode RFM']) {
      await expect(profile).toContainText(label)
    }

    expect(tracker.getFixtureSampleCalls()).toBe(0)
  })

  test('shows honest empty state on Dashboard when 0 Golden snapshots exist in DB', async ({ page }) => {
    const tracker = await setupMockApi(page, [])
    await login(page)
    await expect(page.locator('.golden-dashboard-panel')).toContainText('Belum ada Golden snapshot hasil ingest schema-v2')
    expect(tracker.getFixtureSampleCalls()).toBe(0)
  })
})
