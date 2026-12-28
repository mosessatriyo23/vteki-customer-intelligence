import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  Bell,
  ChartNoAxesCombined,
  Check,
  ClipboardCheck,
  Clock3,
  Copy,
  Database,
  Download,
  Eye,
  EyeOff,
  FileCheck2,
  FileSearch,
  Filter,
  Gift,
  GitBranch,
  LayoutDashboard,
  Lock,
  LogOut,
  Menu,
  PanelLeftClose,
  Plus,
  RotateCcw,
  Search,
  Send,
  ShieldCheck,
  Sliders,
  Sparkles,
  Upload,
  UsersRound,
  X,
} from 'lucide-react'
import { api, ApiError, getStoredToken, storeToken } from './api'
import { GENERATOR_BATCH_ID } from './generatorDataset'
import { GoldenSnapshotsPanel } from './GoldenSnapshotsPanel'
import { GovernancePage, type GovernanceTab } from './components/GovernancePage'
import { GoldenConsentSection } from './GoldenConsentSection'
import { NudgeVersionsPanel } from './components/NudgeVersionsPanel'
import { SourceRevenueForecastPanel } from './components/SourceRevenueForecast'
import { ForecastRunsPanel } from './components/ForecastRunsPanel'
import { AudiencePreviewPanel } from './components/AudiencePreviewPanel'
import { CampaignResultsPanel } from './components/CampaignResultsPanel'
import { GoldenIdentityApproval } from './components/GoldenIdentityApproval'
import { IdentityReviewQueuePanel } from './components/IdentityReviewQueuePanel'
import { IngestionBatchStatusPanel } from './components/IngestionBatchStatusPanel'
import { describeAuditEvent, formatActualTimestamp } from './auditDescriptions'
import type {
  ApiCampaign,
  ApiCustomer,
  ApiDecision,
  ApiDecisionsSummary,
  ApiForecast,
  ApiGoldenCustomer,
  ApiGoldenSummary,
  ApiLatestPrediction,
  ApiModelPredictionRecord,
  ApiNudgePreview,
  ApiModelPredictionRun,
  ApiMonitoringMetrics,
  ApiReview,
  ApiUser,
} from './api'

type WorkspaceSectionKey =
  | 'customers'
  | 'golden'
  | 'campaigns'
  | 'reviews'
  | 'decisions'
  | 'monitoring'
  | 'models'
  | 'decisionsSummary'
  | 'monitoringMetrics'
  | 'forecastSummary'

type SectionLoadState = {
  status: 'idle' | 'loading' | 'success' | 'error'
  errorKind?: 'auth' | 'permission' | 'server' | 'timeout' | 'network'
  message?: string
}

const WORKSPACE_SECTION_LABELS: Record<WorkspaceSectionKey, string> = {
  customers: 'daftar pelanggan',
  golden: 'Golden Customer',
  campaigns: 'kampanye',
  reviews: 'antrean identitas',
  decisions: 'keputusan NBA',
  monitoring: 'monitoring',
  models: 'model',
  decisionsSummary: 'ringkasan dashboard',
  monitoringMetrics: 'ringkasan monitoring',
  forecastSummary: 'ringkasan proyeksi',
}

const WORKSPACE_RETRY_LABELS: Record<WorkspaceSectionKey, string> = {
  customers: 'Coba Lagi Daftar Pelanggan',
  golden: 'Coba Lagi Golden Customer',
  campaigns: 'Coba Lagi Kampanye',
  reviews: 'Coba Lagi Antrean Identitas',
  decisions: 'Coba Lagi Keputusan NBA',
  monitoring: 'Coba Lagi Monitoring',
  models: 'Coba Lagi Data Model',
  decisionsSummary: 'Coba Lagi Ringkasan Dashboard',
  monitoringMetrics: 'Coba Lagi Ringkasan Monitoring',
  forecastSummary: 'Coba Lagi Ringkasan Proyeksi',
}

const WORKSPACE_SECTION_ORDER: WorkspaceSectionKey[] = [
  'customers',
  'golden',
  'campaigns',
  'reviews',
  'decisions',
  'monitoring',
  'models',
  'decisionsSummary',
  'monitoringMetrics',
  'forecastSummary',
]

function classifySectionError(error: unknown): {
  errorKind: NonNullable<SectionLoadState['errorKind']>
  message: string
} {
  if (error instanceof ApiError) {
    if (error.status === 401) return { errorKind: 'auth', message: 'Sesi berakhir. Silakan masuk kembali.' }
    if (error.status === 403) return { errorKind: 'permission', message: 'Peran Anda tidak memiliki akses ke bagian ini.' }
    if (error.status === 408) return { errorKind: 'timeout', message: 'Waktu permintaan habis. Silakan coba lagi.' }
    if (error.status === 0) return { errorKind: 'network', message: 'Layanan tidak dapat dijangkau.' }
    if (error.status >= 500) return { errorKind: 'server', message: 'Layanan mengalami gangguan sementara.' }
    return { errorKind: 'server', message: 'Data belum dapat dimuat.' }
  }
  return { errorKind: 'network', message: 'Data belum dapat dimuat.' }
}

function formatWorkspaceBanner(
  states: Record<WorkspaceSectionKey, SectionLoadState>,
  attemptedKeys: WorkspaceSectionKey[],
): string {
  const failedKeys = WORKSPACE_SECTION_ORDER.filter(
    (key) => attemptedKeys.includes(key) && states[key].status === 'error',
  )
  if (failedKeys.length === 0) return ''
  if (attemptedKeys.length > 0 && failedKeys.length === attemptedKeys.length) {
    return 'Seluruh data dashboard belum dapat dimuat. Periksa koneksi atau coba lagi.'
  }
  const labels = failedKeys.map((key) => WORKSPACE_SECTION_LABELS[key])
  return `Sebagian data belum dapat dimuat (${labels.join(', ')}). Bagian lain tetap ditampilkan.`
}

type Page = 'dashboard' | 'customers' | 'campaigns' | 'reviews' | 'decisions' | 'monitoring' | 'governance' | 'models'

const pagePaths: Record<Page, string> = {
  dashboard: '/',
  customers: '/customers',
  campaigns: '/campaigns',
  reviews: '/identity-reviews',
  decisions: '/decisions',
  monitoring: '/monitoring',
  governance: '/governance',
  models: '/models',
}

function pageFromPath(path: string): Page {
  const normalized = path.replace(/\/$/, '') || '/'
  return (Object.entries(pagePaths) as Array<[Page, string]>).find(([, route]) => route === normalized)?.[0] ?? 'dashboard'
}

type Customer = {
  apiId: number
  id: string
  name: string
  initials: string
  segment: string
  value: string
  ltv: number | null
  churnRisk: string | null
  goldenCustomerId: string | null
  lastSeen: string
  email: string
  since: string
  nextBest: string
  color: string
  city?: string | null
  branchCode?: string | null
  status?: string | null
  isGoldenSnapshot?: boolean
  goldenSnapshot?: ApiGoldenCustomer | null
}

type CustomerSource = 'database' | 'golden'

type Campaign = {
  apiId: number
  name: string
  segment: string
  channel: string
  status: 'Unknown' | 'Draft' | 'Scheduled' | 'Running' | 'Pending approval' | 'Approved' | 'Rejected' | 'Completed' | 'Failed'
  reach: string
  messageDraft?: string
  executionStatus?: string
  executionSummary?: string
  nbaDecisionId?: number | null
  targetCustomerId?: number | null
  createdBy?: number | null
  latestMeasurement?: ApiCampaign['latest_measurement']
}

type IdentityReview = {
  apiId: number
  id: string
  subject: string
  candidates: string[]
  confidence: number
  reason: string
  status: 'Pending' | 'Approved' | 'Rejected'
}

type Decision = {
  id: string
  apiId: number
  customerApiId: number
  customer: string
  goldenCustomerId: string | null
  recommendation: string
  rationale: string
  status: 'Proposed' | 'Overridden' | 'Evaluated'
  selected?: string
  reason?: string
  engineVersion?: string
  noActionReason?: string | null
  expectedValue: number | null
  modelVersion: string | null
  modelReviewStatus: string | null
  scoreUnavailableReason: string | null
  servingReady: boolean | null
  unavailableSources: string[]
  isSimulated: boolean
}

function formatCustomerDate(
  raw: string | null | undefined,
  variant: 'date' | 'monthYear',
): string {
  if (!raw || typeof raw !== 'string') return 'Belum tersedia'
  const parsed = new Date(raw)
  if (Number.isNaN(parsed.getTime())) return 'Belum tersedia'
  return variant === 'date'
    ? new Intl.DateTimeFormat('id-ID', { dateStyle: 'medium' }).format(parsed)
    : new Intl.DateTimeFormat('id-ID', { month: 'short', year: 'numeric' }).format(parsed)
}

function mapCustomer(row: ApiCustomer): Customer {
  const colors = ['dark', 'accent'] as const
  const safeName = (row.full_name || '').trim() || row.customer_code || 'Pelanggan'
  return {
    apiId: row.id,
    id: row.customer_code,
    name: safeName,
    initials: safeName
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part[0] ?? '')
      .join('')
      .toUpperCase(),
    segment: row.segment || 'Belum tersedia',
    value:
      row.ltv === null || typeof row.ltv !== 'number' || Number.isNaN(row.ltv)
        ? 'Nilai pelanggan: Belum tersedia'
        : new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(row.ltv),
    ltv: row.ltv,
    churnRisk: row.churn_risk,
    goldenCustomerId: row.golden_customer_id,
    lastSeen: formatCustomerDate(row.created_at, 'date'),
    email: row.email || '',
    since: formatCustomerDate(row.created_at, 'monthYear'),
    nextBest: row.next_best_action ?? 'Belum ada rekomendasi',
    color: colors[row.id % colors.length],
  }
}

function formatIdr(amount: number | null | undefined): string {
  if (amount === null || amount === undefined || typeof amount !== 'number' || Number.isNaN(amount)) {
    return 'Belum tersedia'
  }
  return new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(amount)
}

function mapGoldenSnapshotToCustomer(snapshot: ApiGoldenCustomer, index: number): Customer {
  const colors = ['dark', 'accent'] as const
  const shortId = snapshot.golden_customer_id.slice(0, 8)
  const hasMappedCrmName = Boolean(snapshot.crm_customer_name && snapshot.crm_customer_name.trim())
  const displayName = hasMappedCrmName
    ? snapshot.crm_customer_name!.trim()
    : 'Nama pelanggan belum terhubung'
  const initials = hasMappedCrmName
    ? displayName
        .split(/\s+/)
        .slice(0, 2)
        .map((part) => part[0] ?? '')
        .join('')
        .toUpperCase()
    : shortId.slice(0, 2).toUpperCase()
  return {
    apiId: -(10000 + index),
    id: snapshot.crm_customer_code || snapshot.golden_customer_id,
    name: displayName,
    initials,
    segment: snapshot.lifecycle || 'Belum tersedia',
    value: 'Nilai pelanggan: Belum tersedia',
    ltv: null,
    churnRisk: null,
    goldenCustomerId: snapshot.golden_customer_id,
    lastSeen: formatCustomerDate(snapshot.cutoff_at, 'date'),
    email: '',
    since: formatCustomerDate(snapshot.cutoff_at, 'monthYear'),
    nextBest: 'Belum ada rekomendasi',
    color: colors[index % colors.length],
    status: snapshot.identity_status,
    isGoldenSnapshot: true,
    goldenSnapshot: snapshot,
  }
}

function mapCampaign(row: ApiCampaign): Campaign {
  const statusMap: Record<string, Campaign['status']> = {
    Draft: 'Draft',
    PendingApproval: 'Pending approval',
    Approved: 'Approved',
    Rejected: 'Rejected',
    Completed: 'Completed',
  }
  const executionResult = row.latest_execution?.result
  const audience = executionResult?.audience_size
  const variantB = executionResult?.variant_b_count
  const executionStatus = row.latest_execution?.status
  const sentCount = executionResult?.sent_count
  const skippedCount = executionResult?.skipped_count
  const targetableCount = executionResult?.targetable_count
  const controlExposureCount = executionResult?.control_exposure_count
  const identityMappingSkippedCount = executionResult?.identity_mapping_skipped_count
  const status: Campaign['status'] =
    row.status === 'Active'
      ? executionStatus === 'completed'
        ? 'Completed'
        : executionStatus === 'failed' || executionStatus === 'cancelled'
          ? 'Failed'
          : executionStatus === 'running' || executionStatus === 'cancel_requested'
            ? 'Running'
            : executionStatus === 'queued'
              ? 'Scheduled'
              : 'Unknown'
      : statusMap[row.status] ?? 'Unknown'

  const executionSummary =
    typeof audience === 'number'
      ? `${audience.toLocaleString('id-ID')} pelanggan · target ${formatPersistedCount(targetableCount)} · terkirim simulasi ${formatPersistedCount(sentCount)} · dilewati ${formatPersistedCount(skippedCount)} · tanpa Golden ID ${formatPersistedCount(identityMappingSkippedCount)} · holdout ${formatPersistedCount(variantB)} · paparan holdout ${formatPersistedCount(controlExposureCount)} · ${executionResult?.external_delivery === false ? 'tanpa pengiriman eksternal' : 'mode pengiriman belum diketahui'} · ${executionStatus === 'completed' ? 'simulasi selesai' : `job ${executionStatus ?? 'antrean'}`}`
      : executionStatus === 'failed'
        ? 'Simulasi gagal'
        : executionStatus
          ? `Simulasi ${executionStatus}`
          : undefined

  return {
    apiId: row.id,
    name: row.name,
    segment: row.target_segment,
    channel: `${row.channel} (Simulator)`,
    status,
    reach: typeof audience === 'number' ? audience.toLocaleString('id-ID') : 'Belum tersedia',
    messageDraft: row.message_draft ?? '',
    executionStatus,
    executionSummary,
    nbaDecisionId: row.nba_decision_id,
    targetCustomerId: row.target_customer_id,
    createdBy: row.created_by ?? null,
    latestMeasurement: row.latest_measurement,
  }
}

function mapReview(row: ApiReview): IdentityReview {
  return {
    apiId: row.id,
    id: `IR-${row.id}`,
    subject: row.subject_reference,
    candidates: row.candidate_references,
    confidence: row.confidence,
    reason: row.flagged_reason || row.review_note || `Kasus identitas ${row.status}; perlu keputusan reviewer.`,
    status: row.status === 'pending' ? 'Pending' : row.decision === 'approved' ? 'Approved' : 'Rejected',
  }
}

function mapDecision(row: ApiDecision): Decision {
  const explanation = row.reason ?? row.rationale.reason
  const unavailableValue = row.unavailable_sources ?? row.rationale.unavailable_sources
  const unavailableSources = Array.isArray(unavailableValue)
    ? unavailableValue.filter((source): source is string => typeof source === 'string')
    : []
  const expectedValue = row.expected_value ?? row.rationale.expected_value
  const modelVersion = row.model_version ?? row.rationale.model_version
  const modelReviewStatus = row.rationale.model_review_status
  const scoreUnavailableReason = row.rationale.score_unavailable_reason
  const servingReady = row.serving_ready ?? row.rationale.serving_ready

  const trimmedName = (row.customer_name || '').trim()
  const trimmedCode = (row.customer_code || '').trim()
  const customerLabel =
    !trimmedCode || trimmedName.toLowerCase() === trimmedCode.toLowerCase()
      ? trimmedName || trimmedCode || `Pelanggan #${row.customer_id}`
      : `${trimmedName} · ${trimmedCode}`

  return {
    apiId: row.id,
    id: `NBA-${row.id}`,
    customerApiId: row.customer_id,
    customer: customerLabel,
    goldenCustomerId: row.golden_customer_id ?? null,
    recommendation: row.recommended_action,
    rationale: typeof explanation === 'string' && explanation.trim() ? explanation : 'Alasan belum tersedia',
    status: row.status === 'overridden' ? 'Overridden' : row.status === 'accepted' ? 'Evaluated' : 'Proposed',
    selected: row.selected_action ?? undefined,
    reason: row.override_reason ?? undefined,
    engineVersion: typeof row.rationale.engine_version === 'string' ? row.rationale.engine_version : undefined,
    noActionReason: typeof row.rationale.no_action_reason === 'string' ? row.rationale.no_action_reason : null,
    expectedValue:
      typeof expectedValue === 'number' && Number.isFinite(expectedValue) && unavailableSources.length === 0
        ? expectedValue
        : null,
    modelVersion: typeof modelVersion === 'string' && modelVersion.trim() ? modelVersion : null,
    modelReviewStatus: typeof modelReviewStatus === 'string' ? modelReviewStatus : null,
    scoreUnavailableReason: typeof scoreUnavailableReason === 'string' ? scoreUnavailableReason : null,
    servingReady: typeof servingReady === 'boolean' ? servingReady : null,
    unavailableSources,
    isSimulated: row.rationale.is_simulated === true,
  }
}

export const SIMULATED_BADGE_TEXT = 'Data Contoh / Simulasi Demo'

function SimulatedBadge() {
  return (
    <span
      className="provenance-pill provenance-pill-synthetic"
      title="Data sintetis demo (CR-DEMO-01), bukan hasil model produksi atau data pelanggan nyata"
    >
      {SIMULATED_BADGE_TEXT}
    </span>
  )
}

// Factual provenance for the user's own generator output (not "simulation", not real customers).
function GeneratorDatasetBadge() {
  return (
    <span
      className="provenance-pill"
      title={`Output generator data milik pengguna, bukan data pelanggan produksi. Batch: ${GENERATOR_BATCH_ID}`}
    >
      Dataset generator · batch {GENERATOR_BATCH_ID.slice(0, 8)}…
    </span>
  )
}

const CLV_SCOPE_NOTE = 'CLV: horizon 12 bulan; pendapatan, bukan laba'

function clvChurnLabels(summary: ApiDecisionsSummary | null): { clv: string; churn: string } {
  const overview = summary?.score_overview
  if (!overview || overview.records === 0) {
    return { clv: 'Belum tersedia', churn: 'Belum ada skor yang disetujui untuk NBA' }
  }
  const clv =
    overview.avg_clv_amount === null ? 'Belum tersedia' : `Rata-rata CLV ${formatIdr(overview.avg_clv_amount)}`
  const churn =
    overview.high_churn_count === null
      ? 'Belum tersedia'
      : `${overview.high_churn_count.toLocaleString('id-ID')} dari ${overview.records.toLocaleString('id-ID')} skor berisiko tinggi`
  return { clv, churn }
}

function forecastStatusLabel(forecast: ApiForecast | null): string {
  if (!forecast) return 'Belum tersedia'
  if (forecast.status === 'AWAITING_OUTCOMES') return 'AWAITING_OUTCOMES: menunggu hasil pengukuran kampanye'
  return 'Proyeksi belum tersambung'
}

// Malformed API payloads render as unavailable instead of crashing the page.
function count(value: unknown): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString('id-ID') : 'Belum tersedia'
}

function DecisionSummaryStrip({ summary }: { summary: ApiDecisionsSummary }) {
  const evText =
    typeof summary.expected_value_total === 'number' ? formatIdr(summary.expected_value_total) : 'Belum tersedia'
  const topActions = Array.isArray(summary.top_actions) ? summary.top_actions : []
  return (
    <section className="panel" aria-label="Ringkasan keputusan NBA">
      <div className="panel-kicker" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        RINGKASAN KEPUTUSAN ({count(summary.window_size)} keputusan terbaru)
        {summary.is_simulated && <SimulatedBadge />}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(170px,1fr))', gap: 12, marginTop: 12 }}>
        <div className="golden-kpi-card">
          <small>Total dievaluasi</small>
          <b>{count(summary.total_evaluated)}</b>
          <span>Aktif {count(summary.active_count)} · NO_ACTION {count(summary.no_action_count)}</span>
        </div>
        <div className="golden-kpi-card">
          <small>Siap dipakai NBA</small>
          <b>{count(summary.serving_ready_count)}</b>
          <span>Dengan EV angka: {count(summary.expected_value_count)}</span>
        </div>
        <div className="golden-kpi-card">
          <small>Total expected value</small>
          <b>{evText}</b>
          <span>Hanya keputusan siap dipakai</span>
        </div>
        <div className="golden-kpi-card">
          <small>Aksi teratas</small>
          <b>{topActions.length > 0 ? topActions[0].action : 'Belum tersedia'}</b>
          <span>
            {topActions.length > 0
              ? topActions.map((item) => `${item.action} ${item.count}`).join(' · ')
              : 'Belum ada aksi aktif'}
          </span>
        </div>
      </div>
    </section>
  )
}

function MonitoringMetricsPanel({
  metrics,
  forecast,
}: {
  metrics: ApiMonitoringMetrics | null
  forecast: ApiForecast | null
}) {
  const ratio = metrics?.no_action_vs_active?.no_action_ratio
  const suppression = Array.isArray(metrics?.suppression_breakdown) ? metrics.suppression_breakdown : []
  const evTotal = metrics?.ev_projection?.expected_value_total
  return (
    <section className="panel" aria-label="Metrik keputusan dan proyeksi">
      <div className="panel-kicker" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        METRIK KEPUTUSAN NBA (MODUL B)
        {metrics?.is_simulated && <SimulatedBadge />}
      </div>
      {metrics ? (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(200px,1fr))', gap: 12, marginTop: 12 }}>
          <div className="golden-kpi-card">
            <small>NO_ACTION vs aktif</small>
            <b>
              {count(metrics.no_action_vs_active?.no_action)} / {count(metrics.no_action_vs_active?.active)}
            </b>
            <span>
              Rasio NO_ACTION:{' '}
              {typeof ratio === 'number' ? `${Math.round(ratio * 100)}%` : 'Belum tersedia'}
            </span>
          </div>
          <div className="golden-kpi-card">
            <small>Alasan supresi</small>
            <b>{suppression.length > 0 ? suppression[0].reason : 'Belum tersedia'}</b>
            <span>
              {suppression.length > 0
                ? suppression.map((item) => `${item.reason} ${item.count}`).join(' · ')
                : 'Tidak ada NO_ACTION'}
            </span>
          </div>
          <div className="golden-kpi-card">
            <small>Proyeksi EV</small>
            <b>{typeof evTotal === 'number' ? formatIdr(evTotal) : 'Belum tersedia'}</b>
            <span>{metrics.ev_projection?.scope ?? 'Belum tersedia'}</span>
          </div>
        </div>
      ) : (
        <p className="muted" style={{ marginTop: 12 }}>Belum tersedia: metrik keputusan belum dapat dimuat.</p>
      )}
      <p className="muted" style={{ marginTop: 12 }}>
        Skenario kampanye pada proyeksi: {forecastStatusLabel(forecast)}
        {forecast?.reason ? ` — ${forecast.reason}` : ''}
      </p>
    </section>
  )
}

function scoreAvailabilityLabel(code: string | null): string | null {
  if (!code) return null
  const labels: Record<string, string> = {
    SCORE_ROW_MISSING: 'Skor prediksi belum tersedia.',
    MODEL_RUN_NOT_REVIEWED: 'Skor menunggu pemeriksaan reviewer.',
    MODEL_RUN_REVIEWED_BY_SUBMITTER: 'Reviewer harus berbeda dari pengirim model.',
    MODEL_USAGE_NOT_APPROVED: 'Skor belum disetujui untuk digunakan.',
    SCORE_CONTRACT_NOT_SERVING: 'Format skor belum lengkap menurut kontrak; skor tidak digunakan.',
    SCORE_FIELDS_INCOMPLETE: 'Data skor belum lengkap; skor tidak digunakan.',
    SCORE_VALUES_INVALID: 'Nilai skor tidak valid; skor tidak digunakan.',
    SCORE_EXPIRED: 'Skor prediksi sudah kedaluwarsa; skor tidak digunakan.',
    SCORE_CUSTOMER_MISMATCH: 'Identitas skor tidak cocok dengan pelanggan; skor tidak digunakan.',
  }
  return labels[code] ?? 'Skor belum dapat digunakan.'
}

function scoreServingStatus(
  decision: Pick<Decision, 'servingReady' | 'modelReviewStatus' | 'scoreUnavailableReason'>,
): string {
  if (decision.servingReady === true) return 'Skor siap dipakai NBA'
  if (decision.scoreUnavailableReason === 'SCORE_ROW_MISSING') return 'Skor belum tersedia'
  if (decision.scoreUnavailableReason === 'SCORE_CONTRACT_NOT_SERVING') return 'Skor belum memenuhi kontrak; belum dapat dipakai NBA'
  if (decision.scoreUnavailableReason === 'SCORE_EXPIRED') return 'Skor sudah kedaluwarsa'
  if (decision.scoreUnavailableReason === 'SCORE_CUSTOMER_MISMATCH') return 'ID skor tidak cocok dengan pelanggan'
  if (decision.modelReviewStatus === 'pending_review') return 'Skor tersedia, menunggu pemeriksaan reviewer'
  if (decision.modelReviewStatus === 'rejected') return 'Skor ditolak saat review'
  if (decision.scoreUnavailableReason === 'MODEL_RUN_REVIEWED_BY_SUBMITTER') return 'Review tidak sah; reviewer harus orang berbeda'
  if (decision.scoreUnavailableReason === 'MODEL_USAGE_NOT_APPROVED') return 'Sudah direview, belum disetujui untuk NBA'
  if (decision.scoreUnavailableReason) return scoreAvailabilityLabel(decision.scoreUnavailableReason) ?? 'Skor belum dapat digunakan'
  if (decision.modelReviewStatus === 'reviewed') return 'Skor disetujui; sumber NBA lain belum lengkap'
  return 'Status skor belum tersedia'
}

function formatModelReviewStatus(status: string | null): string {
  if (status === 'reviewed') return 'Sudah diperiksa'
  if (status === 'pending_review') return 'Menunggu pemeriksaan'
  if (status === 'rejected') return 'Ditolak'
  return 'Belum tersedia'
}

const UNAVAILABLE_SOURCE_LABELS: Record<string, string> = {
  consent: 'izin kontak',
  complaint_history: 'riwayat keluhan',
  eligibility: 'kelayakan pelanggan',
  product_suitability: 'kesesuaian produk',
  model_scores: 'skor model',
}

