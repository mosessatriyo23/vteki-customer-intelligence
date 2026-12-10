// MOCK-ONLY test data. Values are read at test time from the committed generator package
// fixtures/demo_packages/SINTETIS-demo100-20261205.zip and reshaped into the exact response
// shapes of api/golden_customers.py (/customers/golden/page, /summary, /provenance).
// No Neon/cloud access: these responses are what the API *would* serve for that batch.
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { inflateRawSync } from 'node:zlib'

// Playwright runs from web/ (see playwright.config.ts); the package lives at repo root.
const ZIP_PATH = resolve(process.cwd(), '../fixtures/demo_packages/SINTETIS-demo100-20261205.zip')
export const ZIP_SHA256 = '3f03f130d1a2eb39f7e3f9f49b56ec4f95982bed24ffd6b2d594ba4bafd94e56'
// Tables included in services/data/ingestion/contracts.py TABLES (compute_batch_id scope).
const BATCH_TABLES = [
  'app_events.csv', 'branches.csv', 'catalogue_items.csv', 'consent_events.csv', 'crm_customers.csv',
  'customer_visits.csv', 'membership_events.csv', 'service_cases.csv', 'transaction_items.csv', 'transactions.csv',
]

export function unzip(buffer: Buffer): Map<string, Buffer> {
  let eocd = buffer.length - 22
  while (eocd >= 0 && buffer.readUInt32LE(eocd) !== 0x06054b50) eocd--
  if (eocd < 0) throw new Error('ZIP EOCD not found')
  const count = buffer.readUInt16LE(eocd + 10)
  let cursor = buffer.readUInt32LE(eocd + 16)
  const files = new Map<string, Buffer>()
  for (let i = 0; i < count; i++) {
    const method = buffer.readUInt16LE(cursor + 10)
    const size = buffer.readUInt32LE(cursor + 20)
    const nameLength = buffer.readUInt16LE(cursor + 28)
    const extraLength = buffer.readUInt16LE(cursor + 30)
    const commentLength = buffer.readUInt16LE(cursor + 32)
    const local = buffer.readUInt32LE(cursor + 42)
    const name = buffer.toString('utf8', cursor + 46, cursor + 46 + nameLength)
    const start = local + 30 + buffer.readUInt16LE(local + 26) + buffer.readUInt16LE(local + 28)
    const raw = buffer.subarray(start, start + size)
    files.set(name, method === 8 ? inflateRawSync(raw) : Buffer.from(raw))
    cursor += 46 + nameLength + extraLength + commentLength
  }
  return files
}

export function parseCsv(text: string): Array<Record<string, string>> {
  const rows: string[][] = []
  let row: string[] = []
  let cell = ''
  let quoted = false
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { cell += '"'; i++ }
      else if (ch === '"') quoted = false
      else cell += ch
    } else if (ch === '"') quoted = true
    else if (ch === ',') { row.push(cell); cell = '' }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++
      row.push(cell); cell = ''
      if (row.some((value) => value !== '')) rows.push(row)
      row = []
    } else cell += ch
  }
  if (cell || row.length) { row.push(cell); rows.push(row) }
  const [header, ...body] = rows
  return body.map((values) => Object.fromEntries(header.map((key, index) => [key, values[index] ?? ''])))
}

// Python json.dumps(..., sort_keys=True) with default separators.
function pyJson(value: unknown): string {
  if (value === null) return 'null'
  if (typeof value === 'string' || typeof value === 'number') return JSON.stringify(value)
  const entries = Object.keys(value as object).sort().map((key) => `${JSON.stringify(key)}: ${pyJson((value as Record<string, unknown>)[key])}`)
  return `{${entries.join(', ')}}`
}

