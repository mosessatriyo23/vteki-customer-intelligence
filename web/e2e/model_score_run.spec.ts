import { expect, test } from '@playwright/test'
import { GENERATOR_BATCH_ID } from '../src/generatorDataset'

for (const role of ['admin', 'analyst']) {
  test(`${role} creates synthetic score run without review or usage approval`, async ({ page }) => {
    let release!: () => void
    const pending = new Promise<void>((resolve) => { release = resolve })
    const writes: string[] = []
    let created = false
    let runsReads = 0
    const run = {
      id: 72, model_version: 'SINTETIS-dev-score', prediction_type: 'CHURN',
      feature_set_version: 'dev', label_version: 'dev', producer_version: 'dev',
      manifest_hash: 'synthetic', record_count: 1, review_status: 'pending_review',
      submitted_by: 1, imported_at: '2026-12-06T00:00:00Z',
      reviewed_by: null, reviewed_at: null, review_note: null,
      usage_approved: null, model_author: null, serving_ready: false,
      manifest: { development_only: true, synthetic_label: 'SINTETIS, bukan hasil model' },
    }
    await page.addInitScript(() => localStorage.setItem('vteki.access-token', 'ui-test-token'))
    await page.route('**/api/**', async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname.replace(/^\/api/, '')
      const json = (body: unknown, status = 200) => route.fulfill({ status, json: body })
      if (request.method() === 'POST') writes.push(path)
      if (path === '/auth/me') return json({ id: 1, roles: [role], email: 'ui@example.com' })
      if (path === '/monitoring/dashboard') return json({ drift: [], campaign_measurements: [], audit: [], pipeline_runs: [] })
      if (path === '/model-predictions/runs') {
        runsReads++
        return json(created ? [run] : [])
      }
      if (path === '/model-predictions/runs/72/records') return json({ total: 0, offset: 0, records: [] })
      if (path === '/dev/scores/runs') {
        expect(request.method()).toBe('POST')
        expect(request.headers().authorization).toBe('Bearer ui-test-token')
        expect(request.postDataJSON()).toEqual({ source_batch_id: GENERATOR_BATCH_ID, cutoff_at: '2026-12-05T23:59:59+07:00' })
        await pending
        created = true
        return json(run, 201)
      }
      return json([])
    })
    await page.goto('/')
    await page.getByRole('navigation', { name: 'Main navigation' }).getByText('Tinjau Hasil Model').click()
    await expect(page.getByLabel('Batch generator')).toHaveValue(GENERATOR_BATCH_ID)
    await expect(page.getByLabel('Batch generator')).toHaveAttribute('readonly', '')
    await expect(page.getByText(/Maksimal 100/)).toBeVisible()
    await expect(page.getByText(/CLV belum tersedia.*SCHEMA_PARTIAL/)).toBeVisible()
    const beforeReads = runsReads
    await page.getByRole('button', { name: 'Buat skor dev sintetis' }).click()
    await expect(page.getByRole('button', { name: 'Membuat skor…' })).toBeDisabled()
    // Repeated form submission must not create another POST while the first is pending.
    await page.getByRole('form', { name: 'Skor dev sintetis' }).evaluate((form: HTMLFormElement) => form.requestSubmit())
    release()
    await expect(page.getByRole('status').filter({ hasText: /Run #72 dibuat/ })).toBeVisible()
    await expect(page.getByRole('button', { name: /SINTETIS-dev-score/ })).toContainText('Menunggu review')
    await expect(page.getByText('RUN #72 · VERSI SINTETIS-dev-score')).toBeVisible()
    expect(runsReads).toBeGreaterThan(beforeReads)
    expect(writes).toEqual(['/dev/scores/runs'])
  })
}

test('score API conflict stays inline and permits retry; invalid cutoff sends no request', async ({ page }) => {
  let posts = 0
  await page.addInitScript(() => localStorage.setItem('vteki.access-token', 'ui-test-token'))
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname.replace(/^\/api/, '')
    if (path === '/auth/me') return route.fulfill({ json: { id: 1, roles: ['admin'], email: 'ui@example.com' } })
    if (path === '/dev/scores/runs') {
      posts++
      return route.fulfill({ status: 409, json: { detail: 'Synthetic run already exists.' } })
    }
    if (path === '/monitoring/dashboard') return route.fulfill({ json: { drift: [], campaign_measurements: [], audit: [], pipeline_runs: [] } })
    return route.fulfill({ json: [] })
  })
  await page.goto('/')
  await page.getByRole('navigation', { name: 'Main navigation' }).getByText('Tinjau Hasil Model').click()
  await page.getByLabel('Cutoff skor (ISO 8601 dengan zona waktu)').fill('2026-12-05T23:59:59')
  await page.getByRole('button', { name: 'Buat skor dev sintetis' }).click()
  await expect(page.getByRole('alert').filter({ hasText: /Cutoff.*zona waktu/ })).toBeVisible()
  expect(posts).toBe(0)
  await page.getByLabel('Cutoff skor (ISO 8601 dengan zona waktu)').fill('2026-12-05T23:59:59+07:00')
  await page.getByRole('button', { name: 'Buat skor dev sintetis' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'Synthetic run already exists.' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Buat skor dev sintetis' })).toBeEnabled()
  expect(posts).toBe(1)
})
