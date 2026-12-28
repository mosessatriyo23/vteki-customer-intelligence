import { GENERATOR_BATCH_ID, validateGoldenPage, validateGoldenRows, validateGoldenSummary } from './generatorDataset'

export type ApiUser = { id: number; email: string; roles: string[] }
export type ApiAuditEvent = {
  id: number
  request_id: string
  correlation_id: string
  actor_id: number | null
  event_type: string
  entity_type: string | null
  entity_id: string | null
  details: Record<string, unknown>
  method: string
  path: string
  status_code: number
  occurred_at: string
}
export type ApiCustomer = {
  id: number
  customer_code: string
  full_name: string
  email: string
  segment: string
  ltv: number | null
  churn_risk: string | null
  next_best_action: string | null
  created_at: string
  golden_customer_id: string | null
}
export type ApiGoldenCustomer = {
  golden_customer_id: string
  cutoff_at: string
  generated_at: string
  identity_registry_version: string
  rule_version: string
  source_batch_id: string
  identity_status: string
  source_identity_count: number
  transaction_count: number
  retained_revenue: number | null
  visit_count: number
  renewal_count: number
  lifecycle: string | null
  rfm_code: string | null
  is_simulated?: boolean
  crm_customer_name?: string | null
  crm_customer_code?: string | null
  identity_mapping_status?: string
}
type ApiGoldenFilters = { source_batch_id: string | null; identity_status: string | null }
export type ApiGoldenPage = {
  items: ApiGoldenCustomer[]
  total: number
  limit: number
  offset: number
  filters: ApiGoldenFilters
  source_projection_status: 'available' | 'unavailable'
}
export type ApiGoldenSummary = {
  filters: ApiGoldenFilters
  total: number
  transaction_count: number
  retained_revenue: number
  visit_count: number
  renewal_count: number
  identity_status_counts: Array<{ identity_status: string; count: number }>
  lifecycle_counts: Array<{ lifecycle: string | null; count: number }>
  rfm_counts: Array<{ rfm_code: string | null; count: number }>
}
export type ApiCampaign = {
  id: number
  name: string
  target_segment: string
  channel: string
  ab_test_ratio: number
  status: string
  message_draft: string | null
  approved_by: number | null
  approved_at: string | null
  created_by: number | null
  created_at: string
  nba_decision_id: number | null
  target_customer_id: number | null
  latest_execution: {
    job_id: number
    status: string
    result: Record<string, unknown> | null
    attempts: number
  } | null
  latest_measurement: {
    metric_name: string
    observed_value: number | null
    incremental_value: number | null
    source_mode: 'simulated' | 'unclassified'
    measured_at: string
    status?: string | null
    measurement_status?: string | null
  } | null
}
export type ApiReview = {
  id: number
  subject_reference: string
  candidate_references: string[]
  confidence: number
  flagged_reason: string
  status: string
  decision: string | null
  reviewer_id: number | null
  review_note: string | null
  created_at: string
  reviewed_at: string | null
}
export type ApiDecision = {
  id: number
  customer_id: number
  customer_code: string
  customer_name: string
  golden_customer_id?: string | null
  recommended_action: string
  rationale: Record<string, unknown>
  reason?: string | null
  expected_value?: number | null
  model_version?: string | null
  serving_ready?: boolean | null
  unavailable_sources?: string[]
  status: string
  selected_action: string | null
  overridden_by: number | null
  override_reason: string | null
  created_at: string
}
export type ApiModelPredictionRun = {
  id: number
  model_version: string
  feature_set_version: string
  label_version: string
  prediction_type: string
  producer_version: string
  manifest_hash: string
  record_count: number
  review_status: 'pending_review' | 'reviewed' | 'rejected'
  submitted_by: number
  imported_at: string
  reviewed_by: number | null
  reviewed_at: string | null
  review_note: string | null
  usage_approved: boolean | null
  usage_decided_by: number | null
  usage_decided_at: string | null
  usage_note: string | null
  model_author: number | null
  serving_ready: boolean | null
  readiness_scope: 'NOT_EVALUATED_PER_CUSTOMER'
  manifest: Record<string, unknown>
}
export type ApiModelPredictionRecord = {
  id: number
  customer_id: string
  cutoff_at: string
  prediction_date: string | null
  score: number | null
  band: string | null
  contract_status: string
  reason_codes: Array<Record<string, unknown>>
  source_record: Record<string, unknown>
  identity_status: string | null
  application_customer: { id: number; customer_code: string; full_name: string } | null
  mapping_candidate: { id: number; customer_code: string; full_name: string } | null
}

