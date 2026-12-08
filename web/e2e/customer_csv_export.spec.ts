import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'

type MockBehavior = {
  customers: Array<Record<string, unknown>>
  exportStatus?: number
  exportDetail?: string
}

async function setupExportApi(page: import('@playwright/test').Page, behavior: MockBehavior) {
  let customerCalls = 0
  const exportQueries: string[] = []

  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname

    if (path === '/api/auth/login') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          access_token: 'secret-token-must-never-appear-in-csv',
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
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          total: 0,
          catalog_total: 100,
          source_total: 2440,
          offset: 0,
          limit: 100,
          segments: [],
          items: [],
        }),
      })
    }
    if (path === '/api/customers') {
      customerCalls += 1
      exportQueries.push(url.search)
      if (behavior.exportStatus && behavior.exportStatus >= 400 && customerCalls > 1) {
        return route.fulfill({
          status: behavior.exportStatus,
          contentType: 'application/json',
          body: JSON.stringify({ detail: behavior.exportDetail ?? 'Export error' }),
        })
      }
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(behavior.customers),
      })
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

  return { getExportQueries: () => exportQueries }
}

async function loginAndOpenCustomers(page: import('@playwright/test').Page) {
  await page.goto('/')
  await page.getByLabel('Email').fill('admin@example.com')
  await page.getByRole('textbox', { name: 'Kata sandi' }).fill('TestPass123!')
  await page.getByRole('button', { name: 'Masuk' }).click()
  await expect(page.getByRole('button', { name: 'Keluar' })).toBeVisible()
  await page.getByRole('navigation', { name: 'Main navigation' }).getByText('Customer 360', { exact: true }).click()
  await expect(page.getByRole('button', { name: /Ekspor CSV/i })).toBeVisible()
}

test.describe('Customer CSV Export', () => {
  test('downloads UTF-8 CSV with commas, quotes, newlines, non-ASCII, and no leaked token', async ({ page }) => {
    const tracker = await setupExportApi(page, {
      customers: [
        {
          id: 101,
          customer_code: 'CRM-0001',
          full_name: 'Budi, "Santoso" — Éléonore',
          email: 'budi@example.com',
          segment: 'Gold',
          ltv: null,
          churn_risk: null,
          next_best_action: null,
          golden_customer_id: null,
          created_at: '2026-09-06T10:00:00Z',
        },
      ],
    })

    await loginAndOpenCustomers(page)
    const downloadPromise = page.waitForEvent('download')
    await page.getByRole('button', { name: /Ekspor CSV/i }).click()
    const download = await downloadPromise
    expect(download.suggestedFilename()).toBe('vteki-customers.csv')

    const filePath = await download.path()
    expect(filePath).toBeTruthy()
    const content = readFileSync(filePath!, 'utf8')
    expect(content.startsWith('\uFEFF')).toBe(true)
    expect(content).toContain('"crm_customer_id","full_name","segment","nilai_pelanggan","golden_customer_id","tercatat"')
    expect(content).toContain('"CRM-0001","Budi, ""Santoso"" — Éléonore","Gold","Nilai pelanggan: Belum tersedia"')
    expect(content).not.toContain('secret-token-must-never-appear-in-csv')
    expect(tracker.getExportQueries().length).toBeGreaterThanOrEqual(2)
    await expect(page.getByText(/Ekspor CSV berhasil: 1 pelanggan/i)).toBeVisible()
  })

  test('downloads header-only CSV and shows informative notice when data is empty', async ({ page }) => {
    await setupExportApi(page, { customers: [] })
    await loginAndOpenCustomers(page)
    await page.getByRole('tab', { name: /Data Sistem/i }).click()

    const downloadPromise = page.waitForEvent('download')
    await page.getByRole('button', { name: /Ekspor CSV/i }).click()
    const download = await downloadPromise
    const filePath = await download.path()
    const content = readFileSync(filePath!, 'utf8')

    expect(content).toContain('"crm_customer_id","full_name","segment","nilai_pelanggan","golden_customer_id","tercatat"')
    await expect(page.getByText(/Ekspor CSV selesai \(0 baris data/i)).toBeVisible()
  })

  test('shows clear error banner when export permission is denied (403)', async ({ page }) => {
    await setupExportApi(page, {
      customers: [],
      exportStatus: 403,
      exportDetail: 'Insufficient role for customer export',
    })
    await loginAndOpenCustomers(page)
    await page.getByRole('tab', { name: /Data Sistem/i }).click()

    await page.getByRole('button', { name: /Ekspor CSV/i }).click()
    await expect(page.getByRole('alert')).toContainText('Gagal mengekspor CSV: Insufficient role for customer export')
  })

  test('shows clear error banner when export API fails (500)', async ({ page }) => {
    await setupExportApi(page, {
      customers: [],
      exportStatus: 500,
      exportDetail: 'Database unavailable',
    })
    await loginAndOpenCustomers(page)
    await page.getByRole('tab', { name: /Data Sistem/i }).click()

    await page.getByRole('button', { name: /Ekspor CSV/i }).click()
    await expect(page.getByRole('alert')).toContainText('Gagal mengekspor CSV: Database unavailable')
  })
})