export function loadGeneratorPackage() {
  const buffer = readFileSync(ZIP_PATH)
  const zipSha256 = createHash('sha256').update(buffer).digest('hex')
  const files = unzip(buffer)
  const read = (name: string) => {
    const file = files.get(name)
    if (!file) throw new Error(`missing ${name} in generator ZIP`)
    return file.toString('utf8')
  }
  const manifest = JSON.parse(read('package/generation_manifest.json'))
  // Mirrors services/data/ingestion/pg_loader.py PostgresIngestionLoader.compute_batch_id.
  const batchId = createHash('sha256').update(pyJson({
    schema_version: manifest.schema_version ?? '2.0.0',
    seed: manifest.seed ?? null,
    as_of_date: manifest.as_of_date,
    tables: Object.fromEntries(Object.keys(manifest.tables).sort().filter((key) => BATCH_TABLES.includes(key)).map((key) => [key, manifest.tables[key].sha256])),
  })).digest('hex')

  const segments = new Map(parseCsv(read('segments.csv')).map((row) => [row.golden_customer_id, row]))
  const crmById = new Map(parseCsv(read('package/crm_customers.csv')).map((row) => [row.crm_customer_id, row]))
  const sourceByGolden = new Map<string, string>()
  for (const row of parseCsv(read('resolution/mapping.csv')).sort((a, b) => a.source_customer_id.localeCompare(b.source_customer_id))) {
    if (!sourceByGolden.has(row.golden_customer_id)) sourceByGolden.set(row.golden_customer_id, row.source_customer_id)
  }
  const registry = `synthetic-demo100-${batchId.slice(0, 16)}`
  const rows = parseCsv(read('profiles.csv'))
    .map((profile) => {
      const segment = segments.get(profile.golden_customer_id)
      const sourceId = sourceByGolden.get(profile.golden_customer_id) ?? null
      const crm = sourceId ? crmById.get(sourceId) : undefined
      return {
        golden_customer_id: profile.golden_customer_id,
        cutoff_at: profile.cutoff_at,
        generated_at: profile.cutoff_at,
        identity_registry_version: registry,
        rule_version: 'c360-development-v1',
        source_batch_id: batchId,
        identity_status: profile.identity_status,
        source_identity_count: Number(profile.source_identity_count),
        transaction_count: Number(profile.transaction_count),
        retained_revenue: Number(profile.retained_revenue),
        visit_count: Number(profile.visit_count),
        renewal_count: Number(profile.renewal_count),
        lifecycle: segment?.lifecycle ?? null,
        rfm_code: segment?.rfm_code ?? null,
        crm_customer_name: crm?.full_name ?? null,
        crm_customer_code: crm?.crm_customer_id ?? null,
        identity_mapping_status: crm ? 'MAPPED_SOURCE' : 'UNLINKED',
        is_simulated: true,
        membership_tier: crm?.membership_tier ?? null,
      }
    })
    // api/golden_customers.py orders by cutoff_at desc, golden_customer_id asc.
    .sort((a, b) => b.cutoff_at.localeCompare(a.cutoff_at) || a.golden_customer_id.localeCompare(b.golden_customer_id))
  const crmCustomers = [...crmById.values()]
  return { zipSha256, batchId, registry, rows, crmCustomers, evidence: JSON.parse(read('evidence.json')) }
}

export type GoldenRow = ReturnType<typeof loadGeneratorPackage>['rows'][number]

