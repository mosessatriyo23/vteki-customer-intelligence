// MOCK-ONLY: no Neon, cloud, or credentials. Golden rows, CRM names and branches come from
// fixtures/demo_packages/SINTETIS-demo100-20261205.zip; the CHURN record values (score, band,
// reason codes, model version, cutoff, calibration) come from the committed
// fixtures/demo_packages/SINTETIS-churn-review79-20261203.zip. That package has no customer
// overlap with demo100, so its first record is re-keyed onto a demo100 Golden ID; it carries no
// propensity/CLV fields, so those must render as unavailable. API shapes follow
// api/customer_prediction.py and api/campaign_nudge.py.
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { loadGeneratorPackage, parseCsv, standardMockResponse, unzip } from './generatorZip'

const pkg = loadGeneratorPackage()
const CHURN_ZIP = resolve(process.cwd(), '../fixtures/demo_packages/SINTETIS-churn-review79-20261203.zip')
const CHURN_SHA256 = '3543376b077837ecc2091ef97c3314af24330e2ed425e9258ecd52a654c65b91'
const churnBuffer = readFileSync(CHURN_ZIP)
const churnFiles = unzip(churnBuffer)
const churnRecords = churnFiles
  .get('records.jsonl')!
  .toString('utf8')
  .split('\n')
  .filter(Boolean)
  .map((line) => JSON.parse(line) as Record<string, any>)
const demoFiles = unzip(readFileSync(resolve(process.cwd(), '../fixtures/demo_packages/SINTETIS-demo100-20261205.zip')))
const branches = new Map(parseCsv(demoFiles.get('package/branches.csv')!.toString('utf8')).map((row) => [row.branch_code, row.branch_name]))
const crm = new Map(parseCsv(demoFiles.get('package/crm_customers.csv')!.toString('utf8')).map((row) => [row.crm_customer_id, row]))

const VALIDITY_DAYS = 30
// Mirrors api/customer_prediction.latest_prediction for one record at a given instant.
function predictionState(goldenId: string, record: Record<string, any>, now: Date) {
  const cutoff = new Date(record.cutoff_at)
  const validUntil = new Date(cutoff.getTime() + VALIDITY_DAYS * 86_400_000)
  const meta = {
    golden_customer_id: goldenId,
    run_id: 1,
    model_version: record.model_version,
    cutoff_at: record.cutoff_at,
    valid_until: validUntil.toISOString(),
    validity_days: VALIDITY_DAYS,
  }
  if (now > validUntil) return { ...meta, status: 'NOT_SCORED', reason: 'EXPIRED' }
  return {
    ...meta,
    status: 'SCORED',
    reason: null,
    churn_score: record.score,
    churn_band: record.band,
    reason_codes: (record.reason_codes as Array<{ code: string }>).map((item) => item.code),
    reason_texts: [],
    contract_status: record.contract_status,
    calibration_version: record.calibration_version,
    score_is_calibrated: record.score_is_calibrated === true,
    propensity_purchase: record.propensity_purchase ?? null,
    propensity_renew: record.propensity_renew ?? null,
    lifecycle_stage: null,
    clv_amount: record.clv_amount ?? null,
    clv_tier: record.clv_tier ?? null,
    clv_tier_frd: record.clv_tier_frd ?? null,
    clv_fields: {},
    is_simulated: false,
  }
}

const scoredRow = pkg.rows[0]
const expiredRow = pkg.rows[1]
const record = churnRecords[0]
const dayAfterCutoff = new Date(new Date(record.cutoff_at).getTime() + 86_400_000)
const longAfterCutoff = new Date(new Date(record.cutoff_at).getTime() + (VALIDITY_DAYS + 5) * 86_400_000)
function stateFor(goldenId: string, roles: string[]) {
  if (!roles.some((role) => ['admin', 'analyst'].includes(role))) {
    return { golden_customer_id: goldenId, status: 'RESTRICTED', reason: 'INSUFFICIENT_ROLE' }
  }
  if (goldenId === scoredRow.golden_customer_id) return predictionState(goldenId, record, dayAfterCutoff)
  if (goldenId === expiredRow.golden_customer_id) return predictionState(goldenId, churnRecords[1], longAfterCutoff)
  return { golden_customer_id: goldenId, status: 'NOT_SCORED', reason: 'NOT_IN_RUN' }
}