function describeNbaReason(decision: Decision): string {
  if (decision.status !== 'Evaluated') {
    return decision.rationale
  }
  if (decision.scoreUnavailableReason === 'SCORE_ROW_MISSING') {
    return 'Skor model belum tersedia.'
  }
  if (decision.scoreUnavailableReason === 'MODEL_RUN_NOT_REVIEWED') {
    return 'Skor model menunggu pemeriksaan reviewer.'
  }
  if (decision.scoreUnavailableReason === 'MODEL_USAGE_NOT_APPROVED') {
    return 'Skor model sudah diperiksa, tetapi belum diizinkan admin untuk dipakai.'
  }
  if (decision.scoreUnavailableReason === 'SCORE_FIELDS_INCOMPLETE') {
    return 'Data skor model belum lengkap.'
  }
  if (decision.scoreUnavailableReason === 'SCORE_EXPIRED') {
    return 'Skor model sudah kedaluwarsa.'
  }
  if (decision.scoreUnavailableReason === 'SCORE_VALUES_INVALID') {
    return 'Nilai skor model tidak valid.'
  }
  if (decision.scoreUnavailableReason === 'SCORE_CUSTOMER_MISMATCH') {
    return 'Identitas skor model tidak cocok dengan pelanggan.'
  }
  if (decision.scoreUnavailableReason === 'SCORE_CONTRACT_NOT_SERVING') {
    return 'Format skor model belum memenuhi kontrak serving.'
  }
  if (decision.scoreUnavailableReason === 'MODEL_RUN_REVIEWED_BY_SUBMITTER') {
    return 'Pemeriksaan model tidak sah karena reviewer sama dengan pengirim.'
  }
  if (decision.noActionReason === 'INPUT_SOURCE_UNAVAILABLE' && decision.unavailableSources.length > 0) {
    const readable = decision.unavailableSources.map((source) => UNAVAILABLE_SOURCE_LABELS[source] ?? source)
    return `Data pelanggan belum lengkap (${readable.join(', ')} belum tersedia).`
  }
  if (
    decision.noActionReason &&
    ['NOT_ELIGIBLE', 'NO_CONSENT', 'CONTACT_CAP_REACHED', 'OPEN_COMPLAINT'].includes(decision.noActionReason)
  ) {
    return decision.rationale || 'Pelanggan tidak memenuhi syarat.'
  }
  return decision.rationale || 'Tidak ada tindakan yang direkomendasikan oleh hasil evaluasi.'
}

function formatMeasurementValue(value: unknown, status?: unknown): string {
  if (String(status ?? '').toUpperCase() === 'AWAITING_OUTCOMES') return 'Menunggu hasil (AWAITING_OUTCOMES)'
  if (value === null || value === undefined) return 'Belum tersedia'
  return typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString('id-ID') : String(value)
}

function formatPersistedCount(value: unknown): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString('id-ID') : 'belum tercatat'
}

function isAwaitingOutcomes(status: unknown): boolean {
  return String(status ?? '').toUpperCase() === 'AWAITING_OUTCOMES'
}

// Attribution (FR uplift): what is missing before incremental revenue can be computed.
const ATTRIBUTION_AWAITING_TEXT =
  'AWAITING_OUTCOMES: atribusi belum dapat dihitung. Dibutuhkan (1) data paparan/exposure pesan simulasi per pelanggan, ' +
  '(2) data konversi (transaksi) dalam jendela konversi kampanye 30 hari (K-08/K-09), dan (3) grup holdout/control yang ' +
  'tidak menerima pesan sebagai pembanding. Nilai inkremental muncul setelah ketiganya tersedia; tidak ada angka contoh.'

function AttributionStatusNote({ status }: { status: unknown }) {
  const code = String(status ?? '').toUpperCase()
  if (code === 'AWAITING_OUTCOMES') {
    return (
      <small className="attribution-status-note" data-status="AWAITING_OUTCOMES">
        {ATTRIBUTION_AWAITING_TEXT}
      </small>
    )
  }
  if (code === 'CONTROL_GROUP_EMPTY') {
    return (
      <small className="attribution-status-note" data-status="CONTROL_GROUP_EMPTY">
        CONTROL_GROUP_EMPTY: grup holdout/control kosong, sehingga uplift tidak dapat dibandingkan.
      </small>
    )
  }
  return null
}

// Exact NBA reason codes (services/decision/nba/serving.py + engine.py) in Indonesian.
const NBA_REASON_CODE_LABELS: Record<string, string> = {
  SCORE_ROW_MISSING: 'Belum ada baris skor model untuk pelanggan ini.',
  MODEL_RUN_NOT_REVIEWED: 'Run model belum direview.',
  MODEL_RUN_REVIEWED_BY_SUBMITTER: 'Review tidak sah: reviewer sama dengan pengirim model.',
  MODEL_USAGE_NOT_APPROVED: 'Run model sudah direview tetapi belum disetujui untuk dipakai.',
  SCORE_FIELDS_INCOMPLETE: 'Field skor wajib (churn, propensity, CLV, lifecycle) belum lengkap.',
  SCORE_VALUES_INVALID: 'Nilai skor di luar rentang yang sah.',
  SCORE_CONTRACT_NOT_SERVING: 'Status kontrak skor bukan untuk serving (mis. SCHEMA_PARTIAL).',
  SCORE_EXPIRED: 'Skor lewat masa berlaku 30 hari sejak cutoff.',
  SCORE_CUSTOMER_MISMATCH: 'ID pelanggan pada skor tidak cocok.',
  INPUT_SOURCE_UNAVAILABLE: 'Sebagian sumber data keputusan belum tersedia.',
  OPT_OUT_SUPPRESSED: 'Pelanggan menolak dihubungi (opt-out).',
  FREQ_CAP_SUPPRESSED: 'Batas frekuensi kontak sudah tercapai.',
  ALL_CANDIDATES_BLOCKED: 'Semua aksi kandidat terblokir aturan kelayakan.',
  BELOW_MIN_EV: 'Nilai harapan semua aksi di bawah ambang minimum.',
}

function nbaReasonCodes(decision: Decision): Array<{ code: string; label: string }> {
  const codes = [decision.scoreUnavailableReason, decision.noActionReason].filter(
    (code, index, all): code is string => typeof code === 'string' && code !== '' && all.indexOf(code) === index,
  )
  return codes.map((code) => ({ code, label: NBA_REASON_CODE_LABELS[code] ?? 'Kode alasan dari API.' }))
}

const PREDICTION_REASON_LABELS: Record<string, string> = {
  NO_APPROVED_RUN: 'belum ada run CHURN yang direview dan disetujui untuk dipakai',
  NOT_IN_RUN: 'pelanggan tidak ada di run CHURN yang disetujui',
  EXPIRED: 'skor lewat masa berlaku 30 hari sejak cutoff',
  INSUFFICIENT_ROLE: 'peran Anda tidak memiliki akses data model',
}

function predictionReasonLabel(prediction: ApiLatestPrediction | null | undefined): string {
  if (!prediction) return 'status skor belum dapat dimuat'
  if (prediction.status === 'SCORED') return 'run yang disetujui tidak memuat tier CLV FRD'
  return PREDICTION_REASON_LABELS[prediction.reason ?? ''] ?? 'status skor tidak dikenal'
}