// Independent TS re-derivation of GET /forecasts/revenue (api/source_revenue.py +
// services/decision/forecasting/source_baseline.py) from package/transactions.csv.
// Used as the oracle for UI specs; every number comes from the ZIP at test time.
export function revenueForecastFromZip(horizon = 3) {
  const files = unzip(readFileSync(ZIP_PATH))
  const manifest = JSON.parse(files.get('package/generation_manifest.json')!.toString('utf8'))
  const rows = parseCsv(files.get('package/transactions.csv')!.toString('utf8'))
  const { batchId } = loadGeneratorPackage()
  const fp = ['source_customer_ref', 'source_system', 'branch_code', 'channel_code', 'transaction_datetime', 'gross_amount', 'discount_amount', 'net_amount', 'status']
  const seen = new Set<string>()
  const monthly = new Map<string, number>()
  for (const row of rows) {
    if (!row.source_customer_ref || !['COMPLETED', 'PARTIAL_REFUND'].includes(row.status)) continue
    const key = fp.map((f) => row[f]).join('|')
    if (seen.has(key)) continue
    seen.add(key)
    const month = row.transaction_datetime.slice(0, 7) // source cells are +07:00 local
    monthly.set(month, (monthly.get(month) ?? 0) + Number(row.actual_revenue))
  }
  const from: string = manifest.observation_period.from
  const to: string = manifest.observation_period.to
  const next = (m: string) => { const [y, mo] = m.split('-').map(Number); return mo === 12 ? `${y + 1}-01` : `${y}-${String(mo + 1).padStart(2, '0')}` }
  const lastDay = (m: string) => { const [y, mo] = m.split('-').map(Number); return new Date(Date.UTC(y, mo, 0)).getUTCDate() }
  const history: Array<{ month: string; revenue: number | null; observation_status: 'COMPLETE' | 'PARTIAL' | 'NO_DATA' }> = []
  for (let m = from.slice(0, 7); m <= to.slice(0, 7); m = next(m)) {
    const complete = (m > from.slice(0, 7) || from.slice(8, 10) === '01') && (m < to.slice(0, 7) || Number(to.slice(8, 10)) === lastDay(m))
    const revenue = monthly.get(m) ?? null
    history.push({ month: m, revenue, observation_status: !complete ? 'PARTIAL' : revenue === null ? 'NO_DATA' : 'COMPLETE' })
  }
  const series = history.filter((h, i) => {
    const firstComplete = history.findIndex((x) => x.observation_status !== 'PARTIAL')
    const lastComplete = history.length - 1 - [...history].reverse().findIndex((x) => x.observation_status !== 'PARTIAL')
    return i >= firstComplete && i <= lastComplete
  })
  const values = series.map((h) => (h.observation_status === 'COMPLETE' ? h.revenue : null))
  const ma3 = (o: number) => (o < 2 || values.slice(o - 2, o + 1).some((v) => v === null) ? null : (values[o - 2]! + values[o - 1]! + values[o]!) / 3)
  const sn = (t: number) => (t - 12 < 0 || t - 12 >= values.length || values[t - 12] === null ? null : values[t - 12]!)
  const errs: Record<string, Array<[number, number]>> = { seasonal_naive: [], moving_average_3: [] }
  values.forEach((actual, t) => {
    if (actual === null || actual <= 0) return
    for (let h = 1; h <= horizon; h++) {
      const a = ma3(t - h); const s = sn(t)
      if (a === null || s === null) continue
      errs.moving_average_3.push([actual, a]); errs.seasonal_naive.push([actual, s])
    }
  })
  const metric = (e: Array<[number, number]>) => e.length === 0
    ? { points: 0, mae: null, mape: null, max_abs_error: null }
    : { points: e.length, mae: e.reduce((s, [a, f]) => s + Math.abs(a - f), 0) / e.length, mape: e.reduce((s, [a, f]) => s + Math.abs(a - f) / a, 0) / e.length, max_abs_error: Math.max(...e.map(([a, f]) => Math.abs(a - f))) }
  const metrics = { seasonal_naive: metric(errs.seasonal_naive), moving_average_3: metric(errs.moving_average_3) }
  const last = values.length - 1
  const useMa = ma3(last) !== null && metrics.moving_average_3.points >= 3 && metrics.moving_average_3.mae! < metrics.seasonal_naive.mae!
  const method = useMa ? 'moving_average_3' : 'seasonal_naive'
  const spread = metrics[method].points >= 3 ? metrics[method].max_abs_error : null
  let month = next(series[last].month)
  const projections = Array.from({ length: horizon }, (_, i) => {
    const point = useMa ? ma3(last)! : sn(last + i + 1)!
    const p = { horizon: i + 1, month, point_forecast: point, interval_low: spread === null ? null : Math.max(0, point - spread), interval_high: spread === null ? null : point + spread }
    month = next(month)
    return p
  })
  return {
    forecast_id: createHash('sha256').update(`${batchId}:${horizon}`).digest('hex'),
    label: 'FORECAST_ESTIMATE', scope: 'COMPANY', currency: 'IDR', revenue_basis: 'actual_revenue', horizon_months: horizon,
    method, method_version: 'source-baseline-v1',
    input_window: { from: series[0].month, to: series[last].month, months_used: useMa ? series.slice(-3).map((h) => h.month) : projections.map((_, i) => series[last + i + 1 - 12].month) },
    source: {
      source_batch_id: batchId, table: 'source.transactions', generator: manifest.generator, as_of_date: manifest.as_of_date,
      observation_from: from, observation_to: to, timezone: 'Asia/Jakarta (+07:00)', transactions_sha256: manifest.tables['transactions.csv'].sha256,
      rows_read: rows.length, qualifying_transactions: seen.size,
    },
    monthly_history: history,
    backtest: { kind: 'rolling_origin', horizons: Array.from({ length: horizon }, (_, i) => i + 1), min_points_to_release_challenger: 3, metrics: Object.entries(metrics).map(([m, v]) => ({ method: m, ...v })) },
    projections,
    segments: { status: 'NOT_AVAILABLE', reason: 'Segment-level forecast is not implemented; company level only.' },
    scenario: null,
    limitations: ['Pendapatan (actual_revenue, sudah dikurangi refund), bukan laba; biaya, biaya diskon dan margin di luar cakupan.'],
  }
}

