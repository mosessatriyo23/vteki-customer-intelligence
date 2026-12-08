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
export type ApiFixtureCustomer = {
  crm_customer_id: string
  full_name: string
  segment: string
  city: string | null
  preferred_branch_code: string | null
  status: string | null
  join_date: string | null
  ltv: number | null
  churn_risk: string | null
  next_best_action: string | null
}
export type ApiFixtureCustomerPage = {
  total: number
  catalog_total: number
  source_total?: number
  offset: number
  limit: number
  segments: string[]
  items: ApiFixtureCustomer[]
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
  retained_revenue: number
  visit_count: number
  renewal_count: number
  lifecycle: string | null
  rfm_code: string | null
  is_simulated?: boolean
  crm_customer_name?: string | null
  crm_customer_code?: string | null
  identity_mapping_status?: string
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

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
    this.name = 'ApiError'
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

export type ApiForecastMonth = {
  month_index: number
  baseline_revenue: number
  campaign_revenue: number
  incremental_revenue: number
}

export type ApiForecastScenario = {
  horizon_months: number
  months: ApiForecastMonth[]
  baseline_total: number
  campaign_total: number
  incremental_total: number
  incremental_pct_of_baseline: number | null
  revenue_basis: string
  is_provisional: boolean
  assumptions: string[]
}

export type ApiForecast = {
  status:
    | 'AWAITING_OUTCOMES'
    | 'INSUFFICIENT_BASELINE_DATA'
    | 'COMPUTED_SCENARIOS'
    | 'PROJECTION_NOT_WIRED'
  label: string
  horizons_months: number[]
  currency: string
  scenarios: {
    conservative: ApiForecastScenario
    base: ApiForecastScenario
    optimistic: ApiForecastScenario
  } | null
  assumptions?: string[]
  data_source?: {
    computed_measurements?: number
    baseline_table?: string
    measurement_table?: string
    measurement_id?: number
    campaign_id?: number
    metric_name?: string
    source_mode?: string
    measured_at?: string | null
    baseline_months_count?: number
    treated_customers?: number
  }
  model_status?: {
    has_usage_approved_model: boolean
    approved_run_count: number
    status: string
  }
  is_simulated?: boolean
  reason: string
}

async function request<T>(path: string, token?: string | null, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  headers.set('X-Correlation-ID', globalThis.crypto?.randomUUID?.() ?? `web-${Date.now()}-${Math.random().toString(16).slice(2)}`)
  if (init.body) headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let response: Response
  try {
    response = await fetch(`${API_ROOT}${path}`, { ...init, headers })
  } catch {
    throw new ApiError('API tidak dapat dijangkau. Pastikan layanan API sedang berjalan.', 0)
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: unknown } | null
    const detail = typeof body?.detail === 'string'
      ? body.detail
      : Array.isArray(body?.detail)
        ? body.detail.map((item) => typeof item === 'object' && item && 'msg' in item ? String(item.msg) : String(item)).join('; ')
        : `Permintaan gagal (${response.status})`
    throw new ApiError(detail, response.status)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export const api = {
  login: (email: string, password: string) => request<{ access_token: string; token_type: string; expires_in: number; user?: ApiUser }>('/auth/login', null, { method: 'POST', body: JSON.stringify({ email, password }) }),
  me: (token: string) => request<ApiUser>('/auth/me', token),
  fixtureCustomers: (
    token: string,
    opts: { q?: string; segment?: string; limit?: number; offset?: number } = {},
  ) => {
    const params = new URLSearchParams()
    params.set('limit', String(opts.limit ?? 10))
    if (opts.offset && opts.offset > 0) params.set('offset', String(opts.offset))
    if (opts.q && opts.q.trim()) params.set('q', opts.q.trim())
    if (opts.segment && opts.segment !== 'all') params.set('segment', opts.segment)
    return request<ApiFixtureCustomerPage>(`/customers/fixture-sample?${params.toString()}`, token)
  },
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
  goldenCustomers: (
    token: string,
    opts: { limit?: number; source_batch_id?: string; identity_status?: string } = {},
  ) => {
    const params = new URLSearchParams()
    params.set('limit', String(opts.limit ?? 200))
    if (opts.source_batch_id && opts.source_batch_id !== 'all') {
      params.set('source_batch_id', opts.source_batch_id)
    }
    if (opts.identity_status && opts.identity_status !== 'all') {
      params.set('identity_status', opts.identity_status)
    }
    return request<ApiGoldenCustomer[]>(`/customers/golden?${params.toString()}`, token)
  },
  goldenProvenance: (token: string, goldenId: string) => request<Record<string, unknown>>(`/customers/golden/${encodeURIComponent(goldenId)}/provenance`, token),
  customerProvenance: (token: string, id: number) => request<Record<string, unknown>>(`/customers/${id}/provenance`, token),
  campaigns: (token: string) => request<ApiCampaign[]>('/campaigns', token),
  createCampaign: (token: string, payload: { name: string; target_segment: string; channel: string; message_draft: string; nba_decision_id?: number | null }) => request<ApiCampaign>('/campaigns', token, { method: 'POST', body: JSON.stringify(payload) }),
  submitCampaign: (token: string, id: number) => request<ApiCampaign>(`/campaigns/${id}/request-approval`, token, { method: 'POST' }),
  approveCampaign: (token: string, id: number) => request<ApiCampaign>(`/campaigns/${id}/approve`, token, { method: 'POST' }),
  rejectCampaign: (token: string, id: number, reviewComment: string) => request<{ status: string }>(`/governance/campaigns/${id}/approval`, token, { method: 'POST', body: JSON.stringify({ approved: false, review_comment: reviewComment }) }),
  launchCampaign: (token: string, id: number) => request<{ status: string; batch_job_id: number }>(`/campaigns/${id}/launch`, token, { method: 'POST' }),
  reviews: (token: string) => request<ApiReview[]>('/governance/identity-reviews?status_filter=all', token),
  resolveReview: (token: string, id: number, approved: boolean, note: string) => request<ApiReview>(`/governance/identity-reviews/${id}/resolve`, token, { method: 'POST', body: JSON.stringify({ decision: approved ? 'approved' : 'rejected', review_note: note }) }),
  decisions: (token: string) => request<ApiDecision[]>('/governance/nba-decisions', token),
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
  evaluateDecision: (token: string, customerId: number) => request<{ id: number; status: string; selected_action: string; reason: string; expected_value?: number | null; model_version?: string | null; engine_version?: string; no_action_reason: string | null; degraded_input: boolean; serving_ready: boolean; unavailable_sources?: string[] }>('/decisions/next-best-actions/evaluate', token, { method: 'POST', body: JSON.stringify({ customer_id: customerId }) }),
  overrideDecision: (token: string, id: number, selectedAction: string, reason: string) => request<Record<string, unknown>>(`/governance/nba-decisions/${id}/override`, token, { method: 'POST', body: JSON.stringify({ selected_action: selectedAction, override_reason: reason }) }),
  monitoring: (token: string) => request<{ drift: Array<Record<string, unknown>>; campaign_measurements: Array<Record<string, unknown>>; audit: Array<Record<string, unknown>>; pipeline_runs: Array<Record<string, unknown>> }>('/monitoring/dashboard', token),
  auditEvents: (token: string, limit = 100) => request<ApiAuditEvent[]>(`/audit/events?limit=${limit}`, token),
  auditTrace: (token: string, correlationId: string) => request<{ correlation_id: string; audit_events: ApiAuditEvent[]; decision_steps?: Array<Record<string, unknown>> }>('/audit/decision-trace/' + encodeURIComponent(correlationId), token),
  decisionsSummary: (token: string) => request<ApiDecisionsSummary>('/decisions/summary', token),
  monitoringMetrics: (token: string) => request<ApiMonitoringMetrics>('/monitoring/metrics', token),
  forecasts: (token: string) => request<ApiForecast>('/forecasts', token),
  reconstruct: (token: string, correlationId: string) => request<Record<string, unknown>>(`/governance/reconstruct/${encodeURIComponent(correlationId)}`, token),
}