const API_ROOT = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
const TOKEN_KEY = 'vteki.access-token'

export type ApiErrorKind =
  | 'client_timeout'
  | 'server_timeout'
  | 'cancelled'
  | 'db_unavailable'
  | 'network'
  | 'auth'
  | 'permission'
  | 'server_error'
  | 'client_error'

export class ApiError extends Error {
  readonly kind: ApiErrorKind
  readonly correlationId?: string

  constructor(
    message: string,
    readonly status: number,
    kind?: ApiErrorKind,
    correlationId?: string,
  ) {
    super(message)
    this.name = 'ApiError'
    this.kind =
      kind ??
      (status === 401
        ? 'auth'
        : status === 403
          ? 'permission'
          : status === 503
            ? 'db_unavailable'
            : status === 408 || status === 504
              ? 'server_timeout'
              : status >= 500
                ? 'server_error'
                : status === 0
                  ? 'network'
                  : 'client_error')
    this.correlationId = correlationId
  }
}

export function getStoredToken(): string | null {
  return window.localStorage.getItem(TOKEN_KEY)
}

export function storeToken(token: string | null): void {
  if (token) window.localStorage.setItem(TOKEN_KEY, token)
  else window.localStorage.removeItem(TOKEN_KEY)
}

export type ApiDecisionsSummary = {
  window_limit: number
  window_size: number
  total_evaluated: number
  by_status: Record<string, number>
  top_actions: Array<{ action: string; count: number }>
  no_action_count: number
  active_count: number
  no_action_ratio: number | null
  suppression_breakdown: Array<{ reason: string; count: number }>
  serving_ready_count: number
  expected_value_count: number
  expected_value_total: number | null
  simulated_count: number
  is_simulated: boolean
  score_overview: {
    records: number
    high_churn_count: number | null
    avg_clv_amount: number | null
    clv_count: number
    simulated_count: number
    is_simulated: boolean
  }
}

export type ApiMonitoringMetrics = {
  window_limit: number
  window_size: number
  total_evaluated: number
  top_actions: Array<{ action: string; count: number }>
  suppression_breakdown: Array<{ reason: string; count: number }>
  no_action_vs_active: { no_action: number; active: number; no_action_ratio: number | null }
  ev_projection: {
    serving_ready_count: number
    expected_value_count: number
    expected_value_total: number | null
    scope: string
  }
  is_simulated: boolean
  simulated_count: number
}

export type ApiForecast = {
  status: 'AWAITING_OUTCOMES' | 'PROJECTION_NOT_WIRED'
  label: string
  horizons_months: number[]
  currency: string
  scenarios: null
  reason: string
}

// api/customer_prediction.py: latest CHURN record of a reviewed AND usage-approved run.
export type ApiLatestPrediction = {
  golden_customer_id: string
  status: 'SCORED' | 'NOT_SCORED' | 'RESTRICTED'
  reason: 'NO_APPROVED_RUN' | 'NOT_IN_RUN' | 'EXPIRED' | 'INSUFFICIENT_ROLE' | null
  run_id?: number
  model_version?: string
  cutoff_at?: string
  valid_until?: string
  validity_days?: number
  churn_score?: number | null
  churn_band?: string | null
  reason_codes?: string[]
  reason_texts?: string[]
  contract_status?: string
  calibration_version?: string | null
  score_is_calibrated?: boolean
  propensity_purchase?: number | null
  propensity_renew?: number | null
  lifecycle_stage?: string | null
  clv_amount?: number | null
  clv_tier?: string | null
  clv_tier_frd?: string | null
  clv_fields?: Record<string, string | number | null>
  is_simulated?: boolean
}