// Independent TS re-derivation of GET /customers/golden/{id}/consent (api/golden_consent.py +
// services/decision/policy/consent_read.py) from package/consent_events.csv and
// resolution/mapping.csv. `now` is the package as_of_date so the view is deterministic.
export function consentFromZip(goldenId: string) {
  const files = unzip(readFileSync(ZIP_PATH))
  const read = (name: string) => files.get(name)!.toString('utf8')
  const manifest = JSON.parse(read('package/generation_manifest.json'))
  const now = new Date(`${manifest.as_of_date}T23:59:59+07:00`)
  const sources = new Set(
    parseCsv(read('resolution/mapping.csv')).filter((row) => row.golden_customer_id === goldenId).map((row) => row.source_customer_id),
  )
  const purposes = new Set(['MARKETING'])
  const channels = new Set(['EMAIL', 'PUSH', 'SMS'])
  const latest = new Map<string, Record<string, string>>()
  let ignoredFuture = 0
  for (const row of parseCsv(read('package/consent_events.csv'))) {
    if (!sources.has(row.source_customer_ref)) continue
    const captured = new Date(row.captured_at)
    if (captured > now) { ignoredFuture++; continue }
    purposes.add(row.purpose); channels.add(row.channel_code)
    const key = `${row.purpose}|${row.channel_code}`
    const prev = latest.get(key)
    const newer = !prev || captured > new Date(prev.captured_at)
      || (captured.getTime() === new Date(prev.captured_at).getTime() && row.source_consent_id > prev.source_consent_id)
    if (newer) latest.set(key, row)
  }
  const view = [...purposes].sort().flatMap((purpose) => [...channels].sort().map((channel) => {
    const row = latest.get(`${purpose}|${channel}`)
    if (!row) return { purpose, channel_code: channel, effective_state: 'NO_RECORD', allows_commercial_contact: false, latest_recorded_state: null, captured_at: null, expires_at: null }
    const expires = row.expires_at ? new Date(row.expires_at) : null
    const effective = row.state === 'OPT_OUT' ? 'OPT_OUT'
      : row.state !== 'OPT_IN' ? 'UNKNOWN'
        : expires === null ? 'UNKNOWN' : expires <= now ? 'EXPIRED' : 'OPT_IN'
    return { purpose, channel_code: channel, effective_state: effective, allows_commercial_contact: effective === 'OPT_IN', latest_recorded_state: row.state, captured_at: row.captured_at, expires_at: row.expires_at || null }
  }))
  return {
    status: latest.size > 0 ? 'AVAILABLE' : 'NO_CONSENT_RECORD',
    evaluated_at: now.toISOString(), read_mode: 'source.consent_events', fail_closed: true,
    ignored_future_records: ignoredFuture, channels: view,
  }
}

export function apiRow(row: GoldenRow) {
  // The API never returns membership_tier; it only exists here to prove the UI ignores it.
  const { membership_tier: _ignored, ...rest } = row
  return rest
}

