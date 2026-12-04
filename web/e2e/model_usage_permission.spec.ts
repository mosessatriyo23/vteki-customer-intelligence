import { expect, Page, test } from '@playwright/test'

const syntheticLabel = 'SINTETIS, bukan hasil model'

type MockOptions = {
  roles?: string[]
  reviewStatus?: 'pending_review' | 'reviewed' | 'rejected'
  usageApproved?: boolean | null
  usageFailure?: 'grant' | 'revoke'
}

function mockRun(options: MockOptions = {}) {
  const roles = options.roles ?? ['admin']
  const run = {
    id: 71,
    model_version: 'SINTETIS-churn-demo-1',
    feature_set_version: 'SINTETIS-features-1',
    label_version: 'SINTETIS-labels-1',
    prediction_type: 'CHURN',
    producer_version: 'SINTETIS-producer-1',
    manifest_hash: 'synthetic-manifest-hash',
    record_count: 1,
    review_status: options.reviewStatus ?? 'reviewed',
    submitted_by: 10,
    imported_at: '2026-11-30T00:00:00Z',
    reviewed_by: (options.reviewStatus ?? 'reviewed') === 'pending_review' ? null : 11,
    reviewed_at: (options.reviewStatus ?? 'reviewed') === 'pending_review' ? null : '2026-11-30T00:01:00Z',
    review_note: (options.reviewStatus ?? 'reviewed') === 'pending_review' ? null : 'Synthetic review only',
    usage_approved: options.usageApproved ?? null,
    usage_decided_by: options.usageApproved ? 1 : null,
    usage_decided_at: options.usageApproved ? '2026-11-30T00:02:00Z' : null,
    usage_note: options.usageApproved ? 'Demo grant' : null,
    model_author: options.usageApproved ? 10 : null,
    serving_ready: options.usageApproved ? null : false,
    readiness_scope: 'NOT_EVALUATED_PER_CUSTOMER' as const,
    manifest: {
      development_only: true,
      synthetic_label: syntheticLabel,
    },
  }
  const usageRequests: Array<Record<string, unknown>> = []
  let usageFailure = options.usageFailure

  return {
    run,
    usageRequests,
    async install(page: Page) {
      await page.addInitScript(() => {
        window.localStorage.setItem('vteki.access-token', 'ui-test-token')
      })
      await page.route('**/api/**', async (route) => {
        const request = route.request()
        const url = new URL(request.url())
        const path = url.pathname.replace(/^\/api/, '')
        const json = (body: unknown, status = 200) => route.fulfill({ status, json: body })

        if (path === '/auth/me') return json({ id: roles.includes('admin') ? 1 : 11, email: 'ui@example.com', roles })
        if (path === '/customers') return json([])
        if (path === '/campaigns') return json([])
        if (path === '/governance/identity-reviews') return json([])
        if (path === '/governance/nba-decisions') return json([])
        if (path === '/monitoring/dashboard') return json({ drift: [], campaign_measurements: [], audit: [], pipeline_runs: [] })
        if (path === '/model-predictions/runs' && request.method() === 'GET') return json([{ ...run }])
        if (path === '/model-predictions/runs/71/records') {
          return json({
            total: 1,
            offset: 0,
            records: [{
              id: 501,
              customer_id: 'synthetic-golden-id',
              cutoff_at: '2026-11-30T00:00:00Z',
              prediction_date: null,
              score: 0.92,
              band: 'VERY_HIGH',
              contract_status: 'CONTRACT_COMPLIANT',
              reason_codes: [],
              source_record: { synthetic_label: syntheticLabel },
              identity_status: 'APPROVED',
              application_customer: null,
              mapping_candidate: null,
            }],
          })
        }
        if (path === '/model-predictions/runs/71/review' && request.method() === 'POST') {
          const body = request.postDataJSON() as { decision: string; review_note: string }
          Object.assign(run, {
            review_status: body.decision,
            reviewed_by: 11,
            reviewed_at: '2026-11-30T00:05:00Z',
            review_note: body.review_note,
          })
          return json({ ...run })
        }
        if (path === '/model-predictions/runs/71/usage' && request.method() === 'POST') {
          const body = request.postDataJSON() as Record<string, unknown>
          usageRequests.push(body)
          const approved = body.approved === true
          if ((approved && usageFailure === 'grant') || (!approved && usageFailure === 'revoke')) {
            usageFailure = undefined
            return json({ detail: 'Usage decision rejected by API fixture.' }, 409)
          }
          Object.assign(run, {
            usage_approved: approved,
            usage_decided_by: roles.includes('admin') ? 1 : 11,
            usage_decided_at: '2026-11-30T00:10:00Z',
            usage_note: body.note,
            model_author: approved ? body.model_author : run.model_author,
            serving_ready: approved ? null : false,
          })
          return json({ ...run })
        }
        return json({ detail: `Unexpected mocked API request: ${request.method()} ${path}` }, 404)
      })
    },
  }
}