// api/campaign_nudge.py: template-only draft (no LLM) rebuilt server-side from DB facts.
export type ApiNudgePreview = {
  campaign_id: number
  channel: string
  action_id: string | null
  golden_customer_id: string | null
  status: string
  reason: string | null
  detail: string
  body: string | null
  variables_used: Record<string, string>
  missing_facts: string[]
  violations: Array<{ rule_id: string; description: string }>
  inputs: Record<string, unknown>
  requires_human_approval: boolean
  generator: string
  escalation?: string | null
  saved?: boolean
}

const DEFAULT_REQUEST_TIMEOUT_MS = 25_000
const EVALUATE_REQUEST_TIMEOUT_MS = 35_000
const FORECAST_REQUEST_TIMEOUT_MS = 45_000
const inFlightGetRequests = new Map<string, Promise<unknown>>()

function parseRetryAfterMs(headerValue: string | null): number {
  const seconds = headerValue ? Number(headerValue) : NaN
  const baseMs = Number.isFinite(seconds) && seconds > 0 ? Math.min(seconds * 1000, 2000) : 350
  const jitterMs = Math.floor(Math.random() * 120)
  return baseMs + jitterMs
}

async function executeRequest<T>(
  path: string,
  token?: string | null,
  init: RequestInit = {},
  timeoutMs: number = DEFAULT_REQUEST_TIMEOUT_MS,
): Promise<T> {
  const method = (init.method ?? 'GET').toUpperCase()
  const maxAttempts = method === 'GET' ? 2 : 1

  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    const correlationId =
      globalThis.crypto?.randomUUID?.() ?? `web-${Date.now()}-${Math.random().toString(16).slice(2)}`
    const headers = new Headers(init.headers)
    headers.set('Accept', 'application/json')
    headers.set('X-Correlation-ID', correlationId)
    if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
    if (token) headers.set('Authorization', `Bearer ${token}`)
    const controller = new AbortController()
    const externalSignal = init.signal
    const onExternalAbort = () => controller.abort()
    if (externalSignal) {
      if (externalSignal.aborted) controller.abort()
      else externalSignal.addEventListener('abort', onExternalAbort, { once: true })
    }
    let timedOut = false
    const timerId = window.setTimeout(() => {
      timedOut = true
      controller.abort()
    }, timeoutMs)
    let response: Response
    try {
      response = await fetch(`${API_ROOT}${path}`, { ...init, headers, signal: controller.signal })
    } catch {
      if (externalSignal?.aborted && !timedOut) {
        throw new ApiError('Permintaan dibatalkan.', 0, 'cancelled', correlationId)
      }
      if (timedOut) {
        throw new ApiError(
          'Permintaan melebihi batas waktu klien sebelum server merespons. Silakan coba lagi.',
          408,
          'client_timeout',
          correlationId,
        )
      }
      throw new ApiError(
        'API tidak dapat dijangkau. Pastikan layanan API sedang berjalan.',
        0,
        'network',
        correlationId,
      )
    } finally {
      window.clearTimeout(timerId)
      if (externalSignal) externalSignal.removeEventListener('abort', onExternalAbort)
    }

    if (response.status === 503 && attempt < maxAttempts - 1 && !externalSignal?.aborted) {
      const waitMs = parseRetryAfterMs(response.headers.get('Retry-After'))
      await new Promise((resolve) => window.setTimeout(resolve, waitMs))
      continue
    }

    if (!response.ok) {
      const body = await response.json().catch(() => null) as { detail?: unknown } | null
      const parsedDetail =
        typeof body?.detail === 'string' && body.detail.trim()
          ? body.detail
          : Array.isArray(body?.detail)
            ? body.detail.map((item) => typeof item === 'object' && item && 'msg' in item ? String(item.msg) : String(item)).join('; ')
            : ''
      const detail =
        parsedDetail ||
        (response.status === 503
          ? 'Layanan sedang sibuk atau tidak tersedia sementara. Silakan coba lagi.'
          : response.status === 504
            ? 'Server atau proxy melewati batas waktu respons (HTTP 504). Silakan coba lagi.'
            : response.status === 408
              ? 'Server membatalkan permintaan karena waktu tunggu habis (HTTP 408). Silakan coba lagi.'
              : response.status >= 500
                ? 'Terjadi gangguan pada layanan. Silakan coba lagi.'
                : `Permintaan gagal (${response.status})`)
      const kind: ApiErrorKind =
        response.status === 401
          ? 'auth'
          : response.status === 403
            ? 'permission'
            : response.status === 503
              ? 'db_unavailable'
              : response.status === 408 || response.status === 504
                ? 'server_timeout'
                : response.status >= 500
                  ? 'server_error'
                  : 'client_error'
      throw new ApiError(detail, response.status, kind, correlationId)
    }
    if (response.status === 204) return undefined as T
    return response.json() as Promise<T>
  }
  throw new ApiError(
    'Layanan sedang sibuk atau tidak tersedia sementara. Silakan coba lagi.',
    503,
    'db_unavailable',
  )
}