function bucket<K extends string>(rows: GoldenRow[], key: 'identity_status' | 'lifecycle' | 'rfm_code', name: K) {
  const counts = new Map<string | null, number>()
  for (const row of rows) counts.set(row[key], (counts.get(row[key]) ?? 0) + 1)
  return [...counts.entries()]
    .sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0])))
    .map(([value, count]) => ({ [name]: value, count }))
}

export function summaryFor(rows: GoldenRow[], batchId: string, identityStatus: string | null = null) {
  const scoped = identityStatus ? rows.filter((row) => row.identity_status === identityStatus) : rows
  const sum = (key: 'transaction_count' | 'retained_revenue' | 'visit_count' | 'renewal_count') => scoped.reduce((total, row) => total + row[key], 0)
  return {
    filters: { source_batch_id: batchId, identity_status: identityStatus },
    source_projection_status: 'not_used',
    total: scoped.length,
    transaction_count: sum('transaction_count'),
    retained_revenue: sum('retained_revenue'),
    visit_count: sum('visit_count'),
    renewal_count: sum('renewal_count'),
    identity_status_counts: bucket(scoped, 'identity_status', 'identity_status'),
    lifecycle_counts: bucket(scoped, 'lifecycle', 'lifecycle'),
    rfm_counts: bucket(scoped, 'rfm_code', 'rfm_code'),
  }
}

// Real-shape bodies for endpoints the app shell always calls, shared by mock-only specs.
// Returns undefined for paths the caller must handle itself.
export function standardMockResponse(
  path: string,
  search: URLSearchParams,
  pkg: { rows: GoldenRow[]; batchId: string },
): unknown | undefined {
  if (path === '/api/customers/golden/page') return pageFor(pkg.rows, pkg.batchId, search)
  if (path === '/api/customers/golden/summary') return summaryFor(pkg.rows, pkg.batchId, search.get('identity_status'))
  if (path === '/api/customers/golden') {
    return pkg.rows.slice(0, Number(search.get('limit') ?? 50)).map(apiRow)
  }
  const consent = path.match(/^\/api\/customers\/golden\/([^/]+)\/consent$/)
  if (consent) return consentFromZip(decodeURIComponent(consent[1]))
  if (path === '/api/monitoring/dashboard') return { drift: [], campaign_measurements: [], audit: [], pipeline_runs: [] }
  if (path === '/api/decisions/summary') {
    return {
      window_limit: 500, window_size: 0, total_evaluated: 0, by_status: {}, top_actions: [], no_action_count: 0,
      active_count: 0, no_action_ratio: null, suppression_breakdown: [], serving_ready_count: 0,
      expected_value_count: 0, expected_value_total: null, simulated_count: 0, is_simulated: false,
      score_overview: { records: 0, high_churn_count: null, avg_clv_amount: null, clv_count: 0, simulated_count: 0, is_simulated: false },
    }
  }
  if (path === '/api/monitoring/metrics') {
    return {
      window_limit: 500, window_size: 0, total_evaluated: 0, top_actions: [], suppression_breakdown: [],
      no_action_vs_active: { no_action: 0, active: 0, no_action_ratio: null },
      ev_projection: { serving_ready_count: 0, expected_value_count: 0, expected_value_total: null, scope: 'serving_ready_only' },
      is_simulated: false, simulated_count: 0,
    }
  }
  if (path === '/api/forecasts/revenue') return revenueForecastFromZip(Number(search.get('horizon_months') ?? 3))
  if (path === '/api/forecasts') {
    return { status: 'AWAITING_OUTCOMES', label: 'ASSUMPTION_ONLY', horizons_months: [1, 2, 3], currency: 'IDR', scenarios: null, reason: 'Belum ada hasil kampanye' }
  }
  return undefined
}

export function pageFor(rows: GoldenRow[], batchId: string, search: URLSearchParams) {
  const limit = Number(search.get('limit') ?? 50)
  const offset = Number(search.get('offset') ?? 0)
  const identityStatus = search.get('identity_status')
  const scoped = identityStatus ? rows.filter((row) => row.identity_status === identityStatus) : rows
  return {
    items: scoped.slice(offset, offset + limit).map(apiRow),
    total: scoped.length,
    limit,
    offset,
    filters: { source_batch_id: batchId, identity_status: identityStatus },
    source_projection_status: 'available',
  }
}