// One CRM customer from the ZIP targeted by an NBA-linked draft campaign.
const target = pkg.rows.find((row) => row.crm_customer_code && crm.get(row.crm_customer_code))!
const targetCrm = crm.get(target.crm_customer_code!)!
const firstName = targetCrm.full_name.split(' ')[0]
const branchName = branches.get(targetCrm.preferred_branch_code)!
// services/decision/nudge/generator.py TEMPLATES["EDUCATION"] filled with ZIP facts.
const educationBody = `Halo ${firstName}, kenali layanan dan produk kami lebih dekat di cabang ${branchName}.`
const coreCustomer = {
  id: 1, customer_code: target.crm_customer_code, full_name: target.crm_customer_name, email: '', segment: target.lifecycle,
  ltv: null, churn_risk: null, next_best_action: null, created_at: target.cutoff_at, golden_customer_id: target.golden_customer_id,
}
const campaigns = [
  {
    id: 7, name: 'Edukasi pelanggan', target_segment: target.lifecycle, channel: 'email_sim', ab_test_ratio: 50, status: 'Draft',
    message_draft: null, approved_by: null, approved_at: null, created_by: 1, created_at: target.cutoff_at,
    nba_decision_id: 11, target_customer_id: 1, latest_execution: null, latest_measurement: null, correlation_id: null,
  },
  {
    id: 8, name: 'Kampanye selesai simulasi', target_segment: target.lifecycle, channel: 'email_sim', ab_test_ratio: 50,
    status: 'Active', message_draft: educationBody, approved_by: 1, approved_at: target.cutoff_at, created_by: 1,
    created_at: target.cutoff_at, nba_decision_id: null, target_customer_id: null, correlation_id: null,
    latest_execution: { job_id: 3, status: 'completed', result: null, attempts: 1 },
    latest_measurement: {
      metric_name: 'campaign_outcomes', observed_value: null, incremental_value: null, source_mode: 'simulated',
      measured_at: target.cutoff_at, measurement_status: 'AWAITING_OUTCOMES',
    },
  },
]
const decisions = [
  {
    id: 21, customer_id: 1, customer_code: target.crm_customer_code, customer_name: target.crm_customer_name,
    golden_customer_id: target.golden_customer_id, recommended_action: 'NO_ACTION', status: 'accepted',
    selected_action: null, overridden_by: null, override_reason: null, created_at: target.cutoff_at,
    rationale: {
      reason: 'Skor model tidak dipakai.', score_unavailable_reason: 'SCORE_EXPIRED', no_action_reason: 'INPUT_SOURCE_UNAVAILABLE',
      unavailable_sources: ['consent'], model_review_status: 'reviewed', serving_ready: false,
    },
  },
]

type Options = { roles?: string[]; nudge?: Record<string, unknown> }
async function open(page: Page, path: string, { roles = ['admin'], nudge }: Options = {}) {
  const calls = { batch: [] as string[][], saved: 0, preview: 0 }
  // api/campaign_message_versions.py shape; nudge-draft stores the template body as a version.
  const versions: Array<Record<string, unknown>> = []
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    const p = url.pathname
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
    if (p === '/api/auth/me') return json({ id: 1, email: 'user@example.com', roles })
    if (p === '/api/customers/golden/latest-predictions') {
      const ids = url.searchParams.getAll('golden_id')
      calls.batch.push(ids)
      return json(ids.map((id) => stateFor(id, roles)))
    }
    const single = p.match(/^\/api\/customers\/golden\/([^/]+)\/latest-prediction$/)
    if (single) return json(stateFor(decodeURIComponent(single[1]), roles))
    if (p === '/api/customers') return json([coreCustomer])
    if (p === '/api/campaigns') return json(campaigns)
    if (p === '/api/governance/nba-decisions') return json(decisions)
    if (p === '/api/campaigns/7/nudge-preview') {
      calls.preview += 1
      return json(nudge)
    }
    if (p === '/api/campaigns/7/nudge-draft') {
      calls.saved += 1
      const version = {
        id: versions.length + 1, campaign_id: 7, version_no: versions.length + 1, source: 'TEMPLATE',
        action_id: nudge?.action_id ?? null, channel: 'email_sim', target_customer_ref: target.golden_customer_id,
        body: nudge?.body, status: 'GENERATED_DRAFT', variables_used: nudge?.variables_used ?? {}, created_by: 1,
        created_at: target.cutoff_at, reviewed_by: null, reviewed_at: null, review_reason: null,
      }
      versions.unshift(version)
      return json({ ...nudge, saved: true, campaign_status: 'Draft', version_id: version.id })
    }
    if (p === '/api/campaigns/7/message-versions') return json(versions)
    return json(standardMockResponse(p, url.searchParams, pkg) ?? [])
  })
  await page.addInitScript(() => window.localStorage.setItem('vteki.access-token', 'token-mock'))
  await page.goto(path)
  await expect(page.getByRole('button', { name: 'Keluar' })).toBeVisible()
  return calls
}