function request<T>(
  path: string,
  token?: string | null,
  init: RequestInit = {},
  timeoutMs: number = DEFAULT_REQUEST_TIMEOUT_MS,
): Promise<T> {
  const method = (init.method ?? 'GET').toUpperCase()
  if (method !== 'GET' || init.signal) {
    return executeRequest<T>(path, token, init, timeoutMs)
  }
  const dedupeKey = `${token ?? ''}:${path}`
  const existing = inFlightGetRequests.get(dedupeKey)
  if (existing) {
    return existing as Promise<T>
  }
  const promise = executeRequest<T>(path, token, init, timeoutMs).finally(() => {
    inFlightGetRequests.delete(dedupeKey)
  })
  inFlightGetRequests.set(dedupeKey, promise)
  return promise
}

function goldenParams(identityStatus?: string): URLSearchParams {
  const params = new URLSearchParams()
  params.set('source_batch_id', GENERATOR_BATCH_ID)
  if (identityStatus && identityStatus !== 'all') params.set('identity_status', identityStatus)
  return params
}

export type ApiForecastRun = {
  run_id: number
  forecast_id: string
  created_at: string
  result: {
    segments: {
      status: string
      basis: string
      items: Array<{ segment: string; status: string; observed_total: number; projections?: Array<{ point_forecast: number }> }>
      unmapped_revenue: number
      no_snapshot_revenue: number
      reconciliation: { matches_company_total: boolean }
    }
    scenario: null | { label: string; status: string; reason?: string; note?: string; projection?: { incremental_total: number } }
  }
}

export type ApiAudienceRow = {
  golden_customer_id: string
  lifecycle: string | null
  rfm_code?: string | null
  churn_band: string | null
  churn_score: number | null
  reason_codes: string[]
  reason_texts?: string[]
  model_version?: string | null
}

export type ApiAudiencePreview = {
  label: 'PREVIEW_ONLY'
  filters: { lifecycle: string[]; band: string[] }
  raw_count: number
  removed_counts_by_reason: Record<string, number>
  final_count: number
  included: ApiAudienceRow[]
  included_truncated: boolean
  excluded: Array<{ golden_customer_id: string; lifecycle: string | null; exclusion_reason: string }>
  excluded_truncated: boolean
  score_policy: string
  consent_and_eligibility: string
}

export type ApiIngestionBatchSummary = {
  batch_id: string
  status: string
  schema_version: string
  as_of_date: string | null
  loaded_at: string | null
  published_at: string | null
  loaded_rows_total: number
  table_count: number
}