async function openModelRun(page: Page) {
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Keluar' })).toBeVisible()
  await page.getByRole('navigation', { name: 'Main navigation' }).getByText('Tinjau Hasil Model').click()
  await page.getByRole('button', { name: /SINTETIS-churn-demo-1/ }).click()
}

function usagePanel(page: Page) {
  return page.getByRole('region', { name: 'Usage permission' })
}

test.describe('Model usage permission UI', () => {
  test('admin grants and revokes only after API confirmation', async ({ page }) => {
    const api = mockRun()
    await api.install(page)
    page.on('dialog', (dialog) => dialog.accept())
    await openModelRun(page)

    await expect(page.getByText(syntheticLabel, { exact: true })).toBeVisible()
    await expect(usagePanel(page).getByRole('heading', { name: 'Reviewed; permission not granted' })).toBeVisible()
    await page.getByLabel('Catatan izin pakai').fill('SINTETIS, evaluasi demo saja')
    await page.getByRole('button', { name: 'Beri izin pakai' }).click()
    await expect(usagePanel(page).getByRole('heading', { name: 'Usage permission granted' })).toBeVisible()
    expect(api.usageRequests[0]).toEqual({
      approved: true,
      model_author: 10,
      note: 'SINTETIS, evaluasi demo saja',
    })

    await page.getByLabel('Catatan izin pakai').fill('Demo selesai; cabut izin')
    await page.getByRole('button', { name: 'Cabut izin pakai' }).click()
    await expect(usagePanel(page).getByRole('heading', { name: 'Usage permission revoked' })).toBeVisible()
    expect(api.usageRequests[1]).toEqual({ approved: false, note: 'Demo selesai; cabut izin' })
    await expect(usagePanel(page).getByText(/Evaluasi NBA berikutnya diperlukan/)).toBeVisible()
  })

  test('review does not automatically grant usage permission', async ({ page }) => {
    const api = mockRun({ roles: ['analyst'], reviewStatus: 'pending_review' })
    await api.install(page)
    await openModelRun(page)
    await page.getByLabel('Catatan pemeriksa').fill('Pemeriksaan independen sintetis.')
    await page.getByRole('button', { name: 'Catat sudah ditinjau' }).click()
    await expect(usagePanel(page).getByRole('heading', { name: 'Reviewed; permission not granted' })).toBeVisible()
    await expect(usagePanel(page).getByText(/tidak dapat memberi atau mencabut izin/)).toBeVisible()
    await expect(page.getByRole('button', { name: 'Beri izin pakai' })).toHaveCount(0)
    expect(api.run.usage_approved).toBeNull()
    expect(api.usageRequests).toHaveLength(0)
  })

  test('analyst has no active grant or revoke controls', async ({ page }) => {
    const api = mockRun({ roles: ['analyst'] })
    await api.install(page)
    await openModelRun(page)
    await expect(page.getByRole('button', { name: 'Beri izin pakai' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Cabut izin pakai' })).toHaveCount(0)
    await expect(usagePanel(page).getByText(/Not authorized:/)).toBeVisible()
  })

  test('permission API error leaves displayed state unchanged', async ({ page }) => {
    const api = mockRun({ usageFailure: 'grant' })
    await api.install(page)
    page.on('dialog', (dialog) => dialog.accept())
    await openModelRun(page)
    await page.getByLabel('Catatan izin pakai').fill('SINTETIS, evaluasi demo saja')
    await page.getByRole('button', { name: 'Beri izin pakai' }).click()
    await expect(page.getByRole('alert').filter({ hasText: 'Usage decision rejected by API fixture.' })).toBeVisible()
    await expect(usagePanel(page).getByRole('heading', { name: 'Reviewed; permission not granted' })).toBeVisible()
    expect(api.run.usage_approved).toBeNull()
  })

  test('revocation API error does not claim the score is no longer permitted', async ({ page }) => {
    const api = mockRun({ usageApproved: true, usageFailure: 'revoke' })
    await api.install(page)
    page.on('dialog', (dialog) => dialog.accept())
    await openModelRun(page)
    await page.getByLabel('Catatan izin pakai').fill('Percobaan revoke')
    await page.getByRole('button', { name: 'Cabut izin pakai' }).click()
    await expect(page.getByRole('alert').filter({ hasText: 'Usage decision rejected by API fixture.' })).toBeVisible()
    await expect(usagePanel(page).getByRole('heading', { name: 'Usage permission granted' })).toBeVisible()
    expect(api.run.usage_approved).toBe(true)
  })
})