const table = (page: Page) => page.locator('.customer-layout .customer-table')
const nudgeBase = {
  campaign_id: 7, channel: 'email', action_id: 'EDUCATION', golden_customer_id: target.golden_customer_id,
  variables_used: {}, missing_facts: [], violations: [], inputs: {}, requires_human_approval: true,
  generator: 'template-whitelist (no LLM)', escalation: null,
}

test.describe('Module completion UI (mock-only, values from committed ZIPs)', () => {
  test('CHURN package is the pinned committed artefact', () => {
    expect(createHash('sha256').update(churnBuffer).digest('hex')).toBe(CHURN_SHA256)
    expect(record.prediction_type).toBe('CHURN')
    expect(record.clv_tier_frd).toBeUndefined() // package produces no CLV fields
  })

  test('C360 table shows Churn band from the approved run and honest NOT_SCORED reasons', async ({ page }) => {
    const calls = await open(page, '/customers')
    await expect(table(page).locator('thead th')).toContainText(['Churn band', 'Tier CLV'])
    const rows = table(page).locator('tbody tr')
    await expect(rows.first().locator('td.churn-band-cell')).toHaveText(record.band)
    await expect(rows.nth(1).locator('td.churn-band-cell')).toContainText('Belum diskor (EXPIRED)')
    await expect(rows.nth(2).locator('td.churn-band-cell')).toContainText('Belum diskor (NOT_IN_RUN)')
    // No FRD tier in the approved run: tier stays "Belum dihitung".
    await expect(rows.first().locator('td.clv-tier-cell')).toHaveText('Belum dihitung')
    expect(calls.batch[0]).toEqual(pkg.rows.slice(0, 10).map((row) => row.golden_customer_id))
  })

  test('profile shows churn score, reasons, model, validity and propensity status', async ({ page }) => {
    await open(page, '/customers')
    const profile = page.locator('.profile-panel')
    await expect(profile.getByTestId('profile-churn')).toHaveText(record.band)
    const section = profile.locator('.prediction-section')
    await expect(section).toHaveAttribute('data-status', 'SCORED')
    const score = (record.score as number).toLocaleString('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 3 })
    await expect(section).toContainText(`${score} · band ${record.band}`)
    for (const reason of record.reason_codes as Array<{ code: string }>) await expect(section).toContainText(reason.code)
    await expect(section).toContainText(record.model_version)
    await expect(section).toContainText('Pembelian: Belum tersedia · Perpanjangan: Belum tersedia')
    await expect(section).toContainText('skor mentah, belum terkalibrasi')
    await expect(section).toContainText('booking: belum didukung sumber data')
    await expect(profile).toContainText('Belum dihitung (run yang disetujui tidak memuat tier CLV FRD)')
  })

  test('expired profile shows NOT_SCORED with cutoff + 30 days', async ({ page }) => {
    await open(page, '/customers')
    await table(page).locator('tbody tr').nth(1).click()
    const section = page.locator('.profile-panel .prediction-section')
    await expect(section).toHaveAttribute('data-status', 'NOT_SCORED')
    await expect(section).toContainText('Belum diskor (EXPIRED)')
    await expect(section).toContainText(`+ ${VALIDITY_DAYS} hari`)
    await expect(section).toContainText(churnRecords[1].model_version)
  })

  test('roles without model access see a restricted state, not scores', async ({ page }) => {
    await open(page, '/customers', { roles: ['campaign_manager'] })
    await expect(table(page).locator('tbody tr').first().locator('td.churn-band-cell')).toContainText('Akses terbatas')
    await expect(page.locator('.profile-panel').getByTestId('profile-churn')).toHaveText('Akses terbatas')
    await expect(page.locator('.profile-panel')).not.toContainText(record.band)
  })

  test('campaign builds a template nudge draft from ZIP facts and saves it', async ({ page }) => {
    const calls = await open(page, '/campaigns', {
      nudge: {
        ...nudgeBase, status: 'GENERATED_DRAFT', reason: null, body: educationBody,
        detail: 'Draf dibuat. Menunggu persetujuan manusia sebelum dirilis.',
        variables_used: { first_name: firstName, preferred_branch: branchName },
      },
    })
    await page.getByRole('button', { name: 'Kelola versi pesan' }).click()
    const panel = page.getByRole('region', { name: 'Draf nudge untuk Edukasi pelanggan' })
    await expect(panel.locator('.nudge-draft-body')).toHaveText(educationBody)
    await expect(panel).toContainText('tanpa LLM'.toUpperCase())
    await expect(panel).toContainText('persetujuan manusia tetap wajib')
    const versionsPanel = page.getByRole('region', { name: 'Versi pesan untuk Edukasi pelanggan' })
    await expect(versionsPanel).toContainText('Belum ada versi pesan')
    await panel.getByRole('button', { name: 'Pakai draf ini sebagai versi baru' }).click()
    await expect.poll(() => calls.saved).toBe(1)
    await expect(page.getByText('Draf nudge tersimpan sebagai versi pesan baru')).toBeVisible()
    // The saved template body appears as version 1, awaiting another user's approval.
    await expect(versionsPanel.locator('.nudge-draft-body')).toHaveText(educationBody)
    await expect(versionsPanel).toContainText('Versi 1')
    await expect(versionsPanel).toContainText('Menunggu persetujuan')
  })

  test('missing consent blocks the nudge draft with an honest reason', async ({ page }) => {
    await open(page, '/campaigns', {
      nudge: { ...nudgeBase, status: 'BLOCKED', reason: 'CONSENT_UNAVAILABLE', body: null, detail: 'fail-closed' },
    })
    await page.getByRole('button', { name: 'Kelola versi pesan' }).click()
    const panel = page.getByRole('region', { name: 'Draf nudge untuk Edukasi pelanggan' })
    await expect(panel).toContainText('Draf tidak dibuat (CONSENT_UNAVAILABLE)')
    // Readable Indonesian reason (NUDGE_REASON_LABELS), not just the code.
    await expect(panel).toContainText('Data izin kontak (consent K-10) tidak tersedia')
    await expect(panel.getByRole('button', { name: /Pakai draf ini/ })).toHaveCount(0)
  })

  test('attribution explains AWAITING_OUTCOMES instead of "Kosong"', async ({ page }) => {
    await open(page, '/campaigns')
    const note = page.locator('.attribution-status-note[data-status="AWAITING_OUTCOMES"]')
    await expect(note).toContainText('exposure')
    await expect(note).toContainText('konversi')
    await expect(note).toContainText('holdout')
    await expect(page.locator('.campaign-table')).not.toContainText('Kosong')
  })

  test('NBA no-action card shows precise API reason codes in Indonesian', async ({ page }) => {
    await open(page, '/decisions')
    const codes = page.getByRole('list', { name: 'Kode alasan dari API' })
    await expect(codes).toContainText('SCORE_EXPIRED — Skor lewat masa berlaku 30 hari sejak cutoff.')
    await expect(codes).toContainText('INPUT_SOURCE_UNAVAILABLE — Sebagian sumber data keputusan belum tersedia.')
    await expect(page.locator('.decision-card')).not.toContainText('Kosong')
  })
})