export type ApiIngestionBatchDetail = ApiIngestionBatchSummary & {
  manifest: { generator: string | null; seed: number | null; as_of_date: string | null; observation_from: string | null; observation_to: string | null }
  rejection_reasons: Record<string, number> | null
  tables: Array<{ table: string; expected_rows: number | null; loaded_rows: number | null; staged_raw_rows: number; row_count_consistent: boolean; sha256: string | null }>
  row_counts_consistent_with_manifest: boolean
  validation_state: 'VALIDATED_AND_LOADED' | 'NEEDS_REVIEW'
  not_persisted_note: string
  quality_metrics_note: string
}

export type ApiCampaignResults = {
  campaign_id: number
  campaign_status: string
  status: 'AWAITING_OUTCOMES' | 'OBSERVED_ONLY'
  touchpoints_recorded: number
  reason?: string
  observed: null | { conversions: number; gross_revenue: number; refund_adjusted_revenue: number; attributed_conversions: number }
  incremental: { status: 'UNAVAILABLE'; reason: string }
  reporting_note: string
}

export type ApiReviewQueueItem = {
  id: number
  source_batch_id: string
  registry_version: string
  left_source_id: string
  right_source_id: string
  left_golden_id: string | null
  right_golden_id: string | null
  heuristic_score: number
  reason: string
  status: string
  reviewer_id: number | null
  reviewer_note: string | null
  created_at: string
  decided_at: string | null
}

