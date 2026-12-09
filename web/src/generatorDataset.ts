// Pinned scope of the user's generator dataset served from Neon.
// Source: fixtures/demo_packages/SINTETIS-demo100-20261205.zip
//   ZIP SHA256 3f03f130d1a2eb39f7e3f9f49b56ec4f95982bed24ffd6b2d594ba4bafd94e56
//   batch id = PostgresIngestionLoader.compute_batch_id(package/generation_manifest.json)
//   (services/data/ingestion/pg_loader.py), recomputed offline 2026-12-09.
// Scope metadata only: never customer rows, counts, or scores.
// The pin is GLOBAL: every Golden read in the web app (Dashboard Golden panel, Customer 360
// list/page/summary, GoldenSnapshotsPanel) is restricted to this batch via api.ts goldenParams.
// Rows from any other batch are rejected by the validators below. Changing datasets means
// changing this one constant.
export const GENERATOR_BATCH_ID = '159972783102139e427e8c3d86c4a398f750e56a866a043e934e90b4d9a09345'

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)
const isCount = (value: unknown): value is number =>
  typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
const isOptionalText = (value: unknown) => value === undefined || value === null || typeof value === 'string'

function invalid(reason: string): never {
  throw new Error(`Respons Golden tidak valid (${reason}); data tidak ditampilkan.`)
}

export function validateGoldenRow(row: unknown): void {
  if (!isRecord(row)) invalid('baris kosong')
  if (typeof row.golden_customer_id !== 'string' || !row.golden_customer_id) invalid('golden_customer_id')
  if (row.source_batch_id !== GENERATOR_BATCH_ID) invalid('batch di luar dataset generator')
  if (typeof row.identity_status !== 'string' || typeof row.cutoff_at !== 'string') invalid('status/cutoff')
  for (const key of ['source_identity_count', 'transaction_count', 'visit_count', 'renewal_count']) {
    if (!isCount(row[key])) invalid(key)
  }
  // Money may be missing (shown as "Belum tersedia", never Rp0) but never negative.
  if (row.retained_revenue !== null && !isCount(row.retained_revenue)) invalid('retained_revenue')
  for (const key of ['lifecycle', 'rfm_code', 'crm_customer_name', 'crm_customer_code']) {
    if (!isOptionalText(row[key])) invalid(key)
  }
}

export function validateGoldenRows(rows: unknown): void {
  if (!Array.isArray(rows)) invalid('bukan daftar')
  rows.forEach(validateGoldenRow)
}

export function validateGoldenPage(page: unknown): void {
  if (!isRecord(page) || !isCount(page.total) || !isCount(page.offset) || !isCount(page.limit)) invalid('total/offset/limit')
  if (!isRecord(page.filters) || page.filters.source_batch_id !== GENERATOR_BATCH_ID) invalid('filter batch')
  validateGoldenRows(page.items)
  if ((page.items as unknown[]).length > page.limit) invalid('jumlah baris')
}

export function validateGoldenSummary(summary: unknown): void {
  if (!isRecord(summary) || !isRecord(summary.filters) || summary.filters.source_batch_id !== GENERATOR_BATCH_ID) invalid('filter batch')
  for (const key of ['total', 'transaction_count', 'retained_revenue', 'visit_count', 'renewal_count']) {
    if (!isCount(summary[key])) invalid(key)
  }
  for (const key of ['identity_status_counts', 'lifecycle_counts', 'rfm_counts']) {
    const buckets = summary[key]
    if (!Array.isArray(buckets) || !buckets.every((bucket) => isRecord(bucket) && isCount(bucket.count))) invalid(key)
  }
}