function formatProbability(value: number | null | undefined): string | null {
  return typeof value === 'number' && Number.isFinite(value)
    ? value.toLocaleString('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 3 })
    : null
}

function clvField(prediction: ApiLatestPrediction | null | undefined, pattern: RegExp): string | null {
  const fields = prediction?.clv_fields ?? {}
  const key = Object.keys(fields).sort().find((name) => pattern.test(name))
  const value = key ? fields[key] : null
  return value === null || value === undefined || value === '' ? null : String(value)
}

function clvTierLabel(prediction: ApiLatestPrediction | null | undefined): string | null {
  if (prediction?.status !== 'SCORED' || !prediction.clv_tier_frd) return null
  const amount = typeof prediction.clv_amount === 'number' ? ` · ${formatIdr(prediction.clv_amount)}` : ''
  return `${prediction.clv_tier_frd}${amount}`
}

// Channel simulator whitelist; must match api/campaigns.py SIMULATED_CHANNELS.
type SimulatedChannel = 'email_sim' | 'push_sim' | 'sms_sim'

const NUDGE_REASON_LABELS: Record<string, string> = {
  NO_NBA_DECISION: 'Kampanye tidak berasal dari rekomendasi NBA; draf personal butuh satu pelanggan target dari NBA.',
  NO_PROMOTION_ACTION: 'Aksi NBA ini tidak memiliki template pesan otomatis.',
  NO_TARGET_CUSTOMER: 'Kampanye belum memiliki pelanggan target.',
  IDENTITY_NOT_APPROVED: 'Golden ID pelanggan belum disetujui; fakta pesan tidak boleh dipakai.',
  CONSENT_UNAVAILABLE: 'Data izin kontak (consent K-10) tidak tersedia; draf tidak dibuat (fail-closed).',
  CHANNEL_NOT_CONSENTED: 'Pelanggan tidak memberi izin untuk kanal kampanye ini.',
  CATALOGUE_UNAVAILABLE: 'Katalog produk belum tersambung; kesesuaian aksi tidak dapat diperiksa.',
  ACTION_NOT_SUITABLE: 'Katalog aktif tidak mendukung aksi ini untuk pelanggan tersebut.',
  DRAFT_REJECTED_MISSING_FACTS: 'Fakta wajib template belum tersedia di sumber data.',
  MESSAGE_BLOCKED_BY_GUARDRAIL: 'Draf diblokir Safety Scanner.',
  CHANNEL_NOT_ALLOWED: 'Kanal kampanye tidak diizinkan untuk aksi ini.',
  NO_TEMPLATE_FOR_ACTION: 'Aksi ini tidak memiliki template pesan otomatis.',
}

function App() {
  const [page, setPageState] = useState<Page>(() => pageFromPath(window.location.pathname))
  const [governanceTab, setGovernanceTab] = useState<GovernanceTab>('rbac')
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const [token, setToken] = useState<string | null>(() => getStoredToken())
  const [user, setUser] = useState<ApiUser | null>(null)
  const [authLoading, setAuthLoading] = useState(() => Boolean(getStoredToken()))
  const [dataLoading, setDataLoading] = useState(false)
  const [apiError, setApiError] = useState('')
  const [customerRows, setCustomerRows] = useState<Customer[]>([])
  const [dbCustomers, setDbCustomers] = useState<Customer[]>([])
  const [goldenSnapshots, setGoldenSnapshots] = useState<ApiGoldenCustomer[]>([])
  const [sourceFailed, setSourceFailed] = useState({ crm: false, golden: false })
  const [attemptedSections, setAttemptedSections] = useState<WorkspaceSectionKey[]>(WORKSPACE_SECTION_ORDER)
  const [sectionStates, setSectionStates] = useState<Record<WorkspaceSectionKey, SectionLoadState>>({
    customers: { status: 'idle' },
    golden: { status: 'idle' },
    campaigns: { status: 'idle' },
    reviews: { status: 'idle' },
    decisions: { status: 'idle' },
    monitoring: { status: 'idle' },
    models: { status: 'idle' },
    decisionsSummary: { status: 'idle' },
    monitoringMetrics: { status: 'idle' },
    forecastSummary: { status: 'idle' },
  })
  const [modelRuns, setModelRuns] = useState<ApiModelPredictionRun[]>([])
  const [preferredCustomerSource, setPreferredCustomerSource] = useState<CustomerSource>('golden')
  const [selectedCustomer, setSelectedCustomer] = useState<Customer | null>(null)
  const [search, setSearch] = useState('')
  const [campaigns, setCampaigns] = useState<Campaign[]>([])
  const [reviews, setReviews] = useState<IdentityReview[]>([])
  const [reviewsError, setReviewsError] = useState('')
  const [decisions, setDecisions] = useState<Decision[]>([])
  const [monitoringData, setMonitoringData] = useState<{
    drift: Array<Record<string, unknown>>
    campaign_measurements: Array<Record<string, unknown>>
    audit: Array<Record<string, unknown>>
    pipeline_runs: Array<Record<string, unknown>>
  }>({ drift: [], campaign_measurements: [], audit: [], pipeline_runs: [] })
  const [decisionSummary, setDecisionSummary] = useState<ApiDecisionsSummary | null>(null)
  const [monitoringMetrics, setMonitoringMetrics] = useState<ApiMonitoringMetrics | null>(null)
  const [forecast, setForecast] = useState<ApiForecast | null>(null)
  const [builderOpen, setBuilderOpen] = useState(false)
  const [builderPresetDecisionId, setBuilderPresetDecisionId] = useState<number | null>(null)
  const [notice, setNotice] = useState('')
  const [provenance, setProvenance] = useState<Record<string, unknown> | null>(null)
  const provenanceRequestRef = useRef(0)
  const tokenRef = useRef(token)
  tokenRef.current = token

  // Token-aware: a late 401 from an already replaced session must not log out the new one.
  function expireSession(forToken: string) {
    if (tokenRef.current !== forToken) return
    storeToken(null)
    setToken(null)
    setUser(null)
  }

  function setPage(next: Page) {
    if (next !== page || window.location.pathname !== pagePaths[next]) {
      window.history.pushState({ page: next }, '', pagePaths[next])
    }
    setPageState(next)
    setMobileNavOpen(false)
  }

  function openGovernance(tab: GovernanceTab) {
    setGovernanceTab(tab)
    setPage('governance')
  }

  useEffect(() => {
    const syncRoute = () => {
      const normalized = window.location.pathname.replace(/\/$/, '') || '/'
      const next = pageFromPath(normalized)
      if (!Object.values(pagePaths).includes(normalized)) {
        window.history.replaceState({ page: 'dashboard' }, '', pagePaths.dashboard)
      }
      setPageState(next)
      setMobileNavOpen(false)
    }
    window.addEventListener('popstate', syncRoute)
    const normalized = window.location.pathname.replace(/\/$/, '') || '/'
    if (!Object.values(pagePaths).includes(normalized)) {
      window.history.replaceState({ page }, '', pagePaths[page])
    }
    return () => window.removeEventListener('popstate', syncRoute)
  }, [])

  useEffect(() => {
    if (!mobileNavOpen) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMobileNavOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [mobileNavOpen])

  async function refreshWorkspace(sessionToken: string, roles: string[]) {
    setApiError('')
    const canLoadReviews = roles.some((role) => ['admin', 'operator'].includes(role))
    const canLoadModels = roles.some((role) => ['admin', 'analyst'].includes(role))
    const activeKeys: WorkspaceSectionKey[] = [
      'customers',
      'golden',
      'campaigns',
      ...(canLoadReviews ? (['reviews'] as WorkspaceSectionKey[]) : []),
      'decisions',
      'monitoring',
      ...(canLoadModels ? (['models'] as WorkspaceSectionKey[]) : []),
      'decisionsSummary',
      'monitoringMetrics',
      'forecastSummary',
    ]
    setAttemptedSections(activeKeys)
    setSectionStates((prev) => {
      const next = { ...prev }
      for (const key of activeKeys) next[key] = { status: 'loading' }
      return next
    })
    setReviewsError('')
    // Resiliensi: muat dalam gelombang berurutan (maks 2-3 request paralel per gelombang)
    // agar tidak menimbulkan burst/pool starvation pada DB_POOL_SIZE=1 serverless.
    // Jangan memulai promise gelombang berikutnya sebelum gelombang sebelumnya selesai.
    const wave1 = await Promise.allSettled([
      api.customers(sessionToken, { limit: 100 }),
      api.goldenCustomers(sessionToken, { limit: 200 }),
    ])
    const wave2 = await Promise.allSettled([
      api.campaigns(sessionToken),
      api.monitoring(sessionToken),
      api.decisions(sessionToken),
    ])
    const wave3 = await Promise.allSettled([
      canLoadReviews
        ? api.reviews(sessionToken).catch((err: unknown) => {
            setReviewsError(err instanceof Error ? err.message : 'Gagal memuat antrean cek kecocokan identitas.')
            throw err
          })
        : Promise.resolve([] as Awaited<ReturnType<typeof api.reviews>>),
      canLoadModels
        ? api.modelPredictionRuns(sessionToken)
        : Promise.resolve([] as ApiModelPredictionRun[]),
    ])
    const settled = [
      wave1[0],
      wave1[1],
      wave2[0],
      wave3[0],
      wave2[2],
      wave2[1],
      wave3[1],
    ] as const
    const unauthorized = settled.some(
      (res) => res.status === 'rejected' && res.reason instanceof ApiError && res.reason.status === 401,
    )
    if (unauthorized) {
      expireSession(sessionToken)
      return
    }

    const nextStates: Record<WorkspaceSectionKey, SectionLoadState> = {
      customers: { status: 'idle' },
      golden: { status: 'idle' },
      campaigns: { status: 'idle' },
      reviews: { status: 'idle' },
      decisions: { status: 'idle' },
      monitoring: { status: 'idle' },
      models: { status: 'idle' },
      decisionsSummary: { status: 'loading' },
      monitoringMetrics: { status: 'loading' },
      forecastSummary: { status: 'loading' },
    }
    const keysByIndex: WorkspaceSectionKey[] = [
      'customers',
      'golden',
      'campaigns',
      'reviews',
      'decisions',
      'monitoring',
      'models',
    ]
    settled.forEach((result, idx) => {
      const key = keysByIndex[idx]
      if (!activeKeys.includes(key)) {
        nextStates[key] = { status: 'idle' }
        return
      }
      if (result.status === 'fulfilled') {
        nextStates[key] = { status: 'success' }
      } else {
        const classified = classifySectionError(result.reason)
        nextStates[key] = { status: 'error', ...classified }
      }
    })
    setSectionStates(nextStates)
    const banner = formatWorkspaceBanner(nextStates, activeKeys)
    if (banner) {
      setApiError(banner)
    }

    const customerData = settled[0].status === 'fulfilled' ? settled[0].value : []
    const goldenData = settled[1].status === 'fulfilled' ? settled[1].value : []
    const campaignData = settled[2].status === 'fulfilled' ? settled[2].value : []
    const reviewData = settled[3].status === 'fulfilled' ? settled[3].value : []
    const decisionData = settled[4].status === 'fulfilled' ? settled[4].value : []
    const monitoring =
      settled[5].status === 'fulfilled'
        ? settled[5].value
        : {
            drift: [] as Array<Record<string, unknown>>,
            campaign_measurements: [] as Array<Record<string, unknown>>,
            audit: [] as Array<Record<string, unknown>>,
            pipeline_runs: [] as Array<Record<string, unknown>>,
          }
    const runsData = settled[6].status === 'fulfilled' ? settled[6].value : []
    // Failed loads are unknown, not empty: counts must not render as 0.
    setSourceFailed({ crm: settled[0].status === 'rejected', golden: settled[1].status === 'rejected' })
    if (settled[6].status === 'fulfilled') setModelRuns(runsData)

    const effectiveGolden = settled[1].status === 'fulfilled' ? goldenData : goldenSnapshots
    const goldenById = new Map(effectiveGolden.map((snap) => [snap.golden_customer_id, snap]))
    const mappedDbCustomers =
      settled[0].status === 'fulfilled'
        ? customerData.map((row) => {
            const mapped = mapCustomer(row)
            if (mapped.goldenCustomerId && goldenById.has(mapped.goldenCustomerId)) {
              mapped.goldenSnapshot = goldenById.get(mapped.goldenCustomerId) ?? null
            }
            return mapped
          })
        : dbCustomers
    if (settled[1].status === 'fulfilled') setGoldenSnapshots(goldenData)
    if (settled[0].status === 'fulfilled') {
      setDbCustomers(mappedDbCustomers)
      setCustomerRows(mappedDbCustomers)
    }

    const activeCustomer =
      mappedDbCustomers.find((customer) => customer.id === selectedCustomer?.id) ??
      mappedDbCustomers[0] ??
      (effectiveGolden[0] ? mapGoldenSnapshotToCustomer(effectiveGolden[0], 0) : null)

    setSelectedCustomer(activeCustomer)
    if (settled[2].status === 'fulfilled') setCampaigns(campaignData.map(mapCampaign))
    if (settled[3].status === 'fulfilled') setReviews(reviewData.map(mapReview))
    if (settled[4].status === 'fulfilled') setDecisions(decisionData.map(mapDecision))
    if (settled[5].status === 'fulfilled') setMonitoringData(monitoring)
    // Endpoint ringkasan dimuat bertahap (Wave 4 lalu Wave 5) agar decisionsSummary
    // dan monitoringMetrics tidak berebut koneksi pool secara bersamaan.
    const wave4 = await Promise.allSettled([
      api.decisionsSummary(sessionToken),
    ])
    const wave5 = await Promise.allSettled([
      api.monitoringMetrics(sessionToken),
      api.forecasts(sessionToken),
    ])
    const summaryResults = [wave4[0], wave5[0], wave5[1]] as const
    if (
      summaryResults.some(
        (res) => res.status === 'rejected' && res.reason instanceof ApiError && res.reason.status === 401,
      )
    ) {
      expireSession(sessionToken)
      return
    }
    if (wave4[0].status === 'fulfilled') setDecisionSummary(wave4[0].value)
    if (wave5[0].status === 'fulfilled') setMonitoringMetrics(wave5[0].value)
    if (wave5[1].status === 'fulfilled') setForecast(wave5[1].value)

    const summaryKeys: WorkspaceSectionKey[] = [
      'decisionsSummary',
      'monitoringMetrics',
      'forecastSummary',
    ]
    const finalStates: Record<WorkspaceSectionKey, SectionLoadState> = { ...nextStates }
    summaryResults.forEach((result, idx) => {
      const key = summaryKeys[idx]
      if (result.status === 'fulfilled') {
        finalStates[key] = { status: 'success' }
      } else {
        finalStates[key] = { status: 'error', ...classifySectionError(result.reason) }
      }
    })
    setSectionStates(finalStates)
    setApiError(formatWorkspaceBanner(finalStates, activeKeys))

    // Muat provenance setelah gelombang ringkasan selesai agar tidak mengganggu
    // koneksi pool pada Wave 4-5.
    if (activeCustomer && activeCustomer.apiId > 0) {
      const reqId = ++provenanceRequestRef.current
      void api
        .customerProvenance(sessionToken, activeCustomer.apiId)
        .then((res) => {
          if (provenanceRequestRef.current === reqId) setProvenance(res)
        })
        .catch((error: unknown) => {
          if (error instanceof ApiError && error.status === 401) {
            expireSession(sessionToken)
            return
          }
          if (provenanceRequestRef.current === reqId) {
            setProvenance(null)
            setApiError('Gagal memuat provenance pelanggan dari API.')
          }
        })
    } else if (activeCustomer?.isGoldenSnapshot && activeCustomer.goldenCustomerId && roles.some((r) => ['admin', 'analyst'].includes(r))) {
      const reqId = ++provenanceRequestRef.current
      void api
        .goldenProvenance(sessionToken, activeCustomer.goldenCustomerId)
        .then((res) => {
          if (provenanceRequestRef.current === reqId) setProvenance(res)
        })
        .catch((error: unknown) => {
          if (error instanceof ApiError && error.status === 401) {
            expireSession(sessionToken)
            return
          }
          if (provenanceRequestRef.current === reqId) {
            setProvenance(null)
            setApiError('Gagal memuat provenance Golden dari API.')
          }
        })
    } else {
      setProvenance(null)
    }
  }

  async function retryWorkspaceSection(key: WorkspaceSectionKey) {
    if (!token || sectionStates[key].status === 'loading') return
    setSectionStates((prev) => ({ ...prev, [key]: { status: 'loading' } }))
    try {
      if (key === 'customers') {
        const customerData = await api.customers(token, { limit: 100 })
        const goldenById = new Map(goldenSnapshots.map((snap) => [snap.golden_customer_id, snap]))
        const mapped = customerData.map((row) => {
          const item = mapCustomer(row)
          if (item.goldenCustomerId && goldenById.has(item.goldenCustomerId)) {
            item.goldenSnapshot = goldenById.get(item.goldenCustomerId) ?? null
          }
          return item
        })
        setDbCustomers(mapped)
        setCustomerRows(mapped)
        setSourceFailed((prev) => ({ ...prev, crm: false }))
      } else if (key === 'golden') {
        const goldenData = await api.goldenCustomers(token, { limit: 200 })
        setGoldenSnapshots(goldenData)
        setSourceFailed((prev) => ({ ...prev, golden: false }))
      } else if (key === 'campaigns') {
        const campaignData = await api.campaigns(token)
        setCampaigns(campaignData.map(mapCampaign))
      } else if (key === 'reviews') {
        const reviewData = await api.reviews(token)
        setReviewsError('')
        setReviews(reviewData.map(mapReview))
      } else if (key === 'decisions') {
        const decisionData = await api.decisions(token)
        setDecisions(decisionData.map(mapDecision))
      } else if (key === 'monitoring') {
        const monitoring = await api.monitoring(token)
        setMonitoringData(monitoring)
      } else if (key === 'models') {
        const runsData = await api.modelPredictionRuns(token)
        setModelRuns(runsData)
      } else if (key === 'decisionsSummary') {
        const summary = await api.decisionsSummary(token)
        setDecisionSummary(summary)
      } else if (key === 'monitoringMetrics') {
        const metrics = await api.monitoringMetrics(token)
        setMonitoringMetrics(metrics)
      } else if (key === 'forecastSummary') {
        const nextForecast = await api.forecasts(token)
        setForecast(nextForecast)
      }
      setSectionStates((prev) => {
        const next: Record<WorkspaceSectionKey, SectionLoadState> = { ...prev, [key]: { status: 'success' } }
        setApiError(formatWorkspaceBanner(next, attemptedSections))
        return next
      })
    } catch (error: unknown) {
      if (error instanceof ApiError && error.kind === 'cancelled') {
        return
      }
      if (error instanceof ApiError && error.status === 401) {
        expireSession(token)
        return
      }
      const classified = classifySectionError(error)
      setSectionStates((prev) => {
        const next: Record<WorkspaceSectionKey, SectionLoadState> = {
          ...prev,
          [key]: { status: 'error', ...classified },
        }
        setApiError(formatWorkspaceBanner(next, attemptedSections))
        return next
      })
    }
  }

  useEffect(() => {
    if (!token) {
      setAuthLoading(false)
      return
    }
    let mounted = true
    setApiError('')
    void (async () => {
      try {
        let currentUser = user
        if (!currentUser) {
          setAuthLoading(true)
          currentUser = await api.me(token)
          if (!mounted) return
          setUser(currentUser)
        }
        // Unblock the application shell immediately once user identity is verified
        setAuthLoading(false)
        setDataLoading(true)
        await refreshWorkspace(token, currentUser.roles)
      } catch (error) {
        if (!mounted) return
        if (error instanceof ApiError && error.status === 401) {
          storeToken(null)
          setToken(null)
          setUser(null)
        } else {
          setApiError(error instanceof Error ? error.message : 'Gagal memuat data platform.')
        }
      } finally {
        if (mounted) {
          setAuthLoading(false)
          setDataLoading(false)
        }
      }
    })()
    return () => {
      mounted = false
    }
  }, [token])

  useEffect(() => {
    if (!token || !campaigns.some((campaign) => ['queued', 'running'].includes(campaign.executionStatus ?? ''))) return
    const timer = window.setInterval(() => {
      void api
        .campaigns(token)
        .then((rows) => setCampaigns(rows.map(mapCampaign)))
        .catch((error: unknown) => {
          setApiError(error instanceof Error ? error.message : 'Gagal memperbarui status kampanye dari API.')
        })
    }, 2500)
    return () => window.clearInterval(timer)
  }, [token, campaigns])

  async function handleLogin(email: string, password: string) {
    const result = await api.login(email, password)
    setUser(result.user ?? null)
    storeToken(result.access_token)
    setToken(result.access_token)
  }

  function logout() {
    storeToken(null)
    setToken(null)
    setUser(null)
    setCustomerRows([])
    setCampaigns([])
    setReviews([])
    setDecisions([])
    setSelectedCustomer(null)
  }

  async function saveCampaign(
    name: string,
    segment: string,
    channel: SimulatedChannel,
    nbaDecisionId: number | null,
  ) {
    if (!token) return
    try {
      await api.createCampaign(token, {
        name,
        target_segment: segment,
        channel,
        nba_decision_id: nbaDecisionId,
      })
      await refreshWorkspace(token, user?.roles ?? [])
      setBuilderOpen(false)
      setBuilderPresetDecisionId(null)
      setPage('campaigns')
      setNotice(
        `Kampanye "${name}" tersimpan sebagai draf${nbaDecisionId ? ` dari NBA-${nbaDecisionId}` : ''}. Persetujuan manusia tetap diperlukan.`,
      )
    } catch (error) {
      setApiError(error instanceof Error ? error.message : 'Gagal membuat kampanye.')
    }
  }

  async function transitionCampaign(campaignId: number, status: Campaign['status']) {
    if (!token) return
    const campaign = campaigns.find((item) => item.apiId === campaignId)
    if (!campaign) return
    const name = campaign.name
    let successNotice = `Status kampanye "${name}" diperbarui menjadi ${status}.`
    try {
      if (campaign.status === 'Draft' && status === 'Pending approval') await api.submitCampaign(token, campaign.apiId)
      else if (campaign.status === 'Pending approval' && status === 'Approved') await api.approveCampaign(token, campaign.apiId)
      else if (campaign.status === 'Pending approval' && status === 'Rejected')
        await api.rejectCampaign(token, campaign.apiId, 'Ditolak melalui review workflow')
      else if (campaign.status === 'Approved' && status === 'Scheduled') {
        const launched = await api.launchCampaign(token, campaign.apiId)
        successNotice = `Simulasi masuk antrean worker sebagai job #${launched.batch_job_id}.`
      }
      await refreshWorkspace(token, user?.roles ?? [])
      setNotice(successNotice)
    } catch (error) {
      setApiError(error instanceof Error ? error.message : 'Gagal memperbarui status kampanye.')
    }
  }

  async function selectCustomer(customer: Customer) {
    const reqId = ++provenanceRequestRef.current
    setSelectedCustomer(customer)
    setProvenance(null)
    if (!token) return
    if (customer.isGoldenSnapshot && customer.goldenCustomerId) {
      if (!canAccessModels) return
      try {
        const nextProvenance = await api.goldenProvenance(token, customer.goldenCustomerId)
        if (provenanceRequestRef.current === reqId) {
          setProvenance(nextProvenance)
        }
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          expireSession(token)
          return
        }
        if (provenanceRequestRef.current === reqId) {
          setProvenance(null)
          setApiError(error instanceof Error ? error.message : 'Gagal memuat provenance Golden.')
        }
      }
      return
    }
    if (customer.apiId <= 0) return
    try {
      const nextProvenance = await api.customerProvenance(token, customer.apiId)
      if (provenanceRequestRef.current === reqId) {
        setProvenance(nextProvenance)
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        expireSession(token)
        return
      }
      if (provenanceRequestRef.current === reqId) {
        setApiError(error instanceof Error ? error.message : 'Gagal memuat provenance.')
      }
    }
  }

  async function resolveIdentityReview(id: string, approved: boolean) {
    if (!token) return
    const review = reviews.find((item) => item.id === id)
    if (!review) return
    try {
      await api.resolveReview(token, review.apiId, approved, 'Keputusan reviewer pada antrean manual')
      await refreshWorkspace(token, user?.roles ?? [])
      setNotice(`Identitas ${id} ${approved ? 'disetujui' : 'ditolak'}.`)
    } catch (error) {
      setApiError(error instanceof Error ? error.message : 'Gagal menyimpan keputusan review.')
    }
  }

  async function applyHumanOverride(id: string, selected: string, reason: string) {
    if (!token) return
    const decision = decisions.find((item) => item.id === id)
    if (!decision) return
    try {
      await api.overrideDecision(token, decision.apiId, selected, reason)
      await refreshWorkspace(token, user?.roles ?? [])
      setNotice(`Human override ${id} tersimpan dan tercatat di audit.`)
    } catch (error) {
      setApiError(error instanceof Error ? error.message : 'Gagal menyimpan human override.')
    }
  }

  async function createIdentityReview(subject: string, candidates: string[], confidence: number, reason: string) {
    if (!token) return
    try {
      await api.createReview(token, {
        subject_reference: subject,
        candidate_references: candidates,
        confidence,
        reason,
      })
      await refreshWorkspace(token, user?.roles ?? [])
      setNotice('Kasus identity review tersimpan di antrean.')
    } catch (error) {
      setApiError(error instanceof Error ? error.message : 'Gagal membuat kasus identity review.')
    }
  }

  async function evaluateNBA(customerId: number) {
    if (!token) return
    try {
      const result = await api.evaluateDecision(token, customerId)
      await refreshWorkspace(token, user?.roles ?? [])
      const explanation =
        result.selected_action === 'NO_ACTION'
          ? `Evaluasi selesai: Tidak ada tindakan (${result.reason || 'data pelanggan atau skor model belum lengkap'}). Engine ${result.engine_version}.`
          : `Evaluasi selesai: ${result.selected_action} (Engine ${result.engine_version}).`
      setNotice(explanation)
    } catch (error) {
      setApiError(error instanceof Error ? error.message : 'Gagal menjalankan evaluasi rekomendasi.')
    }
  }

  if (authLoading) return <LoadingScreen />
  if (!token || !user) return <LoginScreen onLogin={handleLogin} error={apiError} />

  const canManageCampaigns = user.roles.some((role) => ['admin', 'campaign_manager'].includes(role))
  const canReviewIdentity = user.roles.some((role) => ['admin', 'operator'].includes(role))
  const canCreateNBA = user.roles.some((role) => ['admin', 'analyst'].includes(role))
  const canOverrideNBA = user.roles.some((role) => ['admin', 'campaign_manager'].includes(role))
  const canTrace = user.roles.some((role) => ['admin', 'analyst'].includes(role))
  const canAccessModels = user.roles.some((role) => ['admin', 'analyst'].includes(role))
  // Mirrors api/forecasts.py SOURCE_FORECAST_ROLES (FRD 4.2: LP/RM has no forecast access).
  const canReadForecast = user.roles.some((role) => ['admin', 'analyst', 'campaign_manager'].includes(role))
  const pendingReviewCount = reviews.filter((r) => r.status === 'Pending').length
  const pendingCampaignCount = campaigns.filter((c) => c.status === 'Pending approval').length
  const hasUnreadAlerts = pendingReviewCount > 0 || pendingCampaignCount > 0

  return (
    <div className="app-shell">
      {mobileNavOpen && (
        <button className="mobile-nav-backdrop" aria-label="Tutup navigasi" onClick={() => setMobileNavOpen(false)} />
      )}
      <aside
        className={`sidebar ${sidebarCollapsed ? 'sidebar-collapsed' : ''} ${mobileNavOpen ? 'sidebar-open' : ''}`}
        aria-label="Navigasi aplikasi"
      >
        <div className="sidebar-top">
          <div className="sidebar-head">
            <div className="brand-plate">
              <img src="/brand/vteki-logo-light.png" alt="V-TEKI — IT & Business Consulting" />
            </div>
            <div className="brand-plate-compact">
              <img src="/brand/vteki-logo-light.png" alt="V-TEKI" />
            </div>
            <button
              className="sidebar-collapse"
              aria-label={sidebarCollapsed ? 'Perluas navigasi' : 'Ciutkan navigasi'}
              title={sidebarCollapsed ? 'Perluas navigasi' : 'Ciutkan navigasi'}
              onClick={() => setSidebarCollapsed((collapsed) => !collapsed)}
            >
              <PanelLeftClose size={17} />
            </button>
          </div>

          <div className="workspace-badge">
            <span className="workspace-icon">V</span>
            <span className="workspace-copy">
              <b>Customer Intelligence</b>
              <small>Enterprise AI Platform</small>
            </span>
          </div>

          <div className="persona-box">
            <div className="persona-label">ROLE AKTIF DARI SERVER</div>
            <div className="role-list">
              {user.roles.map((role) => (
                <span className="role-chip" key={role}>
                  {role}
                </span>
              ))}
            </div>
          </div>
        </div>

        <div className="sidebar-scroll">
          <div className="nav-label">NAVIGASI UTAMA</div>
          <nav className="main-nav" aria-label="Main navigation">
            <NavItem active={page === 'dashboard'} icon={<LayoutDashboard size={18} />} label="Ringkasan" onClick={() => setPage('dashboard')} />
            <NavItem
              active={page === 'customers'}
              icon={<UsersRound size={18} />}
              label="Customer 360"
              onClick={() => setPage('customers')}
              count={customerRows.length ? `${customerRows.length}` : undefined}
            />
            <NavItem
              active={page === 'campaigns'}
              icon={<Send size={18} />}
              label="Kampanye & Persetujuan"
              onClick={() => setPage('campaigns')}
              count={pendingCampaignCount ? `${pendingCampaignCount}` : undefined}
            />
            <NavItem
              active={page === 'reviews'}
              icon={<ClipboardCheck size={18} />}
              label="Cek Kecocokan Identitas"
              onClick={() => setPage('reviews')}
              count={pendingReviewCount ? `${pendingReviewCount}` : undefined}
            />
            <NavItem
              active={page === 'decisions'}
              icon={<Sparkles size={18} />}
              label="Rekomendasi Tindakan Berikutnya"
              onClick={() => setPage('decisions')}
            />
            <NavItem
              active={page === 'monitoring'}
              icon={<ChartNoAxesCombined size={18} />}
              label="Pemantauan & Riwayat Aktivitas"
              onClick={() => setPage('monitoring')}
            />
            {canAccessModels && (
              <NavItem active={page === 'models'} icon={<Sliders size={18} />} label="Tinjau Hasil Model" onClick={() => setPage('models')} />
            )}
          </nav>

          <div className="nav-label">GOVERNANCE &amp; NFR</div>
          <nav className="main-nav" aria-label="Governance">
            <NavItem
              active={page === 'governance' && governanceTab === 'rbac'}
              icon={<ShieldCheck size={18} />}
              label="Akses & Riwayat"
              onClick={() => openGovernance('rbac')}
            />
            <NavItem
              active={page === 'governance' && governanceTab === 'schema'}
              icon={<Database size={18} />}
              label="Struktur Data"
              onClick={() => openGovernance('schema')}
            />
            <NavItem
              active={page === 'governance' && governanceTab === 'security'}
              icon={<Lock size={18} />}
              label="Keamanan Sistem"
              onClick={() => openGovernance('security')}
            />
          </nav>
        </div>

        <div className="sidebar-bottom">
          <button className="plain-nav" onClick={logout}>
            <LogOut size={17} /> <span>Keluar</span>
          </button>
          <div className="profile-row">
            <div className="avatar avatar-dark">{user.email.slice(0, 2).toUpperCase()}</div>
            <div className="profile-copy">
              <b>{user.email}</b>
              <small>{user.roles.join(', ')}</small>
            </div>
          </div>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div className="breadcrumb">
            <button
              className="mobile-menu-button icon-button"
              aria-label="Buka navigasi"
              aria-expanded={mobileNavOpen}
              onClick={() => setMobileNavOpen(true)}
            >
              <Menu size={19} />
            </button>
            <span>Workspace</span>
            <span aria-hidden="true">/</span>
            <b>{page === 'governance' ? (governanceTab === 'schema' ? 'Struktur Data' : governanceTab === 'security' ? 'Keamanan Sistem' : 'Akses & Riwayat') : pageTitle(page)}</b>
          </div>

          <div className="top-actions">
            <form
              className="topbar-search"
              onSubmit={(event) => {
                event.preventDefault()
                setPage('customers')
              }}
            >
              <Search size={15} />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Cari pelanggan…"
                aria-label="Cari pelanggan"
              />
            </form>
            <button className="icon-button" aria-label="Buka pemantauan" onClick={() => setPage('monitoring')}>
              <Bell size={18} />
              {hasUnreadAlerts && <span className="notif-dot" aria-hidden="true" />}
            </button>
            <div className="user-chip-topbar" title={`${user.email} (${user.roles.join(', ')})`}>
              <div className="avatar avatar-accent">{user.email.slice(0, 2).toUpperCase()}</div>
              <span>{user.roles[0] ?? 'user'}</span>
            </div>
          </div>
        </header>

        {apiError && (
          <div className="api-alert" role="alert">
            <div className="api-alert-content">
              <span>{apiError}</span>
              {attemptedSections.some(
                (key) =>
                  sectionStates[key].status === 'error' &&
                  sectionStates[key].errorKind !== 'permission' &&
                  sectionStates[key].errorKind !== 'auth',
              ) && (
                <div className="api-alert-actions">
                  {attemptedSections
                    .filter(
                      (key) =>
                        (sectionStates[key].status === 'error' &&
                          sectionStates[key].errorKind !== 'permission' &&
                          sectionStates[key].errorKind !== 'auth') ||
                        sectionStates[key].status === 'loading',
                    )
                    .map((key) => {
                      const isRetrying = sectionStates[key].status === 'loading'
                      return (
                        <button
                          key={key}
                          type="button"
                          className="api-alert-retry"
                          disabled={isRetrying}
                          onClick={() => void retryWorkspaceSection(key)}
                        >
                          {isRetrying
                            ? `Memuat ${WORKSPACE_SECTION_LABELS[key]}…`
                            : WORKSPACE_RETRY_LABELS[key]}
                        </button>
                      )
                    })}
                </div>
              )}
            </div>
            <button type="button" onClick={() => setApiError('')} aria-label="Tutup pesan">
              <X size={15} />
            </button>
          </div>
        )}
        {dataLoading && <div className="sync-note">Sinkronisasi data dari API…</div>}

        <main className="page-content" key={page}>
          {page === 'dashboard' && (
            <Dashboard
              campaigns={campaigns}
              customers={customerRows}
              goldenSnapshots={goldenSnapshots}
              sourceFailed={sourceFailed}
              modelRuns={modelRuns}
              reviews={reviews}
              decisions={decisions}
              monitoring={monitoringData}
              decisionSummary={decisionSummary}
              forecast={forecast}
              sessionToken={token ?? ''}
              canReadForecast={canReadForecast}
              onSessionExpired={expireSession}
              canManageCampaigns={canManageCampaigns}
              canReadReviews={canReviewIdentity}
              canAccessModels={canAccessModels}
              onOpenCustomers={() => {
                setPreferredCustomerSource('database')
                setPage('customers')
              }}
              onOpenGoldenCustomers={() => {
                setPreferredCustomerSource('golden')
                if (goldenSnapshots[0]) {
                  void selectCustomer(mapGoldenSnapshotToCustomer(goldenSnapshots[0], 0))
                }
                setPage('customers')
              }}
              onSelectCustomer={(customer) => {
                void selectCustomer(customer)
                setPage('customers')
              }}
              onNewCampaign={() => {
                setBuilderPresetDecisionId(null)
                setBuilderOpen(true)
              }}
              onNavigate={(p) => setPage(p)}
            />
          )}
          {page === 'customers' && (
            <>
              <CustomerPage
                token={token}
                customers={customerRows}
                goldenSnapshots={goldenSnapshots}
                crmFailed={sourceFailed.crm}
                initialSource={preferredCustomerSource}
                selected={selectedCustomer}
                provenance={provenance}
                onSelect={selectCustomer}
                search={search}
                onSearch={setSearch}
                onSessionExpired={() => expireSession(token)}
              />
              <GoldenSnapshotsPanel token={token} canReview={canAccessModels} />
              {canAccessModels && <IngestionBatchStatusPanel token={token} />}
            </>
          )}
          {page === 'campaigns' && (
            <CampaignPage
              token={token}
              currentUserId={user.id}
              onNudgeSaved={() => {
                void refreshWorkspace(token, user.roles)
                setNotice('Draf nudge tersimpan sebagai versi pesan baru. Persetujuan pengguna lain tetap diperlukan.')
              }}
              onVersionsChanged={() => void refreshWorkspace(token, user.roles)}
              campaigns={campaigns}
              canManage={canManageCampaigns}
              canPreviewAudience={canAccessModels}
              canReadResults={canReadForecast}
              onNew={() => {
                setBuilderPresetDecisionId(null)
                setBuilderOpen(true)
              }}
              onTransition={transitionCampaign}
            />
          )}
          {page === 'reviews' && (
            <IdentityReviewPage
              reviews={reviews}
              onResolve={resolveIdentityReview}
              onCreate={createIdentityReview}
              canResolve={canReviewIdentity}
              userRoles={user.roles}
              loading={dataLoading}
              error={reviewsError}
              onRetry={() => token && void refreshWorkspace(token, user.roles)}
            />
          )}
          {page === 'decisions' && (
            <DecisionPage
              decisions={decisions}
              summary={decisionSummary}
              onOverride={applyHumanOverride}
              customers={dbCustomers}
              onEvaluate={evaluateNBA}
              onCreateCampaignFromDecision={(decisionId) => {
                setBuilderPresetDecisionId(decisionId)
                setBuilderOpen(true)
              }}
              canCreate={canCreateNBA}
              canOverride={canOverrideNBA}
              canManageCampaigns={canManageCampaigns}
            />
          )}
          {page === 'monitoring' && (
            <MonitoringPage
              token={token ?? ''}
              data={monitoringData}
              canTrace={canTrace}
              metrics={monitoringMetrics}
              forecast={forecast}
            />
          )}
          {page === 'governance' && (
            <GovernancePage token={token} user={user} activeTab={governanceTab} onTabChange={setGovernanceTab} />
          )}
          {page === 'models' &&
            (canAccessModels ? (
              <ModelPredictionReviewPage
                token={token}
                userId={user.id}
                canLinkIdentity={user.roles.includes('admin')}
                canDecideUsage={user.roles.includes('admin')}
              />
            ) : (
              <section className="panel access-state">
                <ShieldCheck size={24} />
                <h2>Akses terbatas</h2>
                <p>Review model tersedia untuk pengguna dengan peran admin atau analyst.</p>
              </section>
            ))}
        </main>
      </div>

      {builderOpen && (
        <CampaignBuilder
          customers={customerRows}
          decisions={decisions}
          presetDecisionId={builderPresetDecisionId}
          onClose={() => {
            setBuilderOpen(false)
            setBuilderPresetDecisionId(null)
          }}
          onSave={saveCampaign}
        />
      )}

      {notice && (
        <div className="sync-note model-page-alert" role="status">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <Check size={16} />
            {notice}
          </span>
          <button aria-label="Dismiss" onClick={() => setNotice('')} style={{ border: 0, background: 'transparent', cursor: 'pointer' }}>
            <X size={15} />
          </button>
        </div>
      )}
    </div>
  )
}

function formatShortIndonesianDateTime(value: unknown): string {
  if (typeof value !== 'string' || !value.trim()) return ''
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return new Intl.DateTimeFormat('id-ID', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(parsed)
}

const CAMPAIGN_STATUS_LABELS: Record<Campaign['status'], string> = {
  Scheduled: 'Terjadwal',
  Running: 'Berjalan',
  'Pending approval': 'Menunggu persetujuan',
  Draft: 'Draf',
  Approved: 'Disetujui',
  Rejected: 'Ditolak',
  Completed: 'Selesai',
  Failed: 'Gagal',
  Unknown: 'Tidak diketahui',
}

function pageTitle(page: Page) {
  return {
    dashboard: 'Ringkasan operasional',
    customers: 'Profil Pelanggan 360',
    campaigns: 'Studio Kampanye & Persetujuan',
    reviews: 'Cek Kecocokan Identitas',
    decisions: 'Rekomendasi Tindakan Berikutnya',
    monitoring: 'Pemantauan & Riwayat Aktivitas',
    governance: 'Akses & Riwayat',
    models: 'Tinjau Hasil Model',
  }[page]
}

function explainPredictionReason(reason: Record<string, unknown>): string {
  const code = typeof reason.code === 'string' ? reason.code : 'Kode alasan'
  const direction =
    reason.direction === 'INCREASES_RISK'
      ? 'menaikkan risiko dalam perhitungan'
      : reason.direction === 'DECREASES_RISK'
        ? 'menurunkan risiko dalam perhitungan'
        : 'arah pengaruhnya belum tersedia'
  const contribution = reason.log_odds_contribution
  if (typeof contribution !== 'number' || !Number.isFinite(contribution)) return `${code}: ${direction}.`
  const formatted = `${contribution > 0 ? '+' : ''}${contribution.toFixed(3)}`
  return `${code} ${direction} (kontribusi log-odds ${formatted}).`
}

type ReasonDisplayPayload = {
  reasons: Array<{
    code?: string
    text?: string
    direction?: string | null
    source?: string
    fill_stage?: string
  }>
  reasons_below_minimum?: boolean
  below_minimum_text?: string | null
}

function readReasonDisplay(sourceRecord: Record<string, unknown>): ReasonDisplayPayload | null {
  const raw = sourceRecord.reason_display
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const candidate = raw as Record<string, unknown>
  if (!Array.isArray(candidate.reasons)) return null
  return {
    reasons: candidate.reasons.filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === 'object'),
    reasons_below_minimum: Boolean(candidate.reasons_below_minimum),
    below_minimum_text: typeof candidate.below_minimum_text === 'string' ? candidate.below_minimum_text : null,
  }
}

function reasonStageLabel(stage?: string, source?: string): string | null {
  if (source === 'BUSINESS_RULE' || stage === 'CONTEXT') return 'Konteks bisnis'
  if (stage === 'WEAK') return 'Pengaruh kecil'
  if (stage === 'DETAIL') return 'Rincian jendela'
  return null
}

function NavItem({
  active,
  icon,
  label,
  count,
  onClick,
}: {
  active: boolean
  icon: React.ReactNode
  label: string
  count?: string
  onClick: () => void
}) {
  return (
    <button
      className={`nav-item ${active ? 'active' : ''}`}
      onClick={onClick}
      title={label}
      aria-current={active ? 'page' : undefined}
    >
      {icon}
      <span>{label}</span>
      {count && <small title={`${count} data aktual`}>{count}</small>}
    </button>
  )
}

function PageHeading({
  eyebrow,
  title,
  subtitle,
  action,
  badge,
}: {
  eyebrow: string
  title: string
  subtitle: string
  action?: React.ReactNode
  badge?: React.ReactNode
}) {
  return (
    <div className="page-heading">
      <div>
        <span className="eyebrow">{eyebrow}</span>
        {badge}
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      {action && <div className="heading-action">{action}</div>}
    </div>
  )
}

function Dashboard({
  campaigns,
  customers: customerRows,
  goldenSnapshots,
  sourceFailed,
  modelRuns,
  reviews,
  decisions,
  monitoring,
  decisionSummary,
  forecast,
  sessionToken,
  canReadForecast,
  onSessionExpired,
  canManageCampaigns,
  canReadReviews,
  canAccessModels,
  onOpenCustomers,
  onOpenGoldenCustomers,
  onSelectCustomer,
  onNewCampaign,
  onNavigate,
}: {
  campaigns: Campaign[]
  customers: Customer[]
  goldenSnapshots: ApiGoldenCustomer[]
  sourceFailed: { crm: boolean; golden: boolean }
  modelRuns: ApiModelPredictionRun[]
  reviews: IdentityReview[]
  decisions: Decision[]
  monitoring: {
    drift: Array<Record<string, unknown>>
    campaign_measurements: Array<Record<string, unknown>>
    audit: Array<Record<string, unknown>>
    pipeline_runs: Array<Record<string, unknown>>
  }
  decisionSummary: ApiDecisionsSummary | null
  forecast: ApiForecast | null
  sessionToken: string
  canReadForecast: boolean
  onSessionExpired: (forToken: string) => void
  canManageCampaigns: boolean
  canReadReviews: boolean
  canAccessModels: boolean
  onOpenCustomers: () => void
  onOpenGoldenCustomers: () => void
  onSelectCustomer: (customer: Customer) => void
  onNewCampaign: () => void
  onNavigate: (p: Page) => void
}) {
  const measurements = monitoring.campaign_measurements
  const driftMetrics = monitoring.drift
  const pipelineRun = monitoring.pipeline_runs[0]
  const driftValue = driftMetrics.length ? Math.max(...driftMetrics.map((item) => Number(item.value ?? 0))) : null
  const pipelineLabel = pipelineRun ? String(pipelineRun.status) : 'Belum pernah'
  const pendingReviews = reviews.filter((r) => r.status === 'Pending')
  const pendingCampaigns = campaigns.filter((c) => ['Draft', 'Pending approval', 'Approved'].includes(c.status))
  const noActionDecisions = decisions.filter((d) => (d.selected || d.recommendation) === 'NO_ACTION').length
  const actionableDecisions = decisions.length - noActionDecisions

  const goldenCount = goldenSnapshots.length
  const totalTransactions = goldenSnapshots.reduce((sum, s) => sum + (s.transaction_count ?? 0), 0)
  // Missing revenue makes the total unknown; it is never summed as 0.
  const totalRetainedRevenue = goldenSnapshots.some((s) => typeof s.retained_revenue !== 'number')
    ? null
    : goldenSnapshots.reduce((sum, s) => sum + (s.retained_revenue as number), 0)
  const goldenCountLabel = sourceFailed.golden ? 'tidak diketahui' : goldenCount.toLocaleString('id-ID')
  const totalVisits = goldenSnapshots.reduce((sum, s) => sum + (s.visit_count ?? 0), 0)
  const totalRenewals = goldenSnapshots.reduce((sum, s) => sum + (s.renewal_count ?? 0), 0)
  const primarySnapshot = goldenSnapshots[0] ?? null
  const statusCounts = goldenSnapshots.reduce<Record<string, number>>((acc, s) => {
    const key = s.identity_status || 'Belum tersedia'
    acc[key] = (acc[key] ?? 0) + 1
    return acc
  }, {})
  const lifecycleCounts = Object.entries(
    goldenSnapshots.reduce<Record<string, number>>((acc, s) => {
      const key = s.lifecycle || 'Belum tersedia'
      acc[key] = (acc[key] ?? 0) + 1
      return acc
    }, {}),
  ).sort((a, b) => b[1] - a[1])
  const rfmCounts = Object.entries(
    goldenSnapshots.reduce<Record<string, number>>((acc, s) => {
      const key = s.rfm_code || 'Belum tersedia'
      acc[key] = (acc[key] ?? 0) + 1
      return acc
    }, {}),
  ).sort((a, b) => b[1] - a[1])

  return (
    <>
      <section className="dashboard-hero">
        <div className="dashboard-hero-copy">
          <span className="eyebrow">V-TEKI · CUSTOMER INTELLIGENCE</span>
          {(decisionSummary?.is_simulated || decisionSummary?.score_overview?.is_simulated) && <SimulatedBadge />}
          <h1>Kenali pelanggan. Ambil langkah berikutnya.</h1>
          <p>
            Ringkasan operasional pelanggan, evaluasi Next-Best-Action, persetujuan kampanye, dan tata kelola model dalam satu platform teraudit.
          </p>
          <p className="muted">Skenario kampanye pada proyeksi: {forecastStatusLabel(forecast)}</p>
        </div>
        <div className="heading-action">
          <button className="button button-secondary" onClick={() => onNavigate('monitoring')}>
            <FileSearch size={15} /> Lihat riwayat aktivitas
          </button>
          {canManageCampaigns && (
            <button className="button button-primary" onClick={onNewCampaign}>
              <Plus size={16} /> Buat Kampanye
            </button>
          )}
        </div>
      </section>
      <SourceRevenueForecastPanel token={sessionToken} canRead={canReadForecast} onSessionExpired={onSessionExpired} />
      <ForecastRunsPanel token={sessionToken} canRun={canReadForecast} />

      <section className="metric-grid" aria-label="Ringkasan data">
        <Metric
          label="Pelanggan CRM"
          value={sourceFailed.crm ? 'tidak diketahui' : customerRows.length.toLocaleString('id-ID')}
          change="core.customers"
          detail="Data pelanggan aplikasi"
          icon={<UsersRound size={16} />}
        />
        <Metric
          label="Pelanggan Golden"
          value={goldenCountLabel}
          change={
            sourceFailed.golden
              ? 'Gagal dimuat'
              : goldenCount > 0
                ? Object.entries(statusCounts).map(([st, cnt]) => `${cnt} ${st}`).join(' · ')
                : 'Belum dipublish'
          }
          detail="Snapshot schema-v2"
          icon={<GitBranch size={16} />}
        />
        <Metric
          label="Keputusan NBA"
          value={`${decisions.length}`}
          change={`${actionableDecisions} aksi · ${noActionDecisions} NO_ACTION`}
          detail="Riwayat evaluasi NBA"
          icon={<Sparkles size={16} />}
        />
        <Metric
          label="Kampanye &amp; Tinjauan"
          value={`${campaigns.length} kampanye`}
          change={canReadReviews ? `${pendingReviews.length} tinjauan aktif` : 'Tinjauan terbatas'}
          detail={`Pipeline: ${pipelineLabel}`}
          icon={<Clock3 size={16} />}
        />
      </section>

      <article className="panel golden-dashboard-panel" aria-label="Ringkasan Golden Snapshot">
        <div className="panel-heading">
          <div>
            <span className="panel-kicker">GOLDEN SNAPSHOT · HASIL INGEST SCHEMA-V2</span>
            <h2>Ringkasan Pelanggan Terpadu ({goldenCountLabel})</h2>
          </div>
          <button className="button button-secondary" onClick={onOpenGoldenCustomers}>
            Buka Golden 360 <ArrowRight size={14} />
          </button>
        </div>

        {goldenCount > 0 && primarySnapshot ? (
          <>
            <div className="provenance-strip" role="status">
              <GeneratorDatasetBadge />
              <span className="provenance-pill provenance-pill-provisional">
                Status: {Object.entries(statusCounts).map(([st, cnt]) => `${st} (${cnt})`).join(' · ')}
              </span>
              <span className="provenance-pill" title={primarySnapshot.source_batch_id}>
                Batch: <code>{primarySnapshot.source_batch_id.slice(0, 12)}…</code>
              </span>
              <span className="provenance-pill">
                Registry: <code>{primarySnapshot.identity_registry_version}</code>
              </span>
              <span className="provenance-pill">
                Rule: <code>{primarySnapshot.rule_version}</code>
              </span>
              <span className="provenance-pill">
                Cutoff: {formatCustomerDate(primarySnapshot.cutoff_at, 'date')}
              </span>
              <span className="provenance-pill">
                Cakupan baca API: {goldenCount.toLocaleString('id-ID')} snapshot (maks. 200/query, bukan total DB)
              </span>
            </div>

            <div className="golden-kpi-grid">
              <div className="golden-kpi-card">
                <small>Pelanggan Golden</small>
                <b>{goldenCount.toLocaleString('id-ID')}</b>
                <span>Snapshot aktif per Golden ID</span>
              </div>
              <div className="golden-kpi-card">
                <small>Total transaksi</small>
                <b>{totalTransactions.toLocaleString('id-ID')}</b>
                <span>Kunjungan: {totalVisits.toLocaleString('id-ID')} · Renewal: {totalRenewals.toLocaleString('id-ID')}</span>
              </div>
              <div className="golden-kpi-card">
                <small>Pendapatan teramati (bukan CLV)</small>
                <b>{totalRetainedRevenue === null ? 'tidak diketahui' : formatIdr(totalRetainedRevenue)}</b>
                <span>Akumulasi snapshot cutoff</span>
              </div>
              <div className="golden-kpi-card">
                <small>Nilai pelanggan (CLV) &amp; Churn</small>
                <b className="profile-stat-muted">{clvChurnLabels(decisionSummary).clv}</b>
                <span>{clvChurnLabels(decisionSummary).churn}</span>
                <span>{CLV_SCOPE_NOTE}</span>
              </div>
            </div>

            <div className="golden-dist-grid">
              <div>
                <div className="profile-section-title">DISTRIBUSI LIFECYCLE</div>
                <div className="insight-list">
                  {lifecycleCounts.slice(0, 6).map(([label, count]) => {
                    const pct = Math.round((count / goldenCount) * 100)
                    return (
                      <div className="bar-stat-row" key={`lc-${label}`}>
                        <div className="bar-stat-head">
                          <b>{label}</b>
                          <span>{count.toLocaleString('id-ID')} ({pct}%)</span>
                        </div>
                        <div className="progress-track">
                          <div className="progress-fill" style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
              <div>
                <div className="profile-section-title">TOP KODE RFM</div>
                <div className="insight-list">
                  {rfmCounts.slice(0, 6).map(([code, count]) => {
                    const pct = Math.round((count / goldenCount) * 100)
                    return (
                      <div className="bar-stat-row" key={`rfm-${code}`}>
                        <div className="bar-stat-head">
                          <b>RFM {code}</b>
                          <span>{count.toLocaleString('id-ID')} ({pct}%)</span>
                        </div>
                        <div className="progress-track">
                          <div className="progress-fill" style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            </div>
          </>
        ) : sourceFailed.golden ? (
          <div className="empty-state">Golden snapshot gagal dimuat dari API; jumlah tidak diketahui.</div>
        ) : (
          <div className="empty-state">
            Belum ada Golden snapshot hasil ingest schema-v2 di database aplikasi (0 snapshot). Data ringkasan, transaksi, retained revenue, lifecycle, dan RFM akan tampil otomatis setelah paket schema-v2 dipublish melalui jalur ingest resmi.
          </div>
        )}
      </article>

      <section className="insight-grid">
        <article className="panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">HASIL KAMPANYE</span>
              <h2>Hasil tercatat ({measurements.length})</h2>
            </div>
          </div>
          {measurements.length ? (
            <div className="insight-list">
              {measurements.slice(0, 5).map((item, index) => (
                <div className="bar-stat-row" key={`${item.campaign_id}-${index}`}>
                  <div className="bar-stat-head">
                    <b>
                      Kampanye #{String(item.campaign_id)} · {String(item.metric ?? 'Metrik')}
                    </b>
                    <span>{item.source_mode === 'simulated' ? 'Simulasi' : 'API'}</span>
                  </div>
                  <small style={{ color: 'var(--text-secondary)' }}>
                    Teramati: <b>{formatMeasurementValue(item.observed, item.measurement_status ?? item.status)}</b> · Inkremental:{' '}
                    <b>{formatMeasurementValue(item.incremental, item.measurement_status ?? item.status)}</b>
                  </small>
                  <AttributionStatusNote status={item.measurement_status ?? item.status} />
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-state">
              Belum ada hasil kampanye untuk ditampilkan. Hasil muncul setelah simulasi kampanye selesai.
            </div>
          )}
        </article>

        <article className="panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">KUALITAS MODEL</span>
              <h2>Pergeseran data {driftValue !== null ? `(Maks PSI ${driftValue.toFixed(2)})` : ''}</h2>
            </div>
            <button className="button button-secondary" onClick={() => onNavigate('monitoring')}>
              Lihat detail <ArrowRight size={14} />
            </button>
          </div>
          {driftMetrics.length ? (
            <div className="insight-list">
              {driftMetrics.slice(0, 4).map((item, index) => {
                const val = Number(item.value ?? 0)
                const threshold = Number(item.threshold ?? 0.25) || 0.25
                const pct = Math.min(100, Math.round((val / threshold) * 100))
                return (
                  <div className="bar-stat-row" key={`${item.model}-${index}`}>
                    <div className="bar-stat-head">
                      <b>{String(item.model ?? 'model')}</b>
                      <span>
                        PSI {val.toFixed(2)} / {threshold.toFixed(2)} ({String(item.status ?? '—')})
                      </span>
                    </div>
                    <div className="progress-track">
                      <div className={`progress-fill ${val >= threshold ? 'warning' : ''}`} style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                )
              })}
            </div>
          ) : (
            <div className="empty-state">Belum ada data pergeseran akurasi model. Data muncul setelah model dipakai.</div>
          )}
        </article>
      </section>

      <section className="bottom-grid">
        <article className="panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">CEK KECOCOKAN IDENTITAS</span>
              <h2>Menunggu pemeriksaan</h2>
            </div>
            <button className="button button-secondary" onClick={() => onNavigate('reviews')}>
              Lihat detail <ArrowRight size={14} />
            </button>
          </div>
          <div className="mini-list">
            {pendingReviews.slice(0, 4).map((r) => (
              <button className="mini-item-btn" key={r.id} onClick={() => onNavigate('reviews')}>
                <div>
                  <b>
                    {r.id}: {r.subject}
                  </b>
                  <small>{r.reason}</small>
                </div>
                <span className={`status-badge status-${r.status.toLowerCase()}`}>
                  <i />
                  {r.status === 'Pending' ? 'Menunggu' : r.status === 'Approved' ? 'Disetujui' : 'Ditolak'}
                </span>
              </button>
            ))}
            {!pendingReviews.length && (
              <div className="empty-state">
                {canReadReviews
                  ? 'Tidak ada kecocokan yang perlu dicek saat ini.'
                  : 'Antrean ini hanya bisa dibuka admin atau operator.'}
              </div>
            )}
          </div>
        </article>

        <article className="panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">KAMPANYE</span>
              <h2>Menunggu persetujuan</h2>
            </div>
            <button className="button button-secondary" onClick={() => onNavigate('campaigns')}>
              Buka Studio Kampanye <ArrowRight size={14} />
            </button>
          </div>
          <div className="mini-list">
            {pendingCampaigns.slice(0, 4).map((campaign) => (
              <button className="mini-item-btn" key={campaign.apiId} onClick={() => onNavigate('campaigns')}>
                <div>
                  <b>{campaign.name}</b>
                  <small>{campaign.segment}</small>
                </div>
                <StatusBadge status={campaign.status} />
              </button>
            ))}
            {!pendingCampaigns.length && <div className="empty-state">Belum ada kampanye yang menunggu persetujuan.</div>}
          </div>
        </article>
      </section>

      <article className="panel" style={{ marginBottom: 16 }} aria-label="Ringkasan Model &amp; Status Approval">
        <div className="panel-heading">
          <div>
            <span className="panel-kicker">MODEL &amp; TATA KELOLA</span>
            <h2>
              Ringkasan Model &amp; Status Approval (
              {canAccessModels
                ? modelRuns.filter((r) => !r.model_version.toUpperCase().startsWith('SINTETIS')).length
                : 'Terbatas'}
              )
            </h2>
          </div>
          {canAccessModels && (
            <button className="button button-secondary" onClick={() => onNavigate('models')}>
              Tinjau Hasil Model <ArrowRight size={14} />
            </button>
          )}
        </div>
        {!canAccessModels ? (
          <div className="empty-state">Ringkasan model hanya dapat diakses oleh peran admin atau analyst.</div>
        ) : modelRuns.filter((r) => !r.model_version.toUpperCase().startsWith('SINTETIS')).length > 0 ? (
          <div className="insight-list">
            {modelRuns
              .filter((r) => !r.model_version.toUpperCase().startsWith('SINTETIS'))
              .slice(0, 4)
              .map((run) => (
                <div className="bar-stat-row" key={`model-run-${run.id}`}>
                  <div className="bar-stat-head">
                    <b>
                      {run.model_version} · {run.prediction_type}
                    </b>
                    <span>
                      {run.serving_ready === true && run.usage_approved === true
                        ? 'Disetujui & siap serving'
                        : 'Model belum siap / belum disetujui'}
                    </span>
                  </div>
                  <small style={{ color: 'var(--text-secondary)' }}>
                    Baris: {run.record_count.toLocaleString('id-ID')} · Review: <b>{run.review_status}</b> · Izin pakai:{' '}
                    <b>{run.usage_approved === true ? 'Disetujui' : 'Belum disetujui'}</b>
                  </small>
                </div>
              ))}
          </div>
        ) : (
          <div className="empty-state">
            Model belum siap: belum ada prediction run model produksi yang valid dan disetujui (run sintetis/demo tidak ditampilkan di ringkasan produksi).
          </div>
        )}
      </article>

      <article className="panel">
        <div className="panel-heading">
          <div>
            <span className="panel-kicker">PROFIL PELANGGAN 360</span>
            <h2>Pelanggan terbaru</h2>
          </div>
          <button className="button button-secondary" onClick={onOpenCustomers}>
            Buka semua pelanggan <ArrowRight size={14} />
          </button>
        </div>
        {customerRows.length ? (
          <CustomerTable rows={customerRows.slice(0, 5)} onSelect={onSelectCustomer} />
        ) : (
          <div className="empty-state">Belum ada data pelanggan di sistem.</div>
        )}
      </article>

      <p className="data-note">
        <ShieldCheck size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />
        Kampanye hanya uji coba. Semua aktivitas tercatat di riwayat.
      </p>
    </>
  )
}

function Metric({
  label,
  value,
  change,
  detail,
  icon,
}: {
  label: string
  value: string
  change: string
  detail: string
  icon: React.ReactNode
}) {
  return (
    <article className="metric">
      <div className="metric-top">
        <span>{label}</span>
        <i>{icon}</i>
      </div>
      <strong>{value}</strong>
      <div className="metric-foot">
        <b>{change}</b>
        <span>{detail}</span>
      </div>
    </article>
  )
}

function CustomerPage({
  token,
  customers: initialRows,
  goldenSnapshots,
  initialSource = 'golden',
  selected,
  provenance,
  onSelect,
  search,
  onSearch,
  onSessionExpired,
  crmFailed = false,
}: {
  token: string
  customers: Customer[]
  goldenSnapshots: ApiGoldenCustomer[]
  crmFailed?: boolean
  initialSource?: CustomerSource
  selected: Customer | null
  provenance: Record<string, unknown> | null
  onSelect: (customer: Customer) => void
  search: string
  onSearch: (value: string) => void
  onSessionExpired: () => void
}) {
  const [dataSource, setDataSource] = useState<CustomerSource>(initialSource)
  const [segmentFilter, setSegmentFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const [appliedSearch, setAppliedSearch] = useState(search.trim())
  const [rows, setRows] = useState<Customer[]>(initialRows)
  // Golden counts come only from /customers/golden/summary; null means unknown, never 0.
  const [goldenSummary, setGoldenSummary] = useState<ApiGoldenSummary | null>(null)
  const [summaryState, setSummaryState] = useState<'loading' | 'ready' | 'failed'>('loading')
  const [serverTotal, setServerTotal] = useState<number | null>(null)
  const [searchLoading, setSearchLoading] = useState(false)
  const [searchError, setSearchError] = useState('')
  const [exporting, setExporting] = useState(false)
  const [exportNotice, setExportNotice] = useState('')
  const [exportError, setExportError] = useState('')
  const [pageIndex, setPageIndex] = useState(0)
  const [refreshTick, setRefreshTick] = useState(0)
  const pageSize = 10
  const usingGoldenCatalog = dataSource === 'golden'
  // Server pagination with the real total; search/lifecycle filters fall back to the
  // bounded pinned-batch list because /page has no text or lifecycle filter.
  const serverPaged = usingGoldenCatalog && !appliedSearch && segmentFilter === 'all'

  useEffect(() => {
    setDataSource(initialSource)
    setPageIndex(0)
  }, [initialSource])

  useEffect(() => {
    let active = true
    setSummaryState('loading')
    api
      .goldenSummary(token, { identity_status: statusFilter })
      .then((summary) => {
        if (!active) return
        setGoldenSummary(summary)
        setSummaryState('ready')
      })
      .catch((failure: unknown) => {
        if (!active) return
        if (failure instanceof ApiError && failure.status === 401) onSessionExpired()
        setGoldenSummary(null)
        setSummaryState('failed')
      })
    return () => {
      active = false
    }
  }, [token, statusFilter, refreshTick])

  useEffect(() => {
    const trimmed = search.trim()
    if (trimmed === appliedSearch) return
    const timer = window.setTimeout(() => {
      setAppliedSearch(trimmed)
      setPageIndex(0)
    }, 250)
    return () => window.clearTimeout(timer)
  }, [search, appliedSearch])

  useEffect(() => {
    const failWith = (failure: unknown, fallback: string) => {
      if (failure instanceof ApiError && failure.status === 401) {
        onSessionExpired()
        return
      }
      setRows([])
      setServerTotal(null)
      setSearchError(failure instanceof Error ? failure.message : fallback)
    }

    if (serverPaged) {
      let active = true
      setSearchLoading(true)
      setSearchError('')
      api
        .goldenPage(token, { limit: pageSize, offset: pageIndex * pageSize, identity_status: statusFilter })
        .then((page) => {
          if (!active) return
          setServerTotal(page.total)
          setRows(page.items.map((snapshot, index) => mapGoldenSnapshotToCustomer(snapshot, page.offset + index)))
        })
        .catch((failure: unknown) => {
          if (active) failWith(failure, 'Gagal memuat halaman Golden Customer dari API.')
        })
        .finally(() => {
          if (active) setSearchLoading(false)
        })
      return () => {
        active = false
      }
    }

    setServerTotal(null)
    if (usingGoldenCatalog) {
      let active = true
      const applyGoldenFilter = (snaps: ApiGoldenCustomer[]) => {
        const q = appliedSearch.toLowerCase()
        const filtered = snaps.filter((s) => {
          if (segmentFilter !== 'all' && (s.lifecycle || 'Belum tersedia') !== segmentFilter) return false
          if (!q) return true
          return (
            s.golden_customer_id.toLowerCase().includes(q) ||
            (s.crm_customer_name ?? '').toLowerCase().includes(q) ||
            (s.crm_customer_code ?? '').toLowerCase().includes(q) ||
            (s.lifecycle ?? '').toLowerCase().includes(q) ||
            (s.rfm_code ?? '').toLowerCase().includes(q) ||
            s.source_batch_id.toLowerCase().includes(q) ||
            s.identity_status.toLowerCase().includes(q)
          )
        })
        return filtered.map(mapGoldenSnapshotToCustomer)
      }

      setSearchLoading(true)
      setSearchError('')
      void api
        .goldenCustomers(token, {
          limit: 200,
          identity_status: statusFilter === 'all' ? undefined : statusFilter,
        })
        .then((snaps) => {
          if (!active) return
          setRows(applyGoldenFilter(snaps))
        })
        .catch((failure: unknown) => {
          if (active) failWith(failure, 'Gagal memuat Golden snapshot dari API.')
        })
        .finally(() => {
          if (active) setSearchLoading(false)
        })
      return () => {
        active = false
      }
    }

    if (!appliedSearch && segmentFilter === 'all' && refreshTick === 0) {
      setRows(initialRows)
      setSearchError('')
      setSearchLoading(false)
      return
    }
    let active = true
    setSearchLoading(true)
    setSearchError('')
    const goldenById = new Map(goldenSnapshots.map((s) => [s.golden_customer_id, s]))
    const requestPromise = api
      .customers(token, {
        q: appliedSearch || undefined,
        segment: segmentFilter === 'all' ? undefined : segmentFilter,
        limit: 100,
      })
      .then((apiRows) =>
        apiRows.map((row) => {
          const mapped = mapCustomer(row)
          if (mapped.goldenCustomerId && goldenById.has(mapped.goldenCustomerId)) {
            mapped.goldenSnapshot = goldenById.get(mapped.goldenCustomerId) ?? null
          }
          return mapped
        }),
      )

    void requestPromise
      .then((mapped) => {
        if (!active) return
        setRows(mapped)
      })
      .catch((failure: unknown) => {
        if (active) failWith(failure, 'Gagal mencari pelanggan dari API.')
      })
      .finally(() => {
        if (active) setSearchLoading(false)
      })
    return () => {
      active = false
    }
  }, [
    token,
    appliedSearch,
    segmentFilter,
    statusFilter,
    initialRows,
    goldenSnapshots,
    refreshTick,
    usingGoldenCatalog,
    serverPaged,
    pageIndex,
  ])

  const goldenStatuses = goldenSummary
    ? goldenSummary.identity_status_counts.map((bucket) => bucket.identity_status).filter(Boolean).sort()
    : [...new Set(goldenSnapshots.map((s) => s.identity_status).filter(Boolean))].sort()
  const segments = usingGoldenCatalog
    ? goldenSummary
      ? goldenSummary.lifecycle_counts.map((bucket) => bucket.lifecycle || 'Belum tersedia').sort()
      : [...new Set(goldenSnapshots.map((s) => s.lifecycle || 'Belum tersedia'))].sort()
    : [...new Set([...initialRows, ...rows].map((customer) => customer.segment).filter(Boolean))].sort()
  const goldenTotalLabel =
    summaryState === 'ready' && goldenSummary
      ? goldenSummary.total.toLocaleString('id-ID')
      : summaryState === 'loading'
        ? '…'
        : 'tidak diketahui'
  const goldenByIdMap = new Map(goldenSnapshots.map((s) => [s.golden_customer_id, s]))
  const selectedGoldenSnapshot =
    selected?.goldenSnapshot ??
    (selected?.goldenCustomerId ? goldenByIdMap.get(selected.goldenCustomerId) ?? null : null)
  const visibleRows = rows
  const rowCount = serverPaged ? serverTotal ?? 0 : visibleRows.length
  const totalPages = Math.max(1, Math.ceil(rowCount / pageSize))
  const safePage = Math.min(pageIndex, totalPages - 1)
  const pagedRows = serverPaged ? visibleRows : visibleRows.slice(safePage * pageSize, safePage * pageSize + pageSize)
  const rangeStart = rowCount === 0 ? 0 : safePage * pageSize + 1
  const rangeEnd = Math.min(rowCount, safePage * pageSize + pagedRows.length)

  // Churn/CLV state per visible Golden ID (null = could not be loaded; absent = loading).
  const [predictions, setPredictions] = useState<Record<string, ApiLatestPrediction | null>>({})
  const pagedGoldenIds = [...new Set(pagedRows.map((row) => row.goldenCustomerId).filter((id): id is string => Boolean(id)))]
  const pagedGoldenKey = pagedGoldenIds.join(',')
  useEffect(() => {
    if (!pagedGoldenIds.length) return
    let active = true
    api
      .goldenLatestPredictions(token, pagedGoldenIds)
      .then((states) => {
        if (!active) return
        const byId = new Map(Array.isArray(states) ? states.map((state) => [state.golden_customer_id, state]) : [])
        setPredictions((prev) => ({ ...prev, ...Object.fromEntries(pagedGoldenIds.map((id) => [id, byId.get(id) ?? null])) }))
      })
      .catch((failure: unknown) => {
        if (!active) return
        if (failure instanceof ApiError && failure.status === 401) onSessionExpired()
        setPredictions((prev) => ({ ...prev, ...Object.fromEntries(pagedGoldenIds.map((id) => [id, null])) }))
      })
    return () => {
      active = false
    }
  }, [token, pagedGoldenKey])

  const selectedGoldenId = selected?.goldenCustomerId ?? null
  const selectedPredictionKnown = selectedGoldenId !== null && selectedGoldenId in predictions
  useEffect(() => {
    if (!selectedGoldenId || selectedPredictionKnown || pagedGoldenIds.includes(selectedGoldenId)) return
    let active = true
    api
      .goldenLatestPrediction(token, selectedGoldenId)
      .then((state) => {
        if (active) setPredictions((prev) => ({ ...prev, [selectedGoldenId]: state }))
      })
      .catch((failure: unknown) => {
        if (!active) return
        if (failure instanceof ApiError && failure.status === 401) onSessionExpired()
        setPredictions((prev) => ({ ...prev, [selectedGoldenId]: null }))
      })
    return () => {
      active = false
    }
  }, [token, selectedGoldenId, selectedPredictionKnown, pagedGoldenKey])

  useEffect(() => {
    if (searchLoading || rows.length === 0) return
    const selectedStillInRows =
      selected !== null &&
      rows.some(
        (candidate) =>
          candidate.id === selected.id &&
          Boolean(candidate.isGoldenSnapshot) === Boolean(selected.isGoldenSnapshot),
      )
    if (!selectedStillInRows) {
      onSelect(rows[0])
    }
  }, [rows, selected, searchLoading, onSelect])

  function handleSearchSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setAppliedSearch(search.trim())
    setPageIndex(0)
    setRefreshTick((tick) => tick + 1)
  }

  function handleClearSearch() {
    onSearch('')
    setAppliedSearch('')
    setPageIndex(0)
    setRefreshTick((tick) => tick + 1)
  }

  async function exportCustomers() {
    setExporting(true)
    setExportError('')
    setExportNotice('')
    const sanitizeCsvCell = (value: string | number | null | undefined) => {
      const raw = String(value ?? '')
      const neutralized = /^[=+\-@\t\r]/.test(raw) ? `'${raw}` : raw
      return `"${neutralized.replaceAll('"', '""')}"`
    }

    try {
      let headers: string[]
      let dataLines: Array<Array<string | number | null | undefined>>
      let filename: string

      if (usingGoldenCatalog) {
        const fetched = await api.goldenCustomers(token, {
          limit: 200,
          identity_status: statusFilter === 'all' ? undefined : statusFilter,
        })
        const q = appliedSearch.toLowerCase()
        const filtered = fetched.filter((s) => {
          if (segmentFilter !== 'all' && (s.lifecycle || 'Belum tersedia') !== segmentFilter) return false
          if (!q) return true
          return (
            s.golden_customer_id.toLowerCase().includes(q) ||
            (s.crm_customer_name ?? '').toLowerCase().includes(q) ||
            (s.lifecycle ?? '').toLowerCase().includes(q) ||
            (s.rfm_code ?? '').toLowerCase().includes(q) ||
            s.source_batch_id.toLowerCase().includes(q) ||
            s.identity_status.toLowerCase().includes(q)
          )
        })
        headers = [
          'golden_customer_id',
          'crm_customer_name',
          'crm_customer_code',
          'identity_status',
          'lifecycle',
          'rfm_code',
          'transaction_count',
          'retained_revenue_idr',
          'visit_count',
          'renewal_count',
          'cutoff_at',
          'source_batch_id',
        ]
        dataLines = filtered.map((s) => [
          s.golden_customer_id,
          s.crm_customer_name ?? 'Nama pelanggan belum terhubung',
          s.crm_customer_code ?? '',
          s.identity_status,
          s.lifecycle ?? 'Belum tersedia',
          s.rfm_code ?? 'Belum tersedia',
          s.transaction_count,
          s.retained_revenue,
          s.visit_count,
          s.renewal_count,
          s.cutoff_at,
          s.source_batch_id,
        ])
        filename = 'vteki-golden-customers.csv'
      } else {
        const apiRows = await api.customers(token, {
          q: appliedSearch || undefined,
          segment: segmentFilter === 'all' ? undefined : segmentFilter,
          limit: 100,
        })
        const mapped = apiRows.map(mapCustomer)
        headers = [
          'crm_customer_id',
          'full_name',
          'lifecycle',
          'nilai_pelanggan',
          'golden_customer_id',
          'tercatat',
        ]
        dataLines = mapped.map((customer) => [
          customer.id,
          customer.name,
          customer.segment,
          customer.value,
          customer.goldenCustomerId ?? 'Belum tersedia',
          customer.lastSeen,
        ])
        filename = 'vteki-customers.csv'
      }

      const csv = [headers, ...dataLines]
        .map((line) => line.map(sanitizeCsvCell).join(','))
        .join('\r\n')
      const blob = new Blob([`\uFEFF${csv}\r\n`], { type: 'text/csv;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = filename
      link.style.display = 'none'
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)

      setExportNotice(
        dataLines.length === 0
          ? `Ekspor CSV selesai (0 baris data — file ${filename} hanya berisi header sesuai filter aktif).`
          : `Ekspor CSV berhasil: ${dataLines.length.toLocaleString('id-ID')} pelanggan diekspor ke ${filename}.`,
      )
    } catch (failure: unknown) {
      setExportError(
        failure instanceof Error
          ? `Gagal mengekspor CSV: ${failure.message}`
          : 'Gagal mengekspor CSV pelanggan dari API.',
      )
    } finally {
      setExporting(false)
    }
  }

  return (
    <>
      <PageHeading
        eyebrow="PROFIL PELANGGAN 360"
        title="Profil Pelanggan 360"
        subtitle="Tampilan profil pelanggan dari database sistem, identitas pelanggan terpadu (D4), dan riwayat asal data langsung dari API."
        badge={<GeneratorDatasetBadge />}
        action={
          <button
            type="button"
            className="button button-primary"
            onClick={() => void exportCustomers()}
            disabled={exporting}
          >
            <Download size={15} /> {exporting ? 'Mengekspor…' : 'Ekspor CSV'}
          </button>
        }
      />

      {exportError && (
        <div className="api-alert" role="alert" style={{ marginBottom: 12 }}>
          <span>{exportError}</span>
        </div>
      )}
      {exportNotice && (
        <div className="sync-note" role="status" style={{ marginBottom: 12 }}>
          {exportNotice}
        </div>
      )}

      <div className="campaign-toolbar" style={{ marginBottom: 14 }}>
        <div className="filter-tabs" role="tablist" aria-label="Sumber data pelanggan">
          <button
            type="button"
            role="tab"
            aria-selected={dataSource === 'database'}
            className={dataSource === 'database' ? 'selected' : ''}
            onClick={() => {
              setDataSource('database')
              setSegmentFilter('all')
              setStatusFilter('all')
              setPageIndex(0)
            }}
          >
            Data Sistem ({crmFailed ? 'tidak diketahui' : initialRows.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={usingGoldenCatalog}
            className={usingGoldenCatalog ? 'selected' : ''}
            onClick={() => {
              setDataSource('golden')
              setSegmentFilter('all')
              setPageIndex(0)
            }}
          >
            Golden Snapshot ({goldenTotalLabel})
          </button>
        </div>
      </div>

      {usingGoldenCatalog && goldenSnapshots[0] && (
        <div className="provenance-strip" role="status" style={{ marginBottom: 14 }}>
          <span className="provenance-pill provenance-pill-provisional">
            Status:{' '}
            {goldenSummary
              ? goldenSummary.identity_status_counts.map((bucket) => `${bucket.identity_status} (${bucket.count})`).join(' · ')
              : 'tidak diketahui'}
          </span>
          <span className="provenance-pill">
            Registry: <code>{goldenSnapshots[0].identity_registry_version}</code>
          </span>
          <span className="provenance-pill">
            Cutoff: {formatCustomerDate(goldenSnapshots[0].cutoff_at, 'date')}
          </span>
        </div>
      )}

      <div className="customer-layout">
        <section className="panel">
          <div className="customer-toolbar">
            <form className="customer-search-form" onSubmit={handleSearchSubmit}>
              <div className="search-box">
                <Search size={15} />
                <input
                  value={search}
                  onChange={(event) => {
                    onSearch(event.target.value)
                    setPageIndex(0)
                  }}
                  placeholder="Cari nama atau CRM Customer ID…"
                  aria-label="Search customers"
                />
                {(search || appliedSearch) && (
                  <button
                    type="button"
                    className="search-clear-btn"
                    aria-label="Bersihkan pencarian"
                    onClick={handleClearSearch}
                  >
                    <X size={14} />
                  </button>
                )}
              </div>
              <button type="submit" className="button button-primary" disabled={searchLoading}>
                {searchLoading ? 'Mencari…' : 'Cari'}
              </button>
            </form>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <Filter size={15} />
              <select
                aria-label="Filter segmen"
                value={segmentFilter}
                onChange={(event) => {
                  setSegmentFilter(event.target.value)
                  setPageIndex(0)
                }}
              >
                <option value="all">
                  {usingGoldenCatalog
                    ? `Semua lifecycle (${goldenTotalLabel})`
                    : `Semua lifecycle (${initialRows.length})`}
                </option>
                {segments.map((segment) => (
                  <option key={segment} value={segment}>
                    {segment}
                  </option>
                ))}
              </select>
            </label>
            {usingGoldenCatalog && (
              <>
                <select
                  aria-label="Filter status identitas"
                  value={statusFilter}
                  onChange={(event) => {
                    setStatusFilter(event.target.value)
                    setPageIndex(0)
                  }}
                >
                  <option value="all">Semua status</option>
                  {goldenStatuses.map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </>
            )}
          </div>

          <p className="data-note" style={{ margin: '0 0 12px' }}>
            Churn band dan Tier CLV hanya dari run CHURN yang sudah direview dan disetujui untuk dipakai; tanpa itu
            ditulis "Belum diskor" / "Belum dihitung" beserta alasannya. {CLV_SCOPE_NOTE}. Pendapatan teramati adalah
            retained revenue hingga cutoff, bukan CLV.
          </p>
          {searchLoading && (
            <div className="sync-note" role="status" style={{ margin: '0 0 12px' }}>
              Mencari data pelanggan dari API…
            </div>
          )}

          {searchError ? (
            <div className="api-alert" role="alert" style={{ margin: '0 0 12px' }}>
              <span>{searchError}</span>
              <button
                type="button"
                className="button button-secondary"
                onClick={() => setRefreshTick((tick) => tick + 1)}
              >
                Coba lagi
              </button>
            </div>
          ) : pagedRows.length > 0 ? (
            <CustomerTable rows={pagedRows} onSelect={onSelect} selectedId={selected?.id} predictions={predictions} />
          ) : (
            <div className="empty-state">
              {appliedSearch
                ? `Tidak ada pelanggan dengan kata kunci “${appliedSearch}”.`
                : usingGoldenCatalog
                  ? 'Belum ada Golden Snapshot yang tersedia pada database aplikasi.'
                  : 'Belum ada data pelanggan CRM asli pada database aplikasi (data sintetis/demo disembunyikan). Hubungkan sumber CRM asli untuk menampilkan profil pelanggan.'}
              {(appliedSearch || segmentFilter !== 'all') && (
                <div style={{ marginTop: 10 }}>
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={() => {
                      setSegmentFilter('all')
                      handleClearSearch()
                    }}
                  >
                    Reset pencarian
                  </button>
                </div>
              )}
            </div>
          )}

          <div className="pagination-bar">
            <span>
              {serverPaged && serverTotal === null
                ? 'Total tidak diketahui'
                : rowCount > 0
                  ? `${rangeStart}–${rangeEnd} dari ${rowCount} pelanggan (halaman ${safePage + 1}/${totalPages})`
                  : '0 dari 0 pelanggan'}
            </span>
            {totalPages > 1 && (
              <div className="action-cell">
                <button
                  type="button"
                  className="button button-secondary"
                  disabled={safePage === 0}
                  onClick={() => setPageIndex((p) => Math.max(0, p - 1))}
                >
                  Sebelumnya
                </button>
                <button
                  type="button"
                  className="button button-secondary"
                  disabled={safePage >= totalPages - 1}
                  onClick={() => setPageIndex((p) => Math.min(totalPages - 1, p + 1))}
                >
                  Berikutnya
                </button>
              </div>
            )}
          </div>
        </section>

        {selected && (
          <CustomerProfile
            customer={selected}
            provenance={provenance}
            goldenSnapshot={selectedGoldenSnapshot}
            prediction={selected.goldenCustomerId ? predictions[selected.goldenCustomerId] : null}
          />
        )}
      </div>
    </>
  )
}

function ChurnBandCell({ prediction }: { prediction: ApiLatestPrediction | null | undefined }) {
  if (prediction === undefined) return <td className="churn-band-cell muted-inline">Memuat…</td>
  if (prediction?.status === 'SCORED' && prediction.churn_band) {
    return (
      <td className="churn-band-cell" title={`Model ${prediction.model_version ?? '-'} · berlaku s.d. ${formatCustomerDate(prediction.valid_until, 'date')}`}>
        <span className="segment-chip">{prediction.churn_band}</span>
      </td>
    )
  }
  return (
    <td className="churn-band-cell muted-inline" title={predictionReasonLabel(prediction)}>
      {prediction?.status === 'RESTRICTED' ? 'Akses terbatas' : 'Belum diskor'}
      {prediction?.reason ? <small className="churn-band-reason"> ({prediction.reason})</small> : null}
    </td>
  )
}

function CustomerTable({
  rows,
  onSelect,
  selectedId,
  predictions,
}: {
  rows: Customer[]
  onSelect?: (customer: Customer) => void
  selectedId?: string
  predictions?: Record<string, ApiLatestPrediction | null>
}) {
  const [copiedRowId, setCopiedRowId] = useState<string | null>(null)

  async function copyRowGoldenId(event: React.MouseEvent, customerId: string, goldenId: string) {
    event.stopPropagation()
    try {
      await navigator.clipboard.writeText(goldenId)
      setCopiedRowId(customerId)
      window.setTimeout(() => {
        setCopiedRowId((prev) => (prev === customerId ? null : prev))
      }, 2000)
    } catch {
      setCopiedRowId(null)
    }
  }

  return (
    <div className="data-table-wrap">
      <table className="customer-table">
        <thead>
          <tr>
            <th>Pelanggan</th>
            <th>Golden ID</th>
            <th>Lifecycle</th>
            {predictions && <th title="Band churn dari run CHURN yang direview dan disetujui untuk dipakai">Churn band</th>}
            <th title="Tier CLV FRD dari run yang disetujui. CLV: horizon 12 bulan; pendapatan, bukan laba.">Tier CLV</th>
            <th>Pendapatan teramati (bukan CLV)</th>
            <th>Tercatat</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((customer) => (
            <tr
              key={customer.id}
              className={`${onSelect ? 'clickable-row' : ''} ${selectedId === customer.id ? 'selected' : ''}`}
              onClick={() => onSelect?.(customer)}
            >
              <td>
                <div className="table-customer">
                  <div className={`avatar avatar-${customer.color}`}>{customer.initials}</div>
                  <div className="table-customer-copy">
                    <b>{customer.name}</b>
                    <small>{customer.id}</small>
                  </div>
                </div>
              </td>
              <td className="customer-golden-cell">
                {customer.goldenCustomerId ? (
                  <span className="golden-id-kv">
                    <code title={customer.goldenCustomerId}>{customer.goldenCustomerId.slice(0, 8)}</code>
                    <button
                      type="button"
                      className="copy-inline-btn"
                      aria-label={`Salin Golden Customer ID ${customer.goldenCustomerId}`}
                      onClick={(event) => void copyRowGoldenId(event, customer.id, customer.goldenCustomerId!)}
                    >
                      {copiedRowId === customer.id ? <Check size={12} /> : <Copy size={12} />}
                      {copiedRowId === customer.id ? 'Tersalin' : 'Salin'}
                    </button>
                  </span>
                ) : (
                  <span className="muted-inline">Belum tersedia</span>
                )}
              </td>
              <td>
                {/* CRM segment holds the generator lifecycle; Golden snapshot wins when linked. */}
                <span className="segment-chip">{customer.goldenSnapshot?.lifecycle || customer.segment || 'Belum tersedia'}</span>
              </td>
              {predictions && (
                <ChurnBandCell
                  prediction={customer.goldenCustomerId ? predictions[customer.goldenCustomerId] : null}
                />
              )}
              {/* Tier only from an approved run's FRD CLV tier; never from membership tier or revenue. */}
              {(() => {
                const prediction = customer.goldenCustomerId ? predictions?.[customer.goldenCustomerId] : null
                const tier = clvTierLabel(prediction)
                return tier ? (
                  <td className="clv-tier-cell" title={CLV_SCOPE_NOTE}>{tier}</td>
                ) : (
                  <td className="clv-tier-cell muted-inline" title={predictionReasonLabel(prediction)}>Belum dihitung</td>
                )
              })()}
              <td className={`observed-revenue-cell ${customer.goldenSnapshot?.retained_revenue == null ? 'muted-inline' : ''}`}>
                {formatIdr(customer.goldenSnapshot?.retained_revenue)}
              </td>
              <td className="customer-date-cell">{customer.lastSeen}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function PredictionSection({ prediction }: { prediction: ApiLatestPrediction | null | undefined }) {
  if (prediction === undefined) {
    return (
      <div className="profile-meta-list prediction-section" style={{ marginBottom: 12 }}>
        <span className="muted-inline">Memuat status skor model…</span>
      </div>
    )
  }
  if (prediction?.status !== 'SCORED') {
    return (
      <div className="profile-meta-list prediction-section" style={{ marginBottom: 12 }} data-status={prediction?.status ?? 'UNAVAILABLE'}>
        <div className="profile-meta-row">
          <span className="profile-meta-label">Status skor</span>
          <span className="muted-inline">
            {prediction?.status === 'RESTRICTED' ? 'Akses terbatas' : 'Belum diskor'}
            {prediction?.reason ? ` (${prediction.reason})` : ''}: {predictionReasonLabel(prediction)}.
          </span>
        </div>
        {prediction?.reason === 'EXPIRED' && (
          <div className="profile-meta-row">
            <span className="profile-meta-label">Berlaku sampai</span>
            <span>
              {formatCustomerDate(prediction.valid_until, 'date')} (cutoff {formatCustomerDate(prediction.cutoff_at, 'date')} + {prediction.validity_days} hari) · model {prediction.model_version}
            </span>
          </div>
        )}
      </div>
    )
  }
  const purchase = formatProbability(prediction.propensity_purchase)
  const renew = formatProbability(prediction.propensity_renew)
  const calibration = prediction.calibration_version
    ? `kalibrasi ${prediction.calibration_version}`
    : 'skor mentah, belum terkalibrasi'
  const horizon = clvField(prediction, /horizon/)
  const method = clvField(prediction, /method/)
  return (
    <div className="profile-meta-list prediction-section" style={{ marginBottom: 12 }} data-status="SCORED">
      <div className="profile-meta-row">
        <span className="profile-meta-label">Skor churn</span>
        <b>
          {formatProbability(prediction.churn_score) ?? 'Belum tersedia'} · band {prediction.churn_band ?? 'Belum tersedia'}
        </b>
      </div>
      <div className="profile-meta-row">
        <span className="profile-meta-label">Alasan skor</span>
        <span>{prediction.reason_codes?.length ? prediction.reason_codes.join(', ') : 'Belum tersedia'}</span>
      </div>
      <div className="profile-meta-row">
        <span className="profile-meta-label">Versi model / cutoff</span>
        <span>
          {prediction.model_version} · cutoff {formatCustomerDate(prediction.cutoff_at, 'date')} · berlaku s.d.{' '}
          {formatCustomerDate(prediction.valid_until, 'date')}
        </span>
      </div>
      <div className="profile-meta-row propensity-row">
        <span className="profile-meta-label">Propensity</span>
        <span>
          Pembelian: {purchase ?? 'Belum tersedia'} · Perpanjangan: {renew ?? 'Belum tersedia'} · {calibration} · model{' '}
          {prediction.model_version} · booking: belum didukung sumber data
        </span>
      </div>
      <div className="profile-meta-row">
        <span className="profile-meta-label">Nilai CLV</span>
        {clvTierLabel(prediction) ? (
          <span title={CLV_SCOPE_NOTE}>
            {clvTierLabel(prediction)} · pendapatan, bukan laba · horizon {horizon ? `${horizon} bulan` : '12 bulan'}
            {method ? ` · metode ${method}` : ''}
          </span>
        ) : (
          <span className="muted-inline">Belum dihitung: run yang disetujui tidak memuat tier CLV FRD</span>
        )}
      </div>
    </div>
  )
}

function CustomerProfile({
  customer,
  provenance,
  goldenSnapshot,
  prediction,
}: {
  customer: Customer
  provenance: Record<string, unknown> | null
  goldenSnapshot?: ApiGoldenCustomer | null
  prediction?: ApiLatestPrediction | null
}) {
  const [copiedGolden, setCopiedGolden] = useState(false)
  const listOf = (value: unknown) => (Array.isArray(value) ? (value as Array<Record<string, unknown>>) : [])
  const features = listOf(provenance?.features)
  const audit = listOf(provenance?.audit)
  const traces = listOf(provenance?.decision_traces)
  // Golden provenance must carry its arrays; a payload without them is unavailable, not "empty".
  const provenanceUnavailable =
    provenance !== null &&
    provenance.source === 'customer360.profile_snapshots' &&
    !(Array.isArray(provenance.mapping) && Array.isArray(provenance.review_audit) && Array.isArray(provenance.audit))
  const activeGolden = goldenSnapshot ?? customer.goldenSnapshot ?? null

  useEffect(() => {
    setCopiedGolden(false)
  }, [customer.id, customer.goldenCustomerId])

  async function copyProfileGoldenId(goldenId: string) {
    try {
      await navigator.clipboard.writeText(goldenId)
      setCopiedGolden(true)
      window.setTimeout(() => setCopiedGolden(false), 2000)
    } catch {
      setCopiedGolden(false)
    }
  }

  return (
    <aside className="panel profile-panel">
      <div className="profile-cover" />
      <div className="profile-main">
        <div className="profile-avatar-row">
          <div className="profile-avatar-lg">{customer.initials}</div>
          <span className="segment-chip">{customer.segment}</span>
        </div>

        <div className="profile-name-row">
          <div>
            <h2>{customer.name}</h2>
            {activeGolden?.source_batch_id === GENERATOR_BATCH_ID && <GeneratorDatasetBadge />}
            <small className="profile-subtitle">
              {customer.id} ·{' '}
              {customer.since === 'Belum tersedia'
                ? 'Tercatat: Belum tersedia'
                : `Tercatat sejak ${customer.since}`}
            </small>
          </div>
        </div>

        <div className="profile-stats">
          <div>
            <small>Nilai pelanggan</small>
            <b className={customer.ltv === null ? 'profile-stat-muted' : ''}>{customer.value}</b>
          </div>
          <div>
            <small>Risiko churn</small>
            <b className={prediction?.status === 'SCORED' && prediction.churn_band ? '' : 'profile-stat-muted'} data-testid="profile-churn">
              {prediction?.status === 'SCORED' && prediction.churn_band
                ? prediction.churn_band
                : prediction?.status === 'RESTRICTED'
                  ? 'Akses terbatas'
                  : prediction?.reason
                    ? `Belum diskor (${prediction.reason})`
                    : 'Belum tersedia'}
            </b>
          </div>
          <div>
            <small>Status identitas</small>
            <b>
              {activeGolden
                ? activeGolden.identity_status
                : customer.goldenCustomerId
                  ? 'Terpetakan'
                  : 'Belum tersedia'}
            </b>
          </div>
        </div>

        {activeGolden && (
          <>
            <div className="profile-section-title">RINGKASAN GOLDEN SNAPSHOT (SCHEMA-V2)</div>
            <div className="provenance-strip" style={{ marginBottom: 10 }}>
              <span className="provenance-pill provenance-pill-provisional">
                {activeGolden.identity_status}
              </span>
            </div>
            <div className="profile-meta-list" style={{ marginBottom: 12 }}>
              <div className="profile-meta-row">
                <span className="profile-meta-label">Pemetaan CRM</span>
                <span className={!activeGolden.crm_customer_name ? 'muted-inline' : ''}>
                  {activeGolden.crm_customer_name
                    ? `${activeGolden.crm_customer_name} (${activeGolden.crm_customer_code ?? 'CRM'})`
                    : 'Nama pelanggan belum terhubung'}
                </span>
              </div>
              <div className="profile-meta-row">
                <span className="profile-meta-label">Cutoff data</span>
                <span className="customer-date-cell">{formatCustomerDate(activeGolden.cutoff_at, 'date')}</span>
              </div>
              <div className="profile-meta-row">
                <span className="profile-meta-label">Jumlah transaksi</span>
                <b>{activeGolden.transaction_count.toLocaleString('id-ID')}</b>
              </div>
              <div className="profile-meta-row">
                <span className="profile-meta-label">Pendapatan teramati (bukan CLV)</span>
                <b>{formatIdr(activeGolden.retained_revenue)}</b>
              </div>
              <div className="profile-meta-row">
                <span className="profile-meta-label">Tier CLV</span>
                {clvTierLabel(prediction) ? (
                  <span title={CLV_SCOPE_NOTE}>{clvTierLabel(prediction)}</span>
                ) : (
                  <span className="muted-inline" title={CLV_SCOPE_NOTE}>
                    Belum dihitung ({predictionReasonLabel(prediction)})
                  </span>
                )}
              </div>
              <div className="profile-meta-row">
                <span className="profile-meta-label">Jumlah kunjungan</span>
                <b>{activeGolden.visit_count.toLocaleString('id-ID')}</b>
              </div>
              <div className="profile-meta-row">
                <span className="profile-meta-label">Renewal</span>
                <b>{activeGolden.renewal_count.toLocaleString('id-ID')}</b>
              </div>
              <div className="profile-meta-row">
                <span className="profile-meta-label">Lifecycle</span>
                <span className="segment-chip">{activeGolden.lifecycle || 'Belum tersedia'}</span>
              </div>
              <div className="profile-meta-row">
                <span className="profile-meta-label">Kode RFM</span>
                <code>{activeGolden.rfm_code || 'Belum tersedia'}</code>
              </div>
              <div className="profile-meta-row">
                <span className="profile-meta-label">Source batch</span>
                <code title={activeGolden.source_batch_id}>{activeGolden.source_batch_id.slice(0, 12)}…</code>
              </div>
              <div className="profile-meta-row">
                <span className="profile-meta-label">Versi registry / rule</span>
                <code>
                  {activeGolden.identity_registry_version} · {activeGolden.rule_version}
                </code>
              </div>
            </div>
          </>
        )}

        <div className="profile-section-title">SKOR MODEL: CHURN, PROPENSITY, CLV</div>
        {customer.goldenCustomerId ? (
          <>
            <PredictionSection prediction={prediction} />
            {activeGolden && <GoldenConsentSection goldenId={activeGolden.golden_customer_id} />}
          </>
        ) : (
          <div className="profile-meta-list prediction-section" style={{ marginBottom: 12 }}>
            <span className="muted-inline">Belum diskor: Golden ID belum terhubung, skor model tidak dapat dicocokkan.</span>
          </div>
        )}

        <div className="profile-section-title">IDENTITAS PELANGGAN</div>
        <div className="profile-meta-list">
          <div className="profile-meta-row">
            <span className="profile-meta-label">ID Pelanggan</span>
            <code title={customer.id}>{customer.id}</code>
          </div>
          <div className="profile-meta-row">
            <span className="profile-meta-label">
              <GitBranch size={13} /> Golden Customer ID
            </span>
            {customer.goldenCustomerId ? (
              <span className="golden-id-kv">
                <code title={customer.goldenCustomerId}>{customer.goldenCustomerId.slice(0, 8)}</code>
                <button
                  type="button"
                  className="copy-inline-btn"
                  aria-label={`Salin ID pelanggan terpadu ${customer.goldenCustomerId}`}
                  onClick={() => void copyProfileGoldenId(customer.goldenCustomerId!)}
                >
                  {copiedGolden ? <Check size={12} /> : <Copy size={12} />}
                  {copiedGolden ? 'Tersalin' : 'Salin'}
                </button>
              </span>
            ) : (
              <span className="muted-inline">Belum tersedia</span>
            )}
          </div>
          <div className="profile-meta-row">
            <span className="profile-meta-label">Tercatat</span>
            <span className="customer-date-cell">{customer.lastSeen}</span>
          </div>
          <div className="profile-meta-row">
            <span className="profile-meta-label">Email</span>
            <span className={!customer.email ? 'muted-inline' : ''}>
              {customer.email || 'Belum tersedia'}
            </span>
          </div>
          {(customer.city || customer.branchCode) && (
            <div className="profile-meta-row">
              <span className="profile-meta-label">Kota / Cabang</span>
              <span>
                {[customer.city, customer.branchCode ? `Cabang ${customer.branchCode}` : '']
                  .filter(Boolean)
                  .join(' · ')}
              </span>
            </div>
          )}
          {customer.status && (
            <div className="profile-meta-row">
              <span className="profile-meta-label">Status keanggotaan</span>
              <span>{customer.status}</span>
            </div>
          )}
        </div>

        <div className="profile-section-title">REKOMENDASI TERSIMPAN</div>
        <div className="next-action">
          <b>{customer.nextBest}</b>
          <p>Mode uji coba; tidak ada pengiriman pesan eksternal.</p>
        </div>

        <div className="profile-section-title">RIWAYAT PROVENANCE DATA</div>
        <div className="provenance-list">
          <div className="provenance-item">
            <b title={String(provenance?.source ?? 'core.customers')}>
              {!provenance?.source || provenance.source === 'core.customers'
                ? 'Data pelanggan utama'
                : String(provenance.source)}
            </b>
            <span title={customer.id}>{customer.id}</span>
          </div>
          {features.map((feature, index) => (
            <div className="provenance-item" key={`feature-${index}`}>
              <div>
                <b>Fitur · {String(feature.feature ?? 'Belum tersedia')}</b>
                <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                  {feature.value === null || feature.value === undefined
                    ? 'Belum tersedia'
                    : JSON.stringify(feature.value)}
                </div>
              </div>
              <small>
                {formatShortIndonesianDateTime(feature.computed_at) || 'Belum tersedia'}
              </small>
            </div>
          ))}
          {traces.map((trace, index) => {
            const trigger = String(trace.trigger_event ?? '')
            const output = String(trace.decision_output ?? '')
            const isNba = trigger.toLowerCase().includes('nba')
            const traceLabel = isNba
              ? output === 'NO_ACTION'
                ? 'Rekomendasi dievaluasi · hasil: tidak ada tindakan'
                : `Rekomendasi dievaluasi · hasil: ${output || 'Belum tersedia'}`
              : trigger || 'Rekomendasi dievaluasi'
            const traceTime = formatShortIndonesianDateTime(trace.created_at)
            const cid = String(trace.correlation_id ?? '')
            return (
              <div className="provenance-item" key={`trace-${index}`}>
                <div>
                  <b>{traceLabel}</b>
                  {traceTime && <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{traceTime}</div>}
                </div>
                {cid ? <code title={cid}>{cid.slice(0, 10)}…</code> : <span className="muted-inline">Belum tersedia</span>}
              </div>
            )
          })}
          {audit.map((event, index) => {
            const evType = String(event.event_type ?? '')
            const evLabel =
              evType === 'nba.engine_evaluated' || evType === 'nba.evaluated'
                ? 'Rekomendasi dievaluasi'
                : describeAuditEvent(event).label
            const evTime = formatShortIndonesianDateTime(event.occurred_at)
            const cid = String(event.correlation_id ?? '')
            return (
              <div className="provenance-item" key={`audit-${index}`}>
                <div>
                  <b>{evLabel}</b>
                  {evTime && <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{evTime}</div>}
                </div>
                {cid ? <code title={cid}>{cid.slice(0, 10)}…</code> : <span className="muted-inline">Belum tersedia</span>}
              </div>
            )
          })}
          {provenanceUnavailable ? (
            <div className="empty-state">Provenance tidak tersedia: respons API tidak lengkap.</div>
          ) : (
            !features.length && !traces.length && !audit.length && (
              <div className="empty-state">Belum ada fitur, evaluasi rekomendasi, atau riwayat aktivitas terkait.</div>
            )
          )}
        </div>

        <p className="data-note">
          <ShieldCheck size={14} style={{ verticalAlign: 'middle', marginRight: 5 }} />
          {provenance?.consent
            ? `Status izin kontak (consent): ${String(provenance.consent)}`
            : 'Detail izin kontak (consent) belum tersedia dari sumber data; saluran pengiriman tetap diblokir.'}
        </p>
      </div>
    </aside>
  )
}

function NudgeDraftPanel({
  token,
  campaign,
  onSaved,
  onClose,
}: {
  token: string
  campaign: Campaign
  onSaved: () => void
  onClose: () => void
}) {
  const [preview, setPreview] = useState<ApiNudgePreview | null>(null)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    let active = true
    setPreview(null)
    setError('')
    api
      .campaignNudgePreview(token, campaign.apiId)
      .then((result) => active && setPreview(result))
      .catch((failure: unknown) => active && setError(failure instanceof Error ? failure.message : 'Gagal membuat pratinjau draf.'))
    return () => {
      active = false
    }
  }, [token, campaign.apiId])

  async function save() {
    setSaving(true)
    setError('')
    try {
      await api.saveCampaignNudge(token, campaign.apiId)
      onSaved()
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Gagal menyimpan draf.')
    } finally {
      setSaving(false)
    }
  }

  const ready = preview?.status === 'GENERATED_DRAFT'
  const reasonCode = preview?.reason ?? null
  return (
    <section className="panel nudge-draft-panel" aria-label={`Draf nudge untuk ${campaign.name}`} style={{ marginBottom: 14 }}>
      <div className="panel-heading">
        <div>
          <span className="panel-kicker">DRAF NUDGE DARI TEMPLATE (TANPA LLM)</span>
          <h2>{campaign.name}</h2>
        </div>
        <button className="icon-button" aria-label="Tutup draf nudge" onClick={onClose}>
          <X size={18} />
        </button>
      </div>
      {!preview && !error && <p className="muted">Menyusun draf dari data pelanggan…</p>}
      {error && (
        <div className="api-alert" role="alert">
          <span>{error}</span>
        </div>
      )}
      {preview && (
        <>
          {ready ? (
            <blockquote className="nudge-draft-body">{preview.body}</blockquote>
          ) : (
            <p className="nudge-draft-blocked" role="status">
              <b>Draf tidak dibuat ({reasonCode ?? preview.status}).</b>{' '}
              {NUDGE_REASON_LABELS[reasonCode ?? preview.status] ?? preview.detail}
              {preview.missing_facts.length > 0 && ` Fakta belum tersedia: ${preview.missing_facts.join(', ')}.`}
              {preview.violations.length > 0 && ` Aturan: ${preview.violations.map((item) => item.rule_id).join(', ')}.`}
            </p>
          )}
          <small className="campaign-execution-note">
            Aksi {preview.action_id ?? 'belum ada'} · kanal {preview.channel} · {preview.generator} · persetujuan manusia
            tetap wajib sebelum dikirim (simulasi).
          </small>
          {ready && (
            <div className="action-cell" style={{ marginTop: 10 }}>
              <button className="button button-primary" disabled={saving} onClick={() => void save()}>
                <Check size={14} /> {saving ? 'Menyimpan…' : 'Pakai draf ini sebagai versi baru'}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  )
}

function CampaignPage({
  token,
  currentUserId,
  campaigns,
  canManage,
  canPreviewAudience,
  canReadResults,
  onNew,
  onTransition,
  onNudgeSaved,
  onVersionsChanged,
}: {
  token: string
  currentUserId: number
  campaigns: Campaign[]
  canManage: boolean
  canPreviewAudience: boolean
  canReadResults: boolean
  onNew: () => void
  onTransition: (campaignId: number, status: Campaign['status']) => void
  onNudgeSaved: () => void
  onVersionsChanged: () => void
}) {
  const [nudgeCampaignId, setNudgeCampaignId] = useState<number | null>(null)
  const [versionsReload, setVersionsReload] = useState(0)
  const nudgeCampaign = campaigns.find((item) => item.apiId === nudgeCampaignId) ?? null
  const [activeFilter, setActiveFilter] = useState('All campaigns')
  const [query, setQuery] = useState('')
  const visible = campaigns.filter((campaign) => {
    const matchesStatus = activeFilter === 'All campaigns' || campaign.status === activeFilter
    const matchesQuery =
      !query.trim() || `${campaign.name} ${campaign.segment} ${campaign.channel}`.toLowerCase().includes(query.toLowerCase())
    return matchesStatus && matchesQuery
  })
  const runningCount = campaigns.filter((campaign) => ['Scheduled', 'Running'].includes(campaign.status)).length
  const pendingCount = campaigns.filter((campaign) => campaign.status === 'Pending approval').length

  const filterTabs: Array<{ value: string; label: string }> = [
    { value: 'All campaigns', label: 'Semua' },
    { value: 'Scheduled', label: 'Terjadwal' },
    { value: 'Running', label: 'Berjalan' },
    { value: 'Pending approval', label: 'Menunggu persetujuan' },
    { value: 'Draft', label: 'Draf' },
    { value: 'Approved', label: 'Disetujui' },
    { value: 'Completed', label: 'Selesai' },
    { value: 'Failed', label: 'Gagal' },
    { value: 'Unknown', label: 'Tidak diketahui' },
  ]

  return (
    <>
      <PageHeading
        eyebrow="STUDIO KAMPANYE & PERSETUJUAN"
        title="Studio Kampanye & Persetujuan"
        subtitle="Pembuatan draf kampanye, peninjauan pesan, dan alur persetujuan manajer sebelum simulasi dijalankan."
        action={
          canManage && (
            <button className="button button-primary" onClick={onNew}>
              <Plus size={16} /> Kampanye Baru
            </button>
          )
        }
      />

      <div className="notice-banner" role="status">
        <ShieldCheck size={18} />
        <div>
          <b>Mode uji coba</b>
          <p>Tidak ada pesan yang benar-benar terkirim. Simulasi berjalan setelah disetujui manajer.</p>
        </div>
      </div>

      <section className="campaign-summary">
        <article className="campaign-summary-card">
          <span>Total kampanye</span>
          <b>{campaigns.length}</b>
          <small>Data tersimpan di sistem</small>
        </article>
        <article className="campaign-summary-card">
          <span>Simulasi berjalan</span>
          <b>{runningCount}</b>
          <small>Antrean simulasi aktif</small>
        </article>
        <article className="campaign-summary-card">
          <span>Menunggu persetujuan</span>
          <b>{pendingCount}</b>
          <small>Memerlukan persetujuan manajer</small>
        </article>
      </section>

      <div className="campaign-toolbar">
        <div className="filter-tabs" role="tablist" aria-label="Filter status kampanye">
          {filterTabs.map(({ value, label }) => (
            <button
              type="button"
              role="tab"
              aria-selected={activeFilter === value}
              className={activeFilter === value ? 'selected' : ''}
              onClick={() => setActiveFilter(value)}
              key={value}
            >
              {label} ({value === 'All campaigns' ? campaigns.length : campaigns.filter((c) => c.status === value).length})
            </button>
          ))}
        </div>
        <div className="search-box">
          <Search size={15} />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Cari nama kampanye atau segmen"
            aria-label="Cari kampanye"
          />
        </div>
      </div>

      {nudgeCampaign && canManage && (
        <>
          {nudgeCampaign.status === 'Draft' && (
            <NudgeDraftPanel
              key={nudgeCampaign.apiId}
              token={token}
              campaign={nudgeCampaign}
              onClose={() => setNudgeCampaignId(null)}
              onSaved={() => {
                setVersionsReload((value) => value + 1)
                onNudgeSaved()
              }}
            />
          )}
          <NudgeVersionsPanel
            key={`${nudgeCampaign.apiId}-${versionsReload}`}
            token={token}
            campaignId={nudgeCampaign.apiId}
            campaignName={nudgeCampaign.name}
            campaignStatus={nudgeCampaign.status}
            canManage={canManage}
            onChanged={onVersionsChanged}
            onClose={() => setNudgeCampaignId(null)}
          />
        </>
      )}

      <section className="panel">
        <div className="data-table-wrap">
          <table className="campaign-table" style={{ minWidth: 780 }}>
            <thead>
              <tr>
                <th>Kampanye &amp; draf pesan</th>
                <th>Segmen audiens</th>
                <th>Saluran</th>
                <th>Perkiraan jangkauan</th>
                <th>Status</th>
                <th>Persetujuan</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((campaign, index) => {
                const isUatProbe = /uat\s*probe/i.test(campaign.name)
                return (
                  <tr key={`${campaign.name}-${index}`}>
                    <td>
                      <div className="campaign-cell">
                        <Gift size={16} style={{ flex: 'none', color: 'var(--vteki-blue-500)' }} />
                        <div>
                          <b>
                            {campaign.name}{' '}
                            {isUatProbe && (
                              <span className="tag-chip" title="Data uji contoh non-production">
                                Data contoh (non-production)
                              </span>
                            )}
                          </b>
                          <small>{campaign.messageDraft || 'Draf pesan kampanye belum diisi'}</small>
                        </div>
                      </div>
                    </td>
                    <td>
                      {campaign.segment}
                      {campaign.nbaDecisionId && (
                        <small className="campaign-execution-note">Dari NBA-{campaign.nbaDecisionId} · target satu pelanggan</small>
                      )}
                    </td>
                    <td>
                      <span className="tag-chip">{campaign.channel}</span>
                    </td>
                    <td>{campaign.reach}</td>
                    <td>
                      <StatusBadge status={campaign.status} />
                      {campaign.executionSummary && <small className="campaign-execution-note">{campaign.executionSummary}</small>}
                      {campaign.latestMeasurement && (
                        <small className="campaign-execution-note">
                          Ukur: {campaign.latestMeasurement.metric_name} · teramati{' '}
                          {formatMeasurementValue(
                            campaign.latestMeasurement.observed_value,
                            campaign.latestMeasurement.measurement_status ?? campaign.latestMeasurement.status,
                          )}{' '}
                          · inkremental{' '}
                          {formatMeasurementValue(
                            campaign.latestMeasurement.incremental_value,
                            campaign.latestMeasurement.measurement_status ?? campaign.latestMeasurement.status,
                          )}
                        </small>
                      )}
                      {campaign.latestMeasurement && (
                        <AttributionStatusNote
                          status={campaign.latestMeasurement.measurement_status ?? campaign.latestMeasurement.status}
                        />
                      )}
                    </td>
                    <td>
                      <div className="action-cell">
                        {!canManage ? (
                          <span className="profile-readonly" title="Peran Anda tidak bisa menyetujui">
                            Hanya baca
                          </span>
                        ) : campaign.status === 'Draft' ? (
                          <>
                            <button className="button button-secondary" onClick={() => setNudgeCampaignId(campaign.apiId)}>
                              <Sparkles size={14} /> Kelola versi pesan
                            </button>
                            <button
                              className="button button-secondary"
                              onClick={() => onTransition(campaign.apiId, 'Pending approval')}
                            >
                              <FileSearch size={14} /> Ajukan Approval
                            </button>
                          </>
                        ) : campaign.status === 'Pending approval' ? (
                          <>
                            <button
                              className="button button-primary"
                              disabled={campaign.createdBy !== null && campaign.createdBy !== undefined && campaign.createdBy === currentUserId}
                              title={
                                campaign.createdBy !== null && campaign.createdBy !== undefined && campaign.createdBy === currentUserId
                                  ? 'Pembuat kampanye tidak dapat menyetujui kampanyenya sendiri (FRD §4)'
                                  : undefined
                              }
                              onClick={() => onTransition(campaign.apiId, 'Approved')}
                            >
                              <Check size={14} /> Setujui
                            </button>
                            <button className="button button-danger" onClick={() => onTransition(campaign.apiId, 'Rejected')}>
                              <X size={14} /> Tolak
                            </button>
                          </>
                        ) : campaign.status === 'Approved' ? (
                          <button className="button button-primary" onClick={() => onTransition(campaign.apiId, 'Scheduled')}>
                            <Send size={14} /> Jalankan Simulasi
                          </button>
                        ) : (
                          <span className="profile-readonly">
                            {['Rejected', 'Completed', 'Failed'].includes(campaign.status) ? 'Aksi selesai' : 'Status tidak tersedia'}
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        {visible.length === 0 && <div className="empty-state">Tidak ada kampanye pada kategori ini.</div>}
        <p className="data-note">Menampilkan {visible.length} dari {campaigns.length} kampanye dari API</p>
      </section>
      {canReadResults && <CampaignResultsPanel token={token} campaigns={campaigns} canRecord={canPreviewAudience} />}
      {canPreviewAudience && <AudiencePreviewPanel token={token} />}
    </>
  )
}

function IdentityReviewPage({
  reviews,
  onResolve,
  onCreate,
  canResolve,
  userRoles,
  loading,
  error,
  onRetry,
}: {
  reviews: IdentityReview[]
  onResolve: (id: string, approved: boolean) => Promise<void>
  onCreate: (subject: string, candidates: string[], confidence: number, reason: string) => void
  canResolve: boolean
  userRoles: string[]
  loading: boolean
  error: string
  onRetry: () => void
}) {
  const [createOpen, setCreateOpen] = useState(false)
  const [statusFilter, setStatusFilter] = useState<'All' | 'Pending' | 'Approved' | 'Rejected'>('All')
  const [subject, setSubject] = useState('')
  const [candidates, setCandidates] = useState('')
  const [confidence, setConfidence] = useState('0.75')
  const [reason, setReason] = useState('')
  const [formError, setFormError] = useState('')
  const [resolvingId, setResolvingId] = useState<string | null>(null)

  async function handleResolve(id: string, approved: boolean) {
    if (resolvingId) return
    setResolvingId(id)
    try {
      await onResolve(id, approved)
    } finally {
      setResolvingId((current) => (current === id ? null : current))
    }
  }

  const visible = statusFilter === 'All' ? reviews : reviews.filter((r) => r.status === statusFilter)
  const roleDisplay = userRoles.length ? userRoles.join(', ') : 'tidak diketahui'
  const statusLabels: Record<'All' | 'Pending' | 'Approved' | 'Rejected', string> = {
    All: 'Semua',
    Pending: 'Menunggu',
    Approved: 'Disetujui',
    Rejected: 'Ditolak',
  }

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const candidateList = candidates
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean)
    if (!subject.trim() || !candidateList.length || reason.trim().length < 5) {
      setFormError('Isi referensi utama, minimal satu kandidat, dan alasan minimal 5 karakter.')
      return
    }
    setFormError('')
    onCreate(subject.trim(), candidateList, Number(confidence), reason.trim())
    setSubject('')
    setCandidates('')
    setReason('')
    setCreateOpen(false)
  }

  return (
    <>
      <PageHeading
        eyebrow="CEK KECOCOKAN IDENTITAS"
        title="Cek Kecocokan Identitas"
        subtitle="Cek manual untuk pelanggan yang datanya mungkin sama, tapi sistem belum yakin."
        action={
          canResolve && (
            <button className="button button-primary" onClick={() => setCreateOpen((open) => !open)}>
              <Plus size={15} /> Tambah kasus
            </button>
          )
        }
      />

      {!canResolve ? (
        <div className="notice-banner" role="status">
          <ShieldCheck size={18} />
          <div>
            <b>Akses terbatas</b>
            <p>Antrean ini hanya bisa dibuka admin atau operator. Peran Anda: {roleDisplay}.</p>
          </div>
        </div>
      ) : (
        <>
          <IdentityReviewQueuePanel />
          <GoldenIdentityApproval />
          {createOpen && (
            <form className="panel inline-form-panel" onSubmit={submit}>
              <div className="form-grid-2">
                <label className="field-label">
                  Referensi utama
                  <input required value={subject} onChange={(event) => setSubject(event.target.value)} placeholder="CRM-883104" />
                </label>
                <label className="field-label">
                  Kandidat, pisahkan dengan koma
                  <input
                    required
                    value={candidates}
                    onChange={(event) => setCandidates(event.target.value)}
                    placeholder="POS-440218, APP-103338"
                  />
                </label>
                <label className="field-label">
                  Confidence (0–1)
                  <input
                    required
                    type="number"
                    min="0"
                    max="1"
                    step="0.01"
                    value={confidence}
                    onChange={(event) => setConfidence(event.target.value)}
                  />
                </label>
                <label className="field-label">
                  Alasan flagging
                  <input
                    required
                    minLength={5}
                    value={reason}
                    onChange={(event) => setReason(event.target.value)}
                    placeholder="Contoh: nomor sama, kode member berbeda"
                  />
                </label>
              </div>
              {formError && (
                <p className="field-error" style={{ marginTop: 12 }}>
                  {formError}
                </p>
              )}
              <div className="form-actions-end">
                <button className="button button-secondary" type="button" onClick={() => setCreateOpen(false)}>
                  Batal
                </button>
                <button className="button button-primary" type="submit">
                  Masukkan ke antrean
                </button>
              </div>
            </form>
          )}

          <div className="campaign-toolbar">
            <div className="filter-tabs" role="tablist" aria-label="Filter status cek kecocokan identitas">
              {(['All', 'Pending', 'Approved', 'Rejected'] as const).map((status) => (
                <button
                  key={status}
                  type="button"
                  role="tab"
                  aria-selected={statusFilter === status}
                  className={statusFilter === status ? 'selected' : ''}
                  onClick={() => setStatusFilter(status)}
                >
                  {statusLabels[status]} (
                  {status === 'All' ? reviews.length : reviews.filter((r) => r.status === status).length})
                </button>
              ))}
            </div>
          </div>

          {loading ? (
            <div className="empty-state" role="status" style={{ marginTop: 14 }}>
              Memuat antrean cek kecocokan identitas…
            </div>
          ) : error ? (
            <div className="api-alert" role="alert" style={{ marginTop: 14 }}>
              <span>{error}</span>
              <button type="button" className="button button-secondary" onClick={onRetry}>
                Coba lagi
              </button>
            </div>
          ) : visible.length > 0 ? (
            <div className="card-grid">
              {visible.map((r) => (
                <article className="panel review-card" key={r.id}>
                  <div className="card-top-row">
                    <div>
                      <small>{r.id}</small>
                      <h3>{r.subject}</h3>
                    </div>
                    <span className={`status-badge status-${r.status.toLowerCase()}`}>
                      <i />
                      {statusLabels[r.status]}
                    </span>
                  </div>

                  <div>
                    <div className="bar-stat-head" style={{ marginBottom: 6 }}>
                      <span>Tingkat Kecocokan</span>
                      <b>{Math.round(r.confidence * 100)}%</b>
                    </div>
                    <div className="progress-track">
                      <div className="progress-fill" style={{ width: `${Math.round(r.confidence * 100)}%` }} />
                    </div>
                  </div>

                  <div className="reason-callout">
                    <AlertTriangle size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                    <b>Alasan dicek:</b> {r.reason}
                  </div>

                  <div>
                    <div className="panel-kicker" style={{ marginBottom: 6 }}>
                      KANDIDAT PROFIL COCOK
                    </div>
                    <div className="chip-row">
                      {r.candidates.map((c, i) => (
                        <span className="tag-chip" key={i}>
                          <GitBranch size={12} style={{ marginRight: 5 }} />
                          {c}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div className="card-footer-actions">
                    {r.status === 'Pending' ? (
                      <>
                        <button
                          className="button button-secondary"
                          disabled={resolvingId === r.id}
                          onClick={() => void handleResolve(r.id, false)}
                        >
                          <X size={15} /> {resolvingId === r.id ? 'Menyimpan…' : 'Tolak Gabung Identitas'}
                        </button>
                        <button
                          className="button button-primary"
                          disabled={resolvingId === r.id}
                          onClick={() => void handleResolve(r.id, true)}
                        >
                          <Check size={15} /> {resolvingId === r.id ? 'Menyimpan…' : 'Setujui Digabungkan'}
                        </button>
                      </>
                    ) : (
                      <span className="profile-readonly">
                        <Check size={14} /> Pemeriksaan identitas telah diselesaikan
                      </span>
                    )}
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <div className="empty-state" style={{ marginTop: 14 }}>
              {reviews.length ? 'Tidak ada kasus pada filter status ini.' : 'Tidak ada kecocokan yang perlu dicek saat ini.'}
            </div>
          )}
        </>
      )}
    </>
  )
}

function DecisionPage({
  decisions,
  summary,
  onOverride,
  customers: customerRows,
  onEvaluate,
  onCreateCampaignFromDecision,
  canCreate,
  canOverride,
  canManageCampaigns,
}: {
  decisions: Decision[]
  summary: ApiDecisionsSummary | null
  onOverride: (id: string, selected: string, reason: string) => void
  customers: Customer[]
  onEvaluate: (customerId: number) => void
  onCreateCampaignFromDecision: (decisionId: number) => void
  canCreate: boolean
  canOverride: boolean
  canManageCampaigns: boolean
}) {
  const [selectedDecision, setSelectedDecision] = useState<Decision | null>(null)
  const [customAction, setCustomAction] = useState('')
  const [reason, setReason] = useState('')
  const [evaluationCustomerId, setEvaluationCustomerId] = useState('')
  const [evaluating, setEvaluating] = useState(false)
  const [copiedId, setCopiedId] = useState<string | null>(null)
  const [statusFilter, setStatusFilter] = useState<'All' | 'Proposed' | 'Overridden' | 'Evaluated'>('All')

  useEffect(() => {
    if (!selectedDecision) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setSelectedDecision(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [selectedDecision])

  const visible = statusFilter === 'All' ? decisions : decisions.filter((d) => d.status === statusFilter)
  const tabLabels: Record<'All' | 'Proposed' | 'Overridden' | 'Evaluated', string> = {
    All: 'Semua',
    Proposed: 'Diusulkan',
    Overridden: 'Diubah manual',
    Evaluated: 'Tidak ada tindakan',
  }

  async function copyGoldenId(decisionId: string, fullGoldenId: string) {
    try {
      await navigator.clipboard.writeText(fullGoldenId)
      setCopiedId(decisionId)
      window.setTimeout(() => {
        setCopiedId((current) => (current === decisionId ? null : current))
      }, 2000)
    } catch {
      setCopiedId(null)
    }
  }

  function handleOverrideSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedDecision || !customAction.trim() || !reason.trim()) return
    onOverride(selectedDecision.id, customAction.trim(), reason.trim())
    setSelectedDecision(null)
    setCustomAction('')
    setReason('')
  }

  return (
    <>
      <PageHeading
        eyebrow="REKOMENDASI TINDAKAN BERIKUTNYA (NBA)"
        title="Rekomendasi Tindakan Berikutnya"
        subtitle="Saran tindakan terbaik untuk tiap pelanggan (NBA, Next Best Action). Anda bisa menyetujui atau mengubahnya, dan semua perubahan tercatat."
      />

      {summary && <DecisionSummaryStrip summary={summary} />}

      {canCreate && (
        <form
          className="panel inline-form-panel"
          onSubmit={async (event) => {
            event.preventDefault()
            if (evaluating) return
            const customerId = Number(evaluationCustomerId)
            if (!customerId || customerId < 1) return
            setEvaluating(true)
            try {
              await onEvaluate(customerId)
            } finally {
              setEvaluating(false)
            }
          }}
        >
          <div className="panel-heading" style={{ marginBottom: 10 }}>
            <div>
              <span className="panel-kicker">EVALUASI PERSISTEN · NBA ENGINE</span>
              <h2>Cek rekomendasi pelanggan</h2>
            </div>
          </div>
          <p className="data-note" style={{ marginTop: 0, marginBottom: 12 }}>
            Jika data pelanggan belum lengkap, sistem tidak membuat saran dan mencatat alasannya.
          </p>
          <div className="form-grid-2" style={{ alignItems: 'end' }}>
            <label className="field-label">
              Pelanggan
              <select required value={evaluationCustomerId} onChange={(event) => setEvaluationCustomerId(event.target.value)}>
                <option value="">Pilih pelanggan</option>
                {customerRows.map((customer) => {
                  const sameNameCode = customer.name.trim().toLowerCase() === customer.id.trim().toLowerCase()
                  return (
                    <option key={customer.apiId} value={customer.apiId}>
                      {sameNameCode ? customer.name : `${customer.name} · ${customer.id}`}
                    </option>
                  )
                })}
              </select>
            </label>
            <div>
              <button className="button button-primary" type="submit" disabled={evaluating || !customerRows.length}>
                {evaluating ? 'Memeriksa…' : 'Cek rekomendasi'}
              </button>
            </div>
          </div>
        </form>
      )}

      <div className="campaign-toolbar">
        <div className="filter-tabs" role="tablist" aria-label="Filter status rekomendasi tindakan">
          {(['All', 'Proposed', 'Overridden', 'Evaluated'] as const).map((status) => (
            <button
              key={status}
              type="button"
              role="tab"
              aria-selected={statusFilter === status}
              className={statusFilter === status ? 'selected' : ''}
              onClick={() => setStatusFilter(status)}
            >
              {tabLabels[status]} (
              {status === 'All' ? decisions.length : decisions.filter((d) => d.status === status).length})
            </button>
          ))}
        </div>
      </div>

      <div className="card-grid">
        {visible.map((d) => {
          const reasonSummary = describeNbaReason(d)
          return (
            <article className="panel decision-card" key={d.id}>
              <div className="card-top-row">
                <div>
                  <small>{d.id}</small>
                  <h3>{d.customer}</h3>
                  {d.isSimulated && <SimulatedBadge />}
                </div>
                <span
                  className={`status-badge ${d.status === 'Overridden' ? 'status-overridden' : d.status === 'Evaluated' ? 'status-rejected' : 'status-proposed'}`}
                >
                  <i />
                  {d.status === 'Evaluated' ? 'Tidak ada tindakan' : d.status === 'Overridden' ? 'Diubah manual' : 'Diusulkan'}
                </span>
              </div>

              <div className="nba-box">
                <span className="panel-kicker">{d.status === 'Evaluated' ? 'Hasil evaluasi' : 'Saran tindakan'}</span>
                <div className="nba-text">
                  <Sparkles size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                  {d.recommendation === 'NO_ACTION' ? 'Tidak ada tindakan' : d.recommendation}
                </div>
                <div className="nba-kv">
                  <span className="golden-id-kv">
                    ID pelanggan terpadu:{' '}
                    {d.goldenCustomerId ? (
                      <>
                        <code title={d.goldenCustomerId}>{d.goldenCustomerId.slice(0, 8)}</code>
                        <button
                          type="button"
                          className="copy-inline-btn"
                          aria-label={`Salin ID pelanggan terpadu lengkap untuk ${d.customer}`}
                          onClick={() => void copyGoldenId(d.id, d.goldenCustomerId!)}
                        >
                          {copiedId === d.id ? <Check size={12} /> : <Copy size={12} />}
                          {copiedId === d.id ? 'Tersalin' : 'Salin'}
                        </button>
                      </>
                    ) : (
                      <b>Belum dipetakan</b>
                    )}
                  </span>
                  <span>
                    Perkiraan nilai: <b>{d.expectedValue === null ? 'belum ada' : d.expectedValue.toLocaleString('id-ID')}</b>
                  </span>
                  <span>
                    Versi model: <b>{d.modelVersion ?? 'belum dipilih'}</b>
                  </span>
                  <span>
                    Status pemeriksaan: <b>{formatModelReviewStatus(d.modelReviewStatus)}</b>
                  </span>
                </div>
                <small>
                  <b>Alasan:</b> {reasonSummary}
                </small>
                <small>
                  <b>Status skor:</b> {scoreServingStatus(d)}
                </small>
                {nbaReasonCodes(d).length > 0 && (
                  <ul className="nba-reason-codes" aria-label="Kode alasan dari API">
                    {nbaReasonCodes(d).map(({ code, label }) => (
                      <li key={code}>
                        <code>{code}</code> — {label}
                      </li>
                    ))}
                  </ul>
                )}
                {d.unavailableSources.length > 0 && <small>Sumber belum tersedia: {d.unavailableSources.join(', ')}</small>}
                {d.engineVersion && <small>Engine {d.engineVersion}</small>}
              </div>

              {d.status === 'Overridden' && (
                <div className="override-box">
                  <span className="panel-kicker">PERUBAHAN MANUAL</span>
                  <b style={{ display: 'block', marginTop: 4 }}>{d.selected}</b>
                  <small>Alasan: {d.reason}</small>
                </div>
              )}

              <div className="card-footer-actions">
                {canOverride && d.status === 'Proposed' && (
                  <button className="button button-secondary" onClick={() => setSelectedDecision(d)}>
                    <RotateCcw size={14} /> Ubah Manual (Override)
                  </button>
                )}
                {canManageCampaigns && ['Proposed', 'Overridden'].includes(d.status) && (
                  <button className="button button-primary" onClick={() => onCreateCampaignFromDecision(d.apiId)}>
                    <Plus size={14} /> Buat Kampanye
                  </button>
                )}
              </div>
            </article>
          )
        })}
      </div>

      {!visible.length && (
        <div className="empty-state" style={{ marginTop: 14 }}>
          {decisions.length ? 'Tidak ada keputusan pada filter ini.' : 'Belum ada hasil evaluasi NBA.'}
        </div>
      )}

      {selectedDecision && (
        <div
          className="modal-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setSelectedDecision(null)
          }}
        >
          <div className="modal-dialog modal-dialog-sm" role="dialog" aria-modal="true" aria-labelledby="override-title">
            <div className="builder-header" style={{ padding: '0 0 14px', marginBottom: 14 }}>
              <div>
                <span className="eyebrow">HUMAN OVERRIDE</span>
                <h2 id="override-title">Ubah proposal tindakan</h2>
                <small style={{ color: 'var(--text-secondary)' }}>{selectedDecision.customer}</small>
              </div>
              <button className="icon-button" aria-label="Tutup modal" onClick={() => setSelectedDecision(null)}>
                <X size={18} />
              </button>
            </div>
            <form onSubmit={handleOverrideSubmit} style={{ display: 'grid', gap: 14 }}>
              <label className="field-label">
                Proposal saat ini
                <input disabled value={selectedDecision.recommendation} />
              </label>
              <label className="field-label">
                Tindakan Override Baru (Manual Action)
                <input
                  required
                  placeholder="Tuliskan tindakan yang dipilih"
                  value={customAction}
                  onChange={(e) => setCustomAction(e.target.value)}
                />
              </label>
              <label className="field-label">
                Alasan &amp; Justifikasi Pengambilalihan (Mandatory Audit Reason)
                <textarea
                  required
                  rows={3}
                  placeholder="Jelaskan alasan bisnis pengambilalihan keputusan…"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </label>
              <div className="form-actions-end" style={{ marginTop: 4 }}>
                <button type="button" className="button button-secondary" onClick={() => setSelectedDecision(null)}>
                  Batal
                </button>
                <button type="submit" className="button button-primary">
                  Simpan Override
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </>
  )
}

function MonitoringPage({
  token,
  data: initialData,
  canTrace,
  metrics,
  forecast,
}: {
  token: string
  data: {
    drift: Array<Record<string, unknown>>
    campaign_measurements: Array<Record<string, unknown>>
    audit: Array<Record<string, unknown>>
    pipeline_runs: Array<Record<string, unknown>>
  }
  canTrace: boolean
  metrics: ApiMonitoringMetrics | null
  forecast: ApiForecast | null
}) {
  const [data, setData] = useState(initialData)
  const [monitoringLoading, setMonitoringLoading] = useState(false)
  const [monitoringError, setMonitoringError] = useState('')
  const [traceId, setTraceId] = useState('')
  const [tracing, setTracing] = useState(false)
  const [traceResult, setTraceResult] = useState<Record<string, unknown> | null>(null)
  const [traceError, setTraceError] = useState('')

  useEffect(() => {
    setData(initialData)
  }, [initialData])

  async function reloadMonitoring() {
    if (!token) return
    setMonitoringLoading(true)
    setMonitoringError('')
    try {
      setData(await api.monitoring(token))
    } catch (error) {
      setMonitoringError(error instanceof Error ? error.message : 'Gagal memuat data monitoring dari API.')
    } finally {
      setMonitoringLoading(false)
    }
  }

  async function executeTrace(correlationId: string) {
    if (!correlationId.trim()) return
    setTracing(true)
    setTraceError('')
    try {
      setTraceResult(await api.reconstruct(token, correlationId.trim()))
    } catch (error) {
      setTraceResult(null)
      setTraceError(error instanceof Error ? error.message : 'Trace tidak dapat direkonstruksi.')
    } finally {
      setTracing(false)
    }
  }

  function runTrace(e: React.FormEvent) {
    e.preventDefault()
    void executeTrace(traceId)
  }

  return (
    <>
      <PageHeading
        eyebrow="PEMANTAUAN & RIWAYAT AKTIVITAS"
        title="Pemantauan & Riwayat Aktivitas"
        subtitle="Pantau stabilitas model, hasil simulasi kampanye, catatan aktivitas terbaru, dan penelusuran jejak keputusan."
        action={
          <button
            type="button"
            className="button button-secondary"
            disabled={monitoringLoading}
            onClick={() => void reloadMonitoring()}
          >
            <RotateCcw size={15} /> {monitoringLoading ? 'Memuat…' : 'Muat ulang'}
          </button>
        }
      />

      <MonitoringMetricsPanel metrics={metrics} forecast={forecast} />

      <section className="monitoring-sections">
        {canTrace && (
          <article className="panel">
            <div className="panel-heading">
              <div>
                <span className="panel-kicker">PENELUSURAN BALIK AUDIT (AUDIT TRACE SLA &le; 5M)</span>
                <h2>Mengapa Hal Ini Terjadi? (Decision Reconstruction)</h2>
              </div>
            </div>

            <form onSubmit={runTrace} className="trace-search-row">
              <input
                value={traceId}
                onChange={(e) => setTraceId(e.target.value)}
                placeholder="Masukkan correlation_id workflow..."
                aria-label="Correlation ID"
              />
              <button type="submit" className="button button-primary" disabled={tracing}>
                {tracing ? 'Rekonstruksi…' : 'Jalankan Penelusuran Trace'}
              </button>
            </form>
            {traceError && <p className="field-error">{traceError}</p>}

            {traceResult && (
              <section className="trace-result-box" aria-label="Hasil rekonstruksi trace" style={{ display: 'grid', gap: 12, marginTop: 12 }}>
                <div className="override-box">
                  <div className="nba-kv">
                    <span>
                      Correlation ID: <code>{String(traceResult.correlation_id)}</code>
                    </span>
                    <span>
                      Jenis: <b>{String(traceResult.decision_type)}</b>
                    </span>
                    <span>
                      Waktu Rekonstruksi: <b>{Number(traceResult.reconstructed_in_seconds).toFixed(4)} detik</b>
                    </span>
                  </div>
                </div>
                {(traceResult.audit_events as Array<Record<string, unknown>>).map((s, index) => (
                  <div className="governance-trace-row" key={index}>
                    <time>{String(s.occurred_at)}</time>
                    <b>{String(s.event_type)}</b>
                    <span>
                      {String(s.method)} {String(s.path)}
                    </span>
                    <small>
                      Aktor: {String(s.actor_id ?? 'system')} · status {String(s.status_code)}
                    </small>
                  </div>
                ))}
                {!(traceResult.audit_events as Array<unknown>).length && (
                  <div className="empty-state">Tidak ada audit event untuk correlation ID ini.</div>
                )}
                <pre className="trace-output">
                  {JSON.stringify(
                    {
                      model_inputs: traceResult.model_inputs,
                      decision_output: traceResult.decision_output,
                      human_intervention: traceResult.human_intervention,
                    },
                    null,
                    2,
                  )}
                </pre>
              </section>
            )}
          </article>
        )}

        <article className="panel monitoring-card">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">MODEL DRIFT MONITORING (ML SCHEMAS)</span>
              <h2>Status Stabilitas Model (PSI Metrics)</h2>
            </div>
          </div>
          {monitoringLoading ? (
            <div className="empty-state monitoring-empty" role="status">
              Memuat metrik model drift dari API…
            </div>
          ) : monitoringError ? (
            <div className="api-alert monitoring-error" role="alert">
              <span>{monitoringError}</span>
              <button type="button" className="button button-secondary" onClick={() => void reloadMonitoring()}>
                Coba lagi
              </button>
            </div>
          ) : data.drift.length ? (
            <div className="data-table-wrap">
              <table className="campaign-table">
                <thead>
                  <tr>
                    <th>Nama model</th>
                    <th>Metrik</th>
                    <th>Nilai Terukur (PSI)</th>
                    <th>Ambang Batas</th>
                    <th>Status Kesehatan</th>
                  </tr>
                </thead>
                <tbody>
                  {data.drift.map((metric, index) => (
                    <tr key={`${metric.model}-${index}`}>
                      <td>
                        <b>{String(metric.model ?? '—')}</b>
                      </td>
                      <td>{String(metric.metric ?? '—')}</td>
                      <td>{metric.value == null ? '—' : String(metric.value)}</td>
                      <td>{metric.threshold == null ? '—' : String(metric.threshold)}</td>
                      <td>
                        <span className={`status-badge ${metric.status === 'healthy' ? 'status-live' : 'status-scheduled'}`}>
                          <i />
                          {String(metric.status ?? '—')}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty-state monitoring-empty">Belum ada metrik model drift dari API.</div>
          )}
        </article>

        <article className="panel monitoring-card">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">OBSERVED VS INCREMENTAL</span>
              <h2>Campaign measurement</h2>
            </div>
          </div>
          {monitoringLoading ? (
            <div className="empty-state monitoring-empty" role="status">
              Memuat hasil pengukuran campaign dari API…
            </div>
          ) : monitoringError ? (
            <div className="api-alert monitoring-error" role="alert">
              <span>{monitoringError}</span>
              <button type="button" className="button button-secondary" onClick={() => void reloadMonitoring()}>
                Coba lagi
              </button>
            </div>
          ) : data.campaign_measurements.length ? (
            <div className="data-table-wrap">
              <table className="campaign-table">
                <thead>
                  <tr>
                    <th>Campaign ID</th>
                    <th>Metric</th>
                    <th>Observed</th>
                    <th>Incremental</th>
                  </tr>
                </thead>
                <tbody>
                  {data.campaign_measurements.map((item, index) => (
                    <tr key={`${item.campaign_id}-${index}`}>
                      <td>{String(item.campaign_id ?? '—')}</td>
                      <td>{String(item.metric ?? '—')}</td>
                      <td>{formatMeasurementValue(item.observed, item.measurement_status ?? item.status)}</td>
                      <td>{formatMeasurementValue(item.incremental, item.measurement_status ?? item.status)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {data.campaign_measurements.some((item) => isAwaitingOutcomes(item.measurement_status ?? item.status)) && (
                <AttributionStatusNote status="AWAITING_OUTCOMES" />
              )}
            </div>
          ) : (
            <div className="empty-state monitoring-empty">
              Belum ada hasil kampanye untuk ditampilkan. Hasil muncul setelah simulasi kampanye selesai.
            </div>
          )}
        </article>

        <article className="panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">Catatan aktivitas</span>
              <h2>Aktivitas terbaru</h2>
            </div>
          </div>
          {data.audit.length || data.pipeline_runs.length ? (
            <div className="data-table-wrap">
              <div className="audit-table">
                <div className="audit-table-head">
                  <span>Aktivitas</span>
                  <span>Hasil</span>
                  <span>ID jejak</span>
                  <span>Jejak</span>
                </div>
                {data.audit.map((event, index) => {
                  const summary = describeAuditEvent(event)
                  const rawMethod = typeof event.method === 'string' ? event.method : ''
                  const rawPath = typeof event.path === 'string' ? event.path : ''
                  const rawType = typeof event.event_type === 'string' ? event.event_type : ''
                  const statusCode = event.status_code != null ? String(event.status_code) : '—'
                  const correlationId = event.correlation_id != null ? String(event.correlation_id) : '—'
                  return (
                    <div className="audit-table-row" key={`audit-${index}`}>
                      <div className="audit-activity-cell">
                        <b>{summary.label}</b>
                        <small>
                          {rawMethod && rawPath ? `${rawMethod} ${rawPath}` : rawType || 'event'} · {formatActualTimestamp(event.occurred_at)}
                        </small>
                      </div>
                      <div className="audit-outcome-cell">
                        <span className={`audit-status-badge ${summary.succeeded ? 'ok' : 'fail'}`}>
                          {summary.outcomeLabel}
                        </span>
                        <small>{statusCode}</small>
                      </div>
                      <code title={correlationId}>{correlationId}</code>
                      {canTrace ? (
                        <button
                          type="button"
                          className="button button-secondary"
                          aria-label={`Gunakan trace ${correlationId}`}
                          onClick={() => {
                            setTraceId(correlationId)
                            void executeTrace(correlationId)
                            window.scrollTo({ top: 0, behavior: 'smooth' })
                          }}
                        >
                          Trace
                        </button>
                      ) : (
                        <span className="profile-readonly">Akses terbatas</span>
                      )}
                    </div>
                  )
                })}
                {data.pipeline_runs.map((run, index) => (
                  <div className="audit-table-row" key={`pipeline-${index}`}>
                    <div className="audit-activity-cell">
                      <b>Eksekusi pipeline data</b>
                      <small>{formatActualTimestamp(run.started_at)}</small>
                    </div>
                    <div className="audit-outcome-cell">
                      <span className={`audit-status-badge ${String(run.status).toLowerCase() === 'failed' ? 'fail' : 'ok'}`}>
                        {String(run.status ?? '—')}
                      </span>
                    </div>
                    <code>{String(run.id ?? '—')}</code>
                    <small>{formatActualTimestamp(run.started_at)}</small>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="empty-state">Belum ada catatan aktivitas atau pipeline terbaru.</div>
          )}
        </article>
      </section>
    </>
  )
}

const SYNTHETIC_MODEL_LABEL = 'SINTETIS, bukan hasil model'

function modelUsagePermissionLabel(run: ApiModelPredictionRun): string {
  if (run.review_status === 'pending_review') return 'Pending review'
  if (run.review_status === 'rejected') return 'Ineligible: review rejected'
  if (run.review_status !== 'reviewed' || run.reviewed_by === null || run.reviewed_at === null) {
    return 'Ineligible: independent review incomplete'
  }
  if (run.usage_approved === true) return 'Usage permission granted'
  if (run.usage_approved === false) return 'Usage permission revoked'
  return 'Reviewed; permission not granted'
}

const DEMO_STAGES = ['validate', 'ingest', 'identity', 'publish'] as const

function DemoUploadPanel({ token }: { token: string }) {
  const [file, setFile] = useState<File | null>(null)
  const [running, setRunning] = useState(false)
  const pending = useRef(false)
  const [statuses, setStatuses] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)

  async function upload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || pending.current) return
    setError('')
    setDone(false)
    setStatuses({})
    if (file.name !== 'SINTETIS-demo100-20261205.zip' || file.size > 1024 * 1024) {
      setError('Pilih SINTETIS-demo100-20261205.zip, maksimal 1 MiB.')
      return
    }
    pending.current = true
    setRunning(true)
    let active = ''
    try {
      for (const stage of DEMO_STAGES) {
        active = stage
        setStatuses((current) => ({ ...current, [stage]: 'Memproses…' }))
        const result = await api.uploadDemoStage(token, stage, file)
        if (!['DONE', 'ALREADY_DONE'].includes(result.status)) throw new Error('Status tahap tidak dikenal.')
        setStatuses((current) => ({ ...current, [stage]: result.status }))
      }
      setDone(true)
    } catch (failure) {
      setStatuses((current) => ({ ...current, [active]: 'Gagal' }))
      setError(failure instanceof Error ? failure.message : 'Paket demo gagal diproses.')
    } finally {
      pending.current = false
      setRunning(false)
    }
  }

  return (
    <form className="panel" aria-label="Unggah paket demo" onSubmit={upload} style={{ display: 'grid', gap: 14 }}>
      <span className="panel-kicker">SINTETIS · ADMIN ONLY</span>
      <h2>Unggah paket demo</h2>
      <p className="data-note" id="demo-upload-help">
        Hanya SINTETIS-demo100-20261205.zip: 100 CRM, bukan data produksi. Identitas tetap PROVISIONAL;
        tidak memberi persetujuan identitas atau izin pakai skor. Biarkan halaman terbuka sampai selesai.
        Ulangi paket yang sama bila terputus; server memeriksa tahap yang sudah selesai.
      </p>
      <label className="field-label" htmlFor="demo-package">Paket demo ZIP</label>
      <input id="demo-package" type="file" accept=".zip,application/zip" disabled={running} aria-describedby="demo-upload-help" onChange={(event) => { setFile(event.target.files?.[0] ?? null); setDone(false); setStatuses({}); setError('') }} />
      <button className="button button-primary" type="submit" disabled={!file || running}>{running ? 'Memproses paket…' : 'Proses paket demo'}</button>
      <ol aria-label="Status tahap demo" aria-live="polite">
        {DEMO_STAGES.map((stage) => <li key={stage}>{stage}: {statuses[stage] ?? 'Menunggu'}</li>)}
      </ol>
      {error && <p className="field-error" role="alert">{error}</p>}
      {done && <p role="status">Paket siap. Gunakan “Buat skor dev sintetis” di bawah.</p>}
    </form>
  )
}

function ModelPredictionReviewPage({
  token,
  userId,
  canLinkIdentity,
  canDecideUsage,
}: {
  token: string
  userId: number
  canLinkIdentity: boolean
  canDecideUsage: boolean
}) {
  const [runs, setRuns] = useState<ApiModelPredictionRun[]>([])
  const [selectedRun, setSelectedRun] = useState<ApiModelPredictionRun | null>(null)
  const [records, setRecords] = useState<ApiModelPredictionRecord[]>([])
  const [totalRecords, setTotalRecords] = useState(0)
  const [manifestFile, setManifestFile] = useState<File | null>(null)
  const [recordsFile, setRecordsFile] = useState<File | null>(null)
  const [manifestFileError, setManifestFileError] = useState('')
  const [recordsFileError, setRecordsFileError] = useState('')
  const manifestInputRef = useRef<HTMLInputElement | null>(null)
  const recordsInputRef = useRef<HTMLInputElement | null>(null)

  function handleManifestSelect(file: File | null) {
    if (!file) {
      setManifestFile(null)
      setManifestFileError('')
      return
    }
    if (!file.name.toLowerCase().endsWith('.json')) {
      setManifestFile(null)
      setManifestFileError('Format file harus JSON (contoh: contract_manifest.json).')
      return
    }
    setManifestFileError('')
    setManifestFile(file)
  }

  function handleRecordsSelect(file: File | null) {
    if (!file) {
      setRecordsFile(null)
      setRecordsFileError('')
      return
    }
    const lower = file.name.toLowerCase()
    if (!lower.endsWith('.jsonl') && !lower.endsWith('.ndjson') && !lower.endsWith('.txt')) {
      setRecordsFile(null)
      setRecordsFileError('Format file harus JSONL (contoh: records.jsonl).')
      return
    }
    setRecordsFileError('')
    setRecordsFile(file)
  }
  const [reviewNote, setReviewNote] = useState('')
  const [usageNote, setUsageNote] = useState('')
  const [modelAuthorId, setModelAuthorId] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  const [runsLoading, setRunsLoading] = useState(true)
  const [recordsLoading, setRecordsLoading] = useState(false)
  const [runsLoadFailed, setRunsLoadFailed] = useState(false)
  const [recordsLoadFailed, setRecordsLoadFailed] = useState(false)
  // Demo package cutoff: docs/moses_data_ai/GENERATOR_REFRESH_20261205.md.
  const [scoreCutoff, setScoreCutoff] = useState('2026-12-05T23:59:59+07:00')
  const [scoreCreating, setScoreCreating] = useState(false)
  const scoreRequestPending = useRef(false)
  const [scoreError, setScoreError] = useState('')
  const [scoreNotice, setScoreNotice] = useState('')

  const usageGrantEligible = Boolean(
    selectedRun &&
      selectedRun.review_status === 'reviewed' &&
      selectedRun.reviewed_by !== null &&
      selectedRun.reviewed_at !== null &&
      selectedRun.reviewed_by !== selectedRun.submitted_by &&
      selectedRun.reviewed_by !== Number(modelAuthorId),
  )

  async function refreshRuns() {
    setRunsLoading(true)
    setRunsLoadFailed(false)
    try {
      setRuns(await api.modelPredictionRuns(token))
    } catch (failure) {
      setRunsLoadFailed(true)
      throw failure
    } finally {
      setRunsLoading(false)
    }
  }

  useEffect(() => {
    void refreshRuns().catch((failure) => setError(failure instanceof Error ? failure.message : 'Gagal memuat antrean model.'))
  }, [token])

  async function openRun(run: ApiModelPredictionRun) {
    setSelectedRun(run)
    setModelAuthorId(String(run.model_author ?? run.submitted_by ?? ''))
    setUsageNote('')
    setRecords([])
    setTotalRecords(run.record_count)
    setRecordsLoadFailed(false)
    setRecordsLoading(true)
    try {
      const page = await api.modelPredictionRecords(token, run.id)
      setRecords(page.records)
      setTotalRecords(page.total)
    } catch (failure) {
      setRecordsLoadFailed(true)
      setError(failure instanceof Error ? failure.message : 'Gagal memuat hasil model.')
    } finally {
      setRecordsLoading(false)
    }
  }

  async function importRun(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!manifestFile || !recordsFile) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const manifest = JSON.parse(await manifestFile.text()) as Record<string, unknown>
      const rawLines = (await recordsFile.text()).split(/\r?\n/).filter((line) => line.trim())
      const sourceRecords = rawLines.map((line) => JSON.parse(line) as Record<string, unknown>)
      const created = await api.importModelPredictionRun(token, manifest, sourceRecords)
      await refreshRuns()
      setManifestFile(null)
      setRecordsFile(null)
      event.currentTarget.reset()
      setNotice(`${created.record_count.toLocaleString('id-ID')} baris tersimpan untuk pemeriksaan independen.`)
      await openRun(created)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Berkas Moses tidak dapat diimpor.')
    } finally {
      setBusy(false)
    }
  }

  async function createScoreRun(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (scoreRequestPending.current) return
    const cutoff = scoreCutoff.trim()
    setScoreError('')
    setScoreNotice('')
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$/.test(cutoff) || Number.isNaN(Date.parse(cutoff))) {
      setScoreError('Cutoff harus ISO 8601 lengkap dengan zona waktu, contoh 2026-12-05T23:59:59+07:00.')
      return
    }
    scoreRequestPending.current = true
    setScoreCreating(true)
    try {
      const created = await api.createModelScoreRun(token, GENERATOR_BATCH_ID, cutoff)
      setScoreNotice(`Run #${created.id} dibuat dengan status menunggu review. Review independen tetap wajib; izin pakai tidak diberikan otomatis.`)
      await refreshRuns().catch(() => setScoreError('Run dibuat, tetapi daftar gagal dimuat ulang. Muat ulang halaman.'))
      await openRun(created)
    } catch (failure) {
      setScoreError(failure instanceof Error ? failure.message : 'Skor dev sintetis gagal dibuat.')
    } finally {
      scoreRequestPending.current = false
      setScoreCreating(false)
    }
  }

  async function loadMoreRecords() {
    if (!selectedRun || records.length >= totalRecords || loadingMore) return
    setLoadingMore(true)
    try {
      const page = await api.modelPredictionRecords(token, selectedRun.id, records.length)
      setRecords((current) => [...current, ...page.records])
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Gagal memuat baris berikutnya.')
    } finally {
      setLoadingMore(false)
    }
  }

  async function reviewRun(decision: 'reviewed' | 'rejected') {
    if (!selectedRun || reviewNote.trim().length < 5) return
    setBusy(true)
    setError('')
    try {
      const updated = await api.reviewModelPredictionRun(token, selectedRun.id, decision, reviewNote.trim())
      setSelectedRun(updated)
      setReviewNote('')
      await refreshRuns()
      setNotice(decision === 'reviewed' ? 'Pemeriksaan independen tercatat.' : 'Berkas ditandai untuk ditolak.')
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Pemeriksaan tidak dapat disimpan.')
    } finally {
      setBusy(false)
    }
  }

  async function decideUsage(approved: boolean) {
    if (!selectedRun) return
    const note = usageNote.trim()
    const authorId = Number(modelAuthorId)
    if (note.length < 1) {
      setError('Catatan izin pakai wajib diisi.')
      return
    }
    if (approved && (!usageGrantEligible || !Number.isInteger(authorId) || authorId < 1)) {
      setError('Run belum memenuhi syarat review independen untuk izin pakai.')
      return
    }
    const action = approved ? 'memberi izin pakai' : 'mencabut izin pakai'
    if (!window.confirm(`Konfirmasi ${action} untuk run #${selectedRun.id}?`)) return

    setBusy(true)
    setError('')
    setNotice('')
    try {
      const updated = await api.decideModelPredictionUsage(
        token,
        selectedRun.id,
        approved,
        note,
        approved ? authorId : undefined,
      )
      setSelectedRun(updated)
      setRuns((current) => current.map((run) => (run.id === updated.id ? updated : run)))
      setUsageNote('')
      setNotice(
        approved
          ? `Server mencatat izin pakai untuk run #${updated.id}. Kesiapan NBA tetap perlu diperiksa per customer.`
          : `Server mencatat pencabutan izin untuk run #${updated.id}. Evaluasi NBA berikutnya diperlukan untuk memastikan status skor.`,
      )
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Keputusan izin pakai gagal disimpan.')
    } finally {
      setBusy(false)
    }
  }

  async function linkPredictionIdentity(record: ApiModelPredictionRecord) {
    if (!record.mapping_candidate) return
    setBusy(true)
    setError('')
    try {
      await api.linkGoldenIdentity(token, record.mapping_candidate.id, record.customer_id)
      if (selectedRun) await openRun(selectedRun)
      setNotice(`Golden ID berhasil ditautkan ke ${record.mapping_candidate.customer_code} berdasarkan source identity yang cocok.`)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Golden ID tidak dapat ditautkan.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeading
        eyebrow="TINJAU HASIL MODEL"
        title="Tinjau Hasil Model"
        subtitle="Unggah hasil prediksi, periksa oleh orang lain, lalu atur izin pemakaiannya."
      />
      <div className="notice-banner" role="status">
        <ShieldCheck size={18} />
        <div>
          <b>Hasil model baru dipakai untuk rekomendasi setelah admin memberi izin.</b>
          <p>
            Status “sudah ditinjau” mencatat pemeriksaan orang kedua saja; tidak otomatis mengaktifkan penggunaan skor di NBA. Skor hanya dipasangkan melalui Golden ID yang disetujui (D4).
          </p>
        </div>
      </div>

      <section className="model-review-layout">
        <div className="model-review-column">
          {canDecideUsage && <DemoUploadPanel token={token} />}
          <form className="panel" aria-label="Skor dev sintetis" onSubmit={createScoreRun} style={{ display: 'grid', gap: 14 }}>
            <span className="panel-kicker">SINTETIS · DEVELOPMENT ONLY</span>
            <h2>Buat skor dev sintetis</h2>
            <p className="data-note" id="score-dev-help">
              Maksimal 100 customer dari batch generator, bukan data produksi. CLV belum tersedia / SCHEMA_PARTIAL.
              Review independen dan izin pakai tetap diperlukan; run ini tidak otomatis siap untuk NBA.
            </p>
            <label className="field-label" htmlFor="score-source-batch">Batch generator</label>
            <input id="score-source-batch" value={GENERATOR_BATCH_ID} readOnly aria-describedby="score-dev-help" />
            <label className="field-label" htmlFor="score-cutoff">Cutoff skor (ISO 8601 dengan zona waktu)</label>
            <input id="score-cutoff" value={scoreCutoff} onChange={(event) => setScoreCutoff(event.target.value)} required disabled={scoreCreating} aria-describedby="score-dev-help" />
            <button className="button button-primary" type="submit" disabled={busy || scoreCreating}>
              {scoreCreating ? 'Membuat skor…' : 'Buat skor dev sintetis'}
            </button>
            {scoreError && <p className="field-error" role="alert">{scoreError}</p>}
            {scoreNotice && <p role="status">{scoreNotice}</p>}
          </form>
          <form className="panel" onSubmit={importRun} style={{ display: 'grid', gap: 14 }}>
            <span className="panel-kicker">UNGGAH HASIL MODEL</span>
            <h2 style={{ margin: 0, fontFamily: 'var(--font-display)', fontSize: 17 }}>Unggah hasil prediksi</h2>
            <p className="data-note" style={{ margin: 0 }}>
              Pilih dua file hasil dari model: file ringkasan dan file data prediksi.
            </p>

            <div className={`file-picker-card ${manifestFile ? 'selected' : ''} ${manifestFileError ? 'invalid' : ''}`}>
              <div className="file-picker-head">
                <label className="field-label" htmlFor="manifest-file-input" style={{ margin: 0 }}>
                  File Ringkasan
                </label>
                <small className="file-picker-helper">
                  Format yang diharapkan: <code>contract_manifest.json</code>
                </small>
              </div>
              <input
                ref={manifestInputRef}
                id="manifest-file-input"
                className="sr-only-file-input"
                type="file"
                accept="application/json,.json"
                onChange={(event) => handleManifestSelect(event.target.files?.[0] ?? null)}
              />
              <div className="file-picker-body">
                <span className="file-picker-icon" aria-hidden="true">
                  {manifestFile ? <FileCheck2 size={18} /> : <Upload size={18} />}
                </span>
                <div className="file-picker-meta">
                  {manifestFile ? (
                    <>
                      <strong className="file-picker-name">{manifestFile.name}</strong>
                      <small>{(manifestFile.size / 1024).toFixed(1)} KB · Siap diunggah</small>
                    </>
                  ) : (
                    <>
                      <span>Belum ada file dipilih</span>
                      <small>Pilih file ringkasan (.json)</small>
                    </>
                  )}
                </div>
                <button
                  type="button"
                  className="button button-secondary file-picker-btn"
                  onClick={() => manifestInputRef.current?.click()}
                >
                  {manifestFile ? 'Ganti File' : 'Pilih File'}
                </button>
              </div>
              {manifestFileError && (
                <p className="field-error" role="alert" style={{ margin: '4px 0 0' }}>
                  {manifestFileError}
                </p>
              )}
            </div>

            <div className={`file-picker-card ${recordsFile ? 'selected' : ''} ${recordsFileError ? 'invalid' : ''}`}>
              <div className="file-picker-head">
                <label className="field-label" htmlFor="records-file-input" style={{ margin: 0 }}>
                  File data prediksi
                </label>
                <small className="file-picker-helper">
                  Format yang diharapkan: <code>records.jsonl</code>
                </small>
              </div>
              <input
                ref={recordsInputRef}
                id="records-file-input"
                className="sr-only-file-input"
                type="file"
                accept="application/x-ndjson,.jsonl,.txt"
                onChange={(event) => handleRecordsSelect(event.target.files?.[0] ?? null)}
              />
              <div className="file-picker-body">
                <span className="file-picker-icon" aria-hidden="true">
                  {recordsFile ? <FileCheck2 size={18} /> : <Upload size={18} />}
                </span>
                <div className="file-picker-meta">
                  {recordsFile ? (
                    <>
                      <strong className="file-picker-name">{recordsFile.name}</strong>
                      <small>{(recordsFile.size / 1024).toFixed(1)} KB · Siap diunggah</small>
                    </>
                  ) : (
                    <>
                      <span>Belum ada file dipilih</span>
                      <small>Pilih file data prediksi (.jsonl)</small>
                    </>
                  )}
                </div>
                <button
                  type="button"
                  className="button button-secondary file-picker-btn"
                  onClick={() => recordsInputRef.current?.click()}
                >
                  {recordsFile ? 'Ganti File' : 'Pilih File'}
                </button>
              </div>
              {recordsFileError && (
                <p className="field-error" role="alert" style={{ margin: '4px 0 0' }}>
                  {recordsFileError}
                </p>
              )}
            </div>

            <button className="button button-primary" type="submit" disabled={busy || !manifestFile || !recordsFile}>
              {busy ? 'Menyimpan…' : 'Simpan untuk ditinjau'}
            </button>
          </form>

          <section className="panel">
            <div className="panel-heading">
              <div>
                <span className="panel-kicker">VERSI &amp; REVIEW</span>
                <h2>Artefak tersimpan ({runs.length})</h2>
              </div>
            </div>
            {runsLoading && (
              <div className="empty-state" role="status">
                Memuat daftar hasil model…
              </div>
            )}
            {!runsLoading && runsLoadFailed && (
              <div className="empty-state" role="alert">
                Daftar hasil model gagal dimuat. Coba muat ulang halaman.
              </div>
            )}
            {!runsLoading && !runsLoadFailed && !runs.length && (
              <div className="empty-state">Belum ada hasil model yang diunggah.</div>
            )}
            <div className="model-run-list">
              {runs.map((run) => (
                <button
                  className={`model-run-row ${selectedRun?.id === run.id ? 'selected' : ''}`}
                  key={run.id}
                  onClick={() => void openRun(run)}
                >
                  <span className="model-run-icon">
                    <ChartNoAxesCombined size={17} />
                  </span>
                  <span className="model-run-copy">
                    <b>{run.model_version}</b>
                    <small>
                      Run #{run.id} · {run.prediction_type} · {run.record_count.toLocaleString('id-ID')} baris ·{' '}
                      {modelUsagePermissionLabel(run)}
                    </small>
                  </span>
                  <span className={`model-review-status ${run.review_status}`}>
                    {run.review_status === 'pending_review'
                      ? 'Menunggu review'
                      : run.review_status === 'reviewed'
                        ? 'Sudah ditinjau'
                        : 'Ditolak'}
                  </span>
                </button>
              ))}
            </div>
          </section>
        </div>

        <div className="model-review-column">
          {selectedRun ? (
            <section className="panel">
              <div className="panel-heading">
                <div>
                  <span className="panel-kicker">
                    RUN #{selectedRun.id} · VERSI {selectedRun.model_version}
                  </span>
                  <h2>Baris prediksi</h2>
                </div>
                <span className="model-review-status">DEVELOPMENT · NON-SERVING</span>
              </div>

              {selectedRun.manifest.synthetic_label === SYNTHETIC_MODEL_LABEL && (
                <p className="synthetic-score-label" role="note">
                  {SYNTHETIC_MODEL_LABEL}
                </p>
              )}

              <div className="model-lineage-grid">
                <div>
                  <small>Fitur</small>
                  <b>{selectedRun.feature_set_version}</b>
                </div>
                <div>
                  <small>Label</small>
                  <b>{selectedRun.label_version}</b>
                </div>
                <div>
                  <small>Produser</small>
                  <b>{selectedRun.producer_version}</b>
                </div>
                <div>
                  <small>Checksum manifest</small>
                  <code>{selectedRun.manifest_hash.slice(0, 16)}…</code>
                </div>
              </div>

              <section className="model-usage-panel" aria-label="Usage permission">
                <div className="panel-heading" style={{ marginBottom: 4 }}>
                  <div>
                    <span className="panel-kicker">USAGE PERMISSION</span>
                    <h2>{modelUsagePermissionLabel(selectedRun)}</h2>
                  </div>
                  <span className="model-review-status">
                    {selectedRun.usage_approved === true ? 'GRANTED' : selectedRun.usage_approved === false ? 'REVOKED' : 'NOT GRANTED'}
                  </span>
                </div>

                <dl className="model-usage-details">
                  <div>
                    <dt>Review status</dt>
                    <dd>{selectedRun.review_status}</dd>
                  </div>
                  <div>
                    <dt>Run ID</dt>
                    <dd>#{selectedRun.id}</dd>
                  </div>
                  <div>
                    <dt>Reviewer</dt>
                    <dd>{selectedRun.reviewed_by === null ? 'Belum ada' : `#${selectedRun.reviewed_by}`}</dd>
                  </div>
                  <div>
                    <dt>Model author</dt>
                    <dd>{selectedRun.model_author === null ? 'Belum ditetapkan' : `#${selectedRun.model_author}`}</dd>
                  </div>
                  <div>
                    <dt>Permission actor</dt>
                    <dd>{selectedRun.usage_decided_by === null ? 'Belum ada' : `#${selectedRun.usage_decided_by}`}</dd>
                  </div>
                  <div>
                    <dt>Permission note</dt>
                    <dd>{selectedRun.usage_note ?? 'Belum ada'}</dd>
                  </div>
                  <div>
                    <dt>Serving readiness</dt>
                    <dd>
                      {selectedRun.serving_ready === null
                        ? 'Belum dievaluasi per customer'
                        : selectedRun.serving_ready
                          ? 'Ready'
                          : 'Not ready'}
                    </dd>
                  </div>
                </dl>

                {selectedRun.usage_approved === true && (
                  <p className="model-usage-limitation">
                    Izin run aktif. Ini tidak membuktikan score siap dipakai NBA; status harus dievaluasi per customer.
                  </p>
                )}
                {selectedRun.usage_approved === false && (
                  <p className="model-usage-limitation">
                    Izin run dicabut oleh server. Evaluasi NBA berikutnya diperlukan untuk memastikan status score.
                  </p>
                )}

                {canDecideUsage && selectedRun.usage_approved !== true && usageGrantEligible && (
                  <>
                    <label className="field-label">
                      ID pengguna model author
                      <input
                        aria-label="ID pengguna model author"
                        type="number"
                        min="1"
                        step="1"
                        value={modelAuthorId}
                        onChange={(event) => setModelAuthorId(event.target.value)}
                      />
                    </label>
                    <label className="field-label">
                      Catatan izin pakai
                      <textarea
                        aria-label="Catatan izin pakai"
                        rows={2}
                        maxLength={2000}
                        value={usageNote}
                        onChange={(event) => setUsageNote(event.target.value)}
                        placeholder="Catat alasan dan batas penggunaan demo sintetis."
                      />
                    </label>
                    <button
                      className="button button-primary"
                      disabled={busy || !usageNote.trim() || !Number.isInteger(Number(modelAuthorId)) || Number(modelAuthorId) < 1}
                      onClick={() => void decideUsage(true)}
                    >
                      Beri izin pakai
                    </button>
                  </>
                )}

                {canDecideUsage && selectedRun.usage_approved === true && (
                  <>
                    <label className="field-label">
                      Catatan pencabutan
                      <textarea
                        aria-label="Catatan izin pakai"
                        rows={2}
                        maxLength={2000}
                        value={usageNote}
                        onChange={(event) => setUsageNote(event.target.value)}
                        placeholder="Catat alasan pencabutan izin demo."
                      />
                    </label>
                    <button
                      className="button button-danger"
                      disabled={busy || !usageNote.trim()}
                      onClick={() => void decideUsage(false)}
                    >
                      Cabut izin pakai
                    </button>
                  </>
                )}

                {canDecideUsage && selectedRun.usage_approved !== true && !usageGrantEligible && (
                  <p role="status" style={{ margin: 0, fontSize: 12.5 }}>
                    Ineligible: diperlukan review selesai oleh orang lain yang berbeda dari submitter dan model author.
                  </p>
                )}
                {!canDecideUsage && (
                  <p role="status" style={{ margin: 0, fontSize: 12.5 }}>
                    Not authorized: actor ini tidak dapat memberi atau mencabut izin pakai. Server tetap menjadi sumber otorisasi.
                  </p>
                )}
              </section>

              {recordsLoading ? (
                <div className="empty-state" role="status">
                  Memuat baris prediksi…
                </div>
              ) : recordsLoadFailed ? (
                <div className="empty-state" role="alert">
                  Baris prediksi gagal dimuat. Pilih ulang artefak atau muat ulang halaman.
                </div>
              ) : records.length ? (
                <div className="data-table-wrap">
                  <table className="model-score-table" style={{ minWidth: 740 }}>
                    <thead>
                      <tr>
                        <th>Golden ID &amp; pelanggan aplikasi</th>
                        <th>Cutoff</th>
                        <th>Skor mentah</th>
                        <th>Status kontrak/review</th>
                        <th>Alasan prediksi</th>
                      </tr>
                    </thead>
                    <tbody>
                      {records.map((record) => {
                        const reasonDisplay = readReasonDisplay(record.source_record)
                        return (
                          <tr key={record.id}>
                            <td>
                              <code>{record.customer_id}</code>
                              <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 3 }}>
                                {record.application_customer
                                  ? `${record.application_customer.customer_code} · ${record.application_customer.full_name} · identity ${record.identity_status ?? 'tidak diketahui'}`
                                  : `Tidak dipetakan ke pelanggan NBA · identity ${record.identity_status ?? 'tidak ditemukan'}`}
                              </div>
                              {canLinkIdentity && record.mapping_candidate && (
                                <button
                                  className="button button-secondary"
                                  style={{ marginTop: 6, minHeight: 30, fontSize: 11.5 }}
                                  disabled={busy}
                                  onClick={() => void linkPredictionIdentity(record)}
                                >
                                  Tautkan ke {record.mapping_candidate.customer_code}
                                </button>
                              )}
                            </td>
                            <td>{record.cutoff_at}</td>
                            <td>
                              {record.score === null ? 'Kosong' : record.score.toFixed(4)}
                              {record.band && (
                                <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>Band usulan: {record.band}</div>
                              )}
                            </td>
                            <td>
                              {record.contract_status}
                              <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                                Run:{' '}
                                {selectedRun.review_status === 'reviewed'
                                  ? 'Sudah ditinjau'
                                  : selectedRun.review_status === 'rejected'
                                    ? 'Ditolak'
                                    : 'Menunggu review'}{' '}
                                · non-serving
                              </div>
                            </td>
                            <td>
                              {reasonDisplay ? (
                                <>
                                  {reasonDisplay.reasons.length ? (
                                    <ul className="model-reason-list">
                                      {reasonDisplay.reasons.map((item, index) => {
                                        const marker = reasonStageLabel(item.fill_stage, item.source)
                                        const label =
                                          typeof item.text === 'string' && item.text.trim()
                                            ? item.text
                                            : String(item.code ?? 'Alasan')
                                        return (
                                          <li key={`${String(item.code ?? 'reason')}-${index}`}>
                                            {label}
                                            {marker && <small> [{marker}]</small>}
                                          </li>
                                        )
                                      })}
                                    </ul>
                                  ) : (
                                    <span>Belum tersedia</span>
                                  )}
                                  {reasonDisplay.reasons_below_minimum && reasonDisplay.below_minimum_text && (
                                    <small>{reasonDisplay.below_minimum_text}</small>
                                  )}
                                </>
                              ) : record.reason_codes.length ? (
                                <ul className="model-reason-list">
                                  {record.reason_codes.map((reason, index) => (
                                    <li key={`${String(reason.code ?? 'reason')}-${index}`}>{explainPredictionReason(reason)}</li>
                                  ))}
                                </ul>
                              ) : (
                                'Belum tersedia'
                              )}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="empty-state">Tidak ada baris prediksi pada artefak ini.</div>
              )}

              <p className="data-note">
                Menampilkan {records.length.toLocaleString('id-ID')} dari {totalRecords.toLocaleString('id-ID')} baris. Skor mentah ditampilkan untuk review; output belum boleh digunakan untuk memilih pelanggan atau membuat NBA.
              </p>

              {records.length < totalRecords && (
                <button
                  className="button button-secondary"
                  style={{ marginTop: 10 }}
                  disabled={loadingMore}
                  onClick={() => void loadMoreRecords()}
                >
                  {loadingMore ? 'Memuat…' : 'Muat 100 baris berikutnya'}
                </button>
              )}

              <div className="model-review-form">
                <span className="panel-kicker">TINJAUAN INDEPENDEN</span>
                {selectedRun.review_status !== 'pending_review' ? (
                  <p style={{ margin: 0 }}>
                    Ditinjau oleh pengguna #{selectedRun.reviewed_by}. Catatan: {selectedRun.review_note}
                  </p>
                ) : selectedRun.submitted_by === userId ? (
                  <p style={{ margin: 0 }}>Run ini Anda kirim. Minta admin atau analis lain memeriksanya.</p>
                ) : (
                  <>
                    <label className="field-label">
                      Catatan pemeriksa
                      <textarea
                        rows={3}
                        minLength={5}
                        value={reviewNote}
                        onChange={(event) => setReviewNote(event.target.value)}
                        placeholder="Catat versi, kelengkapan alasan, dan temuan pemeriksaan."
                      />
                    </label>
                    <div className="model-review-actions">
                      <button
                        className="button button-danger"
                        disabled={busy || reviewNote.trim().length < 5}
                        onClick={() => void reviewRun('rejected')}
                      >
                        Tolak artefak
                      </button>
                      <button
                        className="button button-primary"
                        disabled={busy || reviewNote.trim().length < 5}
                        onClick={() => void reviewRun('reviewed')}
                      >
                        Catat sudah ditinjau
                      </button>
                    </div>
                    <small style={{ color: 'var(--text-muted)' }}>
                      “Sudah ditinjau” hanya mencatat pemeriksaan independen; status serving tetap nonaktif.
                    </small>
                  </>
                )}
              </div>
            </section>
          ) : (
            <div className="panel empty-state">Pilih hasil yang sudah diunggah, atau unggah file baru untuk mulai memeriksa.</div>
          )}
        </div>
      </section>

      {(error || notice) && (
        <div className={error ? 'api-alert model-page-alert' : 'sync-note model-page-alert'} role={error ? 'alert' : 'status'}>
          <span>{error || notice}</span>
          {error && (
            <button onClick={() => setError('')} aria-label="Tutup pesan">
              <X size={15} />
            </button>
          )}
        </div>
      )}
    </>
  )
}

function CampaignBuilder({
  customers,
  decisions,
  presetDecisionId,
  onClose,
  onSave,
}: {
  customers: Customer[]
  decisions: Decision[]
  presetDecisionId: number | null
  onClose: () => void
  onSave: (name: string, segment: string, channel: SimulatedChannel, nbaDecisionId: number | null) => void
}) {
  const availableDecisions = decisions.filter(
    (decision) =>
      ['Proposed', 'Overridden'].includes(decision.status) &&
      customers.some((customer) => customer.apiId === decision.customerApiId),
  )
  const initialDecision = presetDecisionId ? availableDecisions.find((d) => d.apiId === presetDecisionId) : undefined
  const initialCustomer = initialDecision && customers.find((c) => c.apiId === initialDecision.customerApiId)
  const segments = [...new Set(customers.map((customer) => customer.segment).filter(Boolean))]

  const [name, setName] = useState('')
  const [segment, setSegment] = useState(initialCustomer?.segment ?? segments[0] ?? '')
  const nbaDecisionId = initialDecision ? String(initialDecision.apiId) : ''
  const [channel, setChannel] = useState<SimulatedChannel>('email_sim')
  const [error, setError] = useState('')

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (name.trim().length < 3) {
      setError('Masukkan nama kampanye minimal 3 karakter.')
      return
    }
    if (!segment) {
      setError('Muat atau pilih segmen customer yang tersedia sebelum membuat campaign.')
      return
    }
    onSave(name.trim(), segment, channel, nbaDecisionId ? Number(nbaDecisionId) : null)
  }

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section className="builder-modal" role="dialog" aria-modal="true" aria-labelledby="builder-title">
        <div className="builder-header">
          <div>
            <span className="eyebrow">CAMPAIGN STUDIO</span>
            <h2 id="builder-title">Buat Kampanye Baru</h2>
          </div>
          <button className="icon-button" onClick={onClose} aria-label="Close campaign builder">
            <X size={19} />
          </button>
        </div>

        <form onSubmit={submit}>
          <div className="builder-body">
            <div className="builder-fields">
              <label className="field-label">
                Nama Kampanye
                <input
                  autoFocus
                  value={name}
                  onChange={(e) => {
                    setName(e.target.value)
                    setError('')
                  }}
                  placeholder="Nama kampanye"
                />
              </label>

              <label className="field-label">
                Target Segmen Pelanggan
                <select value={segment} onChange={(e) => setSegment(e.target.value)} disabled={Boolean(nbaDecisionId)}>
                  <option value="">Pilih segmen customer</option>
                  {segments.map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
              </label>

              <label className="field-label">
                Channel Delivery (Channel Simulator)
                <select value={channel} onChange={(e) => setChannel(e.target.value as SimulatedChannel)}>
                  <option value="email_sim">Email (email_sim)</option>
                  <option value="push_sim">Push (push_sim)</option>
                  <option value="sms_sim">SMS (sms_sim)</option>
                </select>
              </label>

              <p className="campaign-execution-note">
                Isi pesan dibuat setelah kampanye disimpan (tombol Kelola versi pesan), lalu disetujui pengguna lain
                sebelum diajukan.
              </p>

              {error && <p className="field-error">{error}</p>}
            </div>

            <aside className="builder-preview">
              <div className="preview-card">
                <span className="panel-kicker">RINGKASAN DRAF</span>
                <p style={{ margin: '8px 0 4px', fontWeight: 700, color: 'var(--text-primary)' }}>
                  {name || 'Belum diberi nama'}
                </p>
                <small style={{ color: 'var(--text-secondary)', display: 'block' }}>
                  Segmen: {segment || '—'} · Channel: {channel} (Simulator)
                </small>
              </div>
              <p className="data-note">
                <ShieldCheck size={14} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                Hanya simulasi; pesan tidak dikirim ke luar aplikasi dan persetujuan manusia tetap diperlukan.
              </p>
            </aside>
          </div>

          <div className="builder-footer">
            <button type="button" className="button button-secondary" onClick={onClose}>
              Batal
            </button>
            <button type="submit" className="button button-primary">
              <Check size={15} /> Simpan Draf Kampanye
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}

function LoadingScreen() {
  return (
    <main className="login-panel-wrap" style={{ minHeight: '100dvh' }}>
      <div className="login-panel loading-panel">
        <img src="/brand/vteki-logo-light.png" alt="V-TEKI" />
        <h1>V-TEKI Customer Intelligence</h1>
        <p>Memverifikasi sesi dan memuat data platform…</p>
        <div className="loading-line">
          <i />
        </div>
      </div>
    </main>
  )
}

function LoginScreen({
  onLogin,
  error,
}: {
  onLogin: (email: string, password: string) => Promise<void>
  error: string
}) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [loginError, setLoginError] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const emailInputRef = useRef<HTMLInputElement | null>(null)
  const passwordInputRef = useRef<HTMLInputElement | null>(null)

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return
    const resolvedEmail = (emailInputRef.current?.value ?? email).trim()
    const resolvedPassword = passwordInputRef.current?.value ?? password
    if (resolvedEmail !== email) setEmail(resolvedEmail)
    if (resolvedPassword !== password) setPassword(resolvedPassword)
    setSubmitting(true)
    setLoginError('')
    try {
      await onLogin(resolvedEmail, resolvedPassword)
    } catch (loginFailure) {
      setLoginError(loginFailure instanceof Error ? loginFailure.message : 'Login gagal.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="login-shell">
      <div className="login-aside">
        <div className="login-brand-plate">
          <img src="/brand/vteki-logo-trans.png" alt="V-TEKI — IT & Business Consulting" />
        </div>
        <div className="login-aside-copy">
          <small>V-TEKI · CUSTOMER INTELLIGENCE</small>
          <h1>Intelligence for the Real World.</h1>
          <p>
            Kelola profil Customer 360, evaluasi Next-Best-Action, tinjau model, dan telusuri audit keputusan dalam satu platform enterprise.
          </p>
        </div>
        <div className="login-aside-foot">
          <ShieldCheck size={15} /> Akses berbasis peran · Audit trail append-only aktif
        </div>
      </div>

      <div className="login-panel-wrap">
        <section className="login-panel">
          <div className="login-form-heading">
            <span className="eyebrow">RUANG KERJA AMAN</span>
            <h2>Masuk ke platform</h2>
            <p>Gunakan akun yang dibuat administrator untuk melanjutkan.</p>
          </div>
          <form name="login" method="post" action="/api/auth/login" autoComplete="on" onSubmit={submit}>
            <div className="field-label">
              <label htmlFor="login-email">Email</label>
              <input
                ref={emailInputRef}
                id="login-email"
                name="username"
                type="email"
                autoComplete="username"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="nama@organisasi.id"
              />
            </div>
            <div className="field-label">
              <label htmlFor="login-password">Kata sandi</label>
              <div className="password-control">
                <input
                  ref={passwordInputRef}
                  id="login-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                />
                <button
                  type="button"
                  className="password-toggle"
                  aria-label={showPassword ? 'Sembunyikan kata sandi' : 'Tampilkan kata sandi'}
                  onClick={() => setShowPassword((visible) => !visible)}
                >
                  {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>
            </div>
            {(loginError || error) && (
              <p className="field-error" role="alert">
                {loginError || error}
              </p>
            )}
            <button className="button button-primary login-submit" type="submit" disabled={submitting}>
              {submitting ? 'Memeriksa…' : 'Masuk'}
              <ArrowRight size={15} />
            </button>
          </form>
          <div className="login-security">
            <ShieldCheck size={15} />
            <span>Otorisasi server-side · Seluruh mutasi tercatat</span>
          </div>
        </section>
      </div>
    </main>
  )
}

function StatusBadge({ status }: { status: Campaign['status'] }) {
  return (
    <span className={`status-badge status-${status.toLowerCase().replace(' ', '-')}`}>
      <i />
      {CAMPAIGN_STATUS_LABELS[status] ?? status}
    </span>
  )
}

export default App