export const api = {
  login: (email: string, password: string) => request<{ access_token: string; token_type: string; expires_in: number; user?: ApiUser }>('/auth/login', null, { method: 'POST', body: JSON.stringify({ email, password }) }),
  me: (token: string) => request<ApiUser>('/auth/me', token),
  customers: (
    token: string,
    queryOrOptions: string | { q?: string; segment?: string; limit?: number; offset?: number } = '',
  ) => {
    const opts = typeof queryOrOptions === 'string' ? { q: queryOrOptions } : queryOrOptions
    const params = new URLSearchParams()
    params.set('limit', String(opts.limit ?? 200))
    if (opts.offset && opts.offset > 0) params.set('offset', String(opts.offset))
    if (opts.q && opts.q.trim()) params.set('q', opts.q.trim())
    if (opts.segment && opts.segment !== 'all') params.set('segment', opts.segment)
    return request<ApiCustomer[]>(`/customers?${params.toString()}`, token)
  },
  createCustomer: (token: string, payload: { customer_code: string; full_name: string; email: string; segment: string }) => request<ApiCustomer>('/customers', token, { method: 'POST', body: JSON.stringify(payload) }),
  linkGoldenIdentity: (token: string, customerId: number, goldenCustomerId: string) => request<{ customer_id: number; golden_customer_id: string; status: string }>(`/customers/${customerId}/golden-identity`, token, { method: 'PUT', body: JSON.stringify({ golden_customer_id: goldenCustomerId }) }),
  // Golden reads are always pinned to the generator dataset batch (see generatorDataset.ts).
  goldenCustomers: (
    token: string,
    opts: { limit?: number; identity_status?: string } = {},
  ) => {
    const params = goldenParams(opts.identity_status)
    params.set('limit', String(opts.limit ?? 200))
    return request<ApiGoldenCustomer[]>(`/customers/golden?${params.toString()}`, token).then((rows) => {
      validateGoldenRows(rows)
      return rows
    })
  },
  goldenPage: (token: string, opts: { limit: number; offset: number; identity_status?: string }) => {
    const params = goldenParams(opts.identity_status)
    params.set('limit', String(opts.limit))
    params.set('offset', String(opts.offset))
    return request<ApiGoldenPage>(`/customers/golden/page?${params.toString()}`, token).then((page) => {
      validateGoldenPage(page)
      return page
    })
  },
  goldenSummary: (token: string, opts: { identity_status?: string } = {}) =>
    request<ApiGoldenSummary>(`/customers/golden/summary?${goldenParams(opts.identity_status).toString()}`, token).then((summary) => {
      validateGoldenSummary(summary)
      return summary
    }),
  goldenProvenance: (token: string, goldenId: string) => request<Record<string, unknown>>(`/customers/golden/${encodeURIComponent(goldenId)}/provenance`, token),
  goldenLatestPrediction: (token: string, goldenId: string) => request<ApiLatestPrediction>(`/customers/golden/${encodeURIComponent(goldenId)}/latest-prediction`, token),
  goldenLatestPredictions: (token: string, goldenIds: string[]) => {
    const params = new URLSearchParams()
    for (const id of goldenIds) params.append('golden_id', id)
    return request<ApiLatestPrediction[]>(`/customers/golden/latest-predictions?${params.toString()}`, token)
  },
  campaignNudgePreview: (token: string, id: number) => request<ApiNudgePreview>(`/campaigns/${id}/nudge-preview`, token, { method: 'POST' }),
  saveCampaignNudge: (token: string, id: number) => request<ApiNudgePreview>(`/campaigns/${id}/nudge-draft`, token, { method: 'POST' }),
  customerProvenance: (token: string, id: number) => request<Record<string, unknown>>(`/customers/${id}/provenance`, token),
  campaigns: (token: string) => request<ApiCampaign[]>('/campaigns', token),
  goldenConsent: (token: string, goldenId: string) => request<ApiGoldenConsent>(`/customers/golden/${encodeURIComponent(goldenId)}/consent`, token),
  campaignMessageVersions: (token: string, id: number) => request<ApiMessageVersion[]>(`/campaigns/${id}/message-versions`, token),
  createManualMessageVersion: (token: string, id: number, body: string) => request<ApiMessageVersion>(`/campaigns/${id}/message-versions`, token, { method: 'POST', body: JSON.stringify({ body }) }),
  editMessageVersion: (token: string, id: number, versionId: number, body: string) => request<ApiMessageVersion>(`/campaigns/${id}/message-versions/${versionId}/edit`, token, { method: 'POST', body: JSON.stringify({ body }) }),
  rejectMessageVersion: (token: string, id: number, versionId: number, reason: string) => request<ApiMessageVersion>(`/campaigns/${id}/message-versions/${versionId}/reject`, token, { method: 'POST', body: JSON.stringify({ reason }) }),
  approveMessageVersion: (token: string, id: number, versionId: number) => request<ApiMessageVersion>(`/campaigns/${id}/message-versions/${versionId}/approve`, token, { method: 'POST' }),
  createCampaign: (token: string, payload: { name: string; target_segment: string; channel: 'email_sim' | 'push_sim' | 'sms_sim'; nba_decision_id?: number | null }) => request<ApiCampaign>('/campaigns', token, { method: 'POST', body: JSON.stringify(payload) }),
  submitCampaign: (token: string, id: number) => request<ApiCampaign>(`/campaigns/${id}/request-approval`, token, { method: 'POST' }),
  approveCampaign: (token: string, id: number) => request<ApiCampaign>(`/campaigns/${id}/approve`, token, { method: 'POST' }),
  rejectCampaign: (token: string, id: number, reviewComment: string) => request<{ status: string }>(`/governance/campaigns/${id}/approval`, token, { method: 'POST', body: JSON.stringify({ approved: false, review_comment: reviewComment }) }),
  launchCampaign: (token: string, id: number) => request<{ status: string; batch_job_id: number }>(`/campaigns/${id}/launch`, token, { method: 'POST' }),
  reviews: (token: string) => request<ApiReview[]>('/governance/identity-reviews?status_filter=all', token),
  resolveReview: (token: string, id: number, approved: boolean, note: string) => request<ApiReview>(`/governance/identity-reviews/${id}/resolve`, token, { method: 'POST', body: JSON.stringify({ decision: approved ? 'approved' : 'rejected', review_note: note }) }),
  decisions: (token: string) => request<ApiDecision[]>('/governance/nba-decisions', token),
  uploadDemoStage: (token: string, stage: string, zip: Blob) => request<{ status: string }>(`/dev/demo-upload?stage=${stage}`, token, { method: 'POST', body: zip, headers: { 'Content-Type': 'application/zip' } }, 60_000),
  createModelScoreRun: (token: string, sourceBatchId: string, cutoffAt: string) => request<ApiModelPredictionRun>('/dev/scores/runs', token, { method: 'POST', body: JSON.stringify({ source_batch_id: sourceBatchId, cutoff_at: cutoffAt }) }),
  modelPredictionRuns: (token: string) => request<ApiModelPredictionRun[]>('/model-predictions/runs', token),
  modelPredictionRecords: (token: string, runId: number, offset = 0) => request<{ total: number; offset: number; records: ApiModelPredictionRecord[] }>(`/model-predictions/runs/${runId}/records?limit=100&offset=${offset}`, token),
  importModelPredictionRun: (token: string, manifest: Record<string, unknown>, records: Array<Record<string, unknown>>) => request<ApiModelPredictionRun>('/model-predictions/runs/import', token, { method: 'POST', body: JSON.stringify({ manifest, records }) }),
  reviewModelPredictionRun: (token: string, runId: number, decision: 'reviewed' | 'rejected', reviewNote: string) => request<ApiModelPredictionRun>(`/model-predictions/runs/${runId}/review`, token, { method: 'POST', body: JSON.stringify({ decision, review_note: reviewNote }) }),
  decideModelPredictionUsage: (token: string, runId: number, approved: boolean, note: string, modelAuthor?: number) => request<ApiModelPredictionRun>(`/model-predictions/runs/${runId}/usage`, token, {
    method: 'POST',
    body: JSON.stringify(approved
      ? { approved: true, model_author: modelAuthor, note }
      : { approved: false, note }),
  }),
  createReview: (token: string, payload: { subject_reference: string; candidate_references: string[]; confidence: number; reason: string }) => request<{ id: number; status: string }>('/identity-reviews', token, { method: 'POST', body: JSON.stringify(payload) }),
  evaluateDecision: (token: string, customerId: number) => request<{ id: number; status: string; selected_action: string; reason: string; expected_value?: number | null; model_version?: string | null; engine_version?: string; no_action_reason: string | null; degraded_input: boolean; serving_ready: boolean; unavailable_sources?: string[] }>('/decisions/next-best-actions/evaluate', token, { method: 'POST', body: JSON.stringify({ customer_id: customerId }) }, EVALUATE_REQUEST_TIMEOUT_MS),
  overrideDecision: (token: string, id: number, selectedAction: string, reason: string) => request<Record<string, unknown>>(`/governance/nba-decisions/${id}/override`, token, { method: 'POST', body: JSON.stringify({ selected_action: selectedAction, override_reason: reason }) }),
  monitoring: (token: string) => request<{ drift: Array<Record<string, unknown>>; campaign_measurements: Array<Record<string, unknown>>; audit: Array<Record<string, unknown>>; pipeline_runs: Array<Record<string, unknown>> }>('/monitoring/dashboard', token),
  auditEvents: (token: string, limit = 100) => request<ApiAuditEvent[]>(`/audit/events?limit=${limit}`, token),
  auditTrace: (token: string, correlationId: string) => request<{ correlation_id: string; audit_events: ApiAuditEvent[]; decision_steps?: Array<Record<string, unknown>> }>('/audit/decision-trace/' + encodeURIComponent(correlationId), token),
  decisionsSummary: (token: string) => request<ApiDecisionsSummary>('/decisions/summary', token),
  monitoringMetrics: (token: string) => request<ApiMonitoringMetrics>('/monitoring/metrics', token),
  forecasts: (token: string) => request<ApiForecast>('/forecasts', token),
  // Company-level baseline from source.transactions, pinned to the generator batch.
  sourceRevenueForecast: (token: string, horizonMonths = 3) => {
    const params = new URLSearchParams({ source_batch_id: GENERATOR_BATCH_ID, horizon_months: String(horizonMonths) })
    return request<unknown>(`/forecasts/revenue?${params.toString()}`, token, {}, FORECAST_REQUEST_TIMEOUT_MS)
  },
  reviewQueue: (token: string, status = 'PENDING') => request<ApiReviewQueueItem[]>(`/identity/review-queue?status=${encodeURIComponent(status)}`, token),
  decideReviewQueueItem: (token: string, id: number, action: 'APPROVE_MERGE' | 'REJECT_KEEP_SEPARATE', rationale: string) => request<{ queue_id: number; status: string }>(`/identity/review-queue/${id}/decision`, token, { method: 'POST', body: JSON.stringify({ action, rationale }) }),
  approveGoldenIdentity: (token: string, goldenId: string, rationale: string) => request<{ golden_customer_id: string; status: string; previous_status: string }>(`/identity/golden/${encodeURIComponent(goldenId)}/approve`, token, { method: 'POST', body: JSON.stringify({ rationale }) }),
  ingestionBatches: (token: string) => request<{ empty: boolean; empty_message: string | null; not_persisted_note: string; batches: ApiIngestionBatchSummary[] }>('/ingestion/batches', token),
  ingestionBatch: (token: string, batchId: string) => request<ApiIngestionBatchDetail>(`/ingestion/batches/${encodeURIComponent(batchId)}`, token),
  campaignResults: (token: string, id: number) => request<ApiCampaignResults>(`/campaigns/${id}/results`, token),
  recordCampaignOutcomes: (token: string, id: number, outcomes: Array<{ outcome_id: string; customer_ref: string; conversion_type: string; occurred_at: string; gross_revenue: number; refund_amount: number }>) => request<{ campaign_id: number; inserted: number; duplicates_skipped: number }>(`/campaigns/${id}/outcomes`, token, { method: 'POST', body: JSON.stringify({ outcomes }) }),
  campaignAudiencePreview: (token: string, filters: { lifecycle: string[]; band: string[]; limit?: number }) => {
    const query = new URLSearchParams()
    filters.lifecycle.forEach((value) => query.append('lifecycle', value))
    filters.band.forEach((value) => query.append('band', value))
    query.set('limit', String(filters.limit ?? 50))
    return request<ApiAudiencePreview>(`/campaigns/audience-preview?${query.toString()}`, token)
  },
  listForecastRuns: (token: string) => request<{ empty: boolean; runs: Array<{ run_id: number; forecast_id: string; created_at: string; has_scenario: boolean }> }>('/forecasts/revenue/runs', token),
  createForecastRun: (token: string, payload: { source_batch_id: string; horizon_months: number; scenario?: { planned_audience_size: number; assumed_incremental_revenue_per_customer: number } }) => request<ApiForecastRun>('/forecasts/revenue/runs', token, { method: 'POST', body: JSON.stringify(payload) }, FORECAST_REQUEST_TIMEOUT_MS),
  reconstruct: (token: string, correlationId: string) => request<Record<string, unknown>>(`/governance/reconstruct/${encodeURIComponent(correlationId)}`, token),
}

// Campaign message versions (FR-NDG-003): immutable, approved per version.
export type ApiMessageVersion = {
  id: number
  campaign_id: number
  version_no: number
  source: 'TEMPLATE' | 'MANUAL' | string
  action_id: string | null
  channel: string
  target_customer_ref: string | null
  body: string
  status: 'GENERATED_DRAFT' | 'APPROVED' | 'REJECTED' | string
  variables_used: Record<string, string>
  created_by: number | null
  created_at: string
  reviewed_by: number | null
  reviewed_at: string | null
  review_reason: string | null
}

// Customer 360 consent (api/golden_consent.py): fail-closed, scoped to the mapping batch.
export type ApiGoldenConsent = {
  status: 'AVAILABLE' | 'NO_CONSENT_RECORD' | 'UNAVAILABLE'
  evaluated_at: string
  read_mode: string
  fail_closed: boolean
  ignored_future_records: number
  channels: Array<{
    purpose: string
    channel_code: string
    effective_state: 'OPT_IN' | 'OPT_OUT' | 'EXPIRED' | 'UNKNOWN' | 'NO_RECORD'
    allows_commercial_contact: boolean
    latest_recorded_state: string | null
    captured_at: string | null
    expires_at: string | null
  }>
}
