import { useEffect, useRef, useState } from 'react'
import {
  Activity,
  AlertCircle,
  BarChart3,
  CalendarRange,
  Lock,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
} from 'lucide-react'
import { api, ApiError } from '../api'
import { GENERATOR_BATCH_ID } from '../generatorDataset'
import './SourceRevenueForecast.css'

// Response of GET /forecasts/revenue (api/source_revenue.py). Every number shown here
// comes from that response; nothing is fabricated, defaulted, or filled in on the client.
export type SourceRevenueForecast = {
  forecast_id: string
  label: 'FORECAST_ESTIMATE'
  scope: 'COMPANY'
  currency: 'IDR'
  revenue_basis: string
  horizon_months: number
  method: 'seasonal_naive' | 'moving_average_3'
  method_version: string
  input_window: { from: string; to: string; months_used: string[] }
  source: {
    source_batch_id: string; table: string; generator: string; as_of_date: string
    observation_from: string; observation_to: string; timezone: string
    transactions_sha256: string; rows_read: number; qualifying_transactions: number
  }
  monthly_history: Array<{ month: string; revenue: number | null; observation_status: 'COMPLETE' | 'PARTIAL' | 'NO_DATA' }>
  backtest: { kind: string; horizons: number[]; metrics: Array<{ method: string; points: number; mae: number | null; mape: number | null; max_abs_error: number | null }> }
  projections: Array<{ horizon: number; month: string; point_forecast: number; interval_low: number | null; interval_high: number | null }>
  segments: { status: string; reason: string }
  scenario: null
  limitations: string[]
}

const METHOD_LABEL: Record<SourceRevenueForecast['method'], string> = {
  seasonal_naive: 'Seasonal naive (nilai bulan yang sama tahun lalu)',
  moving_average_3: 'Rata-rata bergerak 3 bulan lengkap terakhir (datar, tanpa tren/musiman)',
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)
const isAmount = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v) && v >= 0
const isMonth = (v: unknown): v is string => typeof v === 'string' && /^\d{4}-(0[1-9]|1[0-2])$/.test(v)
const isText = (v: unknown): v is string => typeof v === 'string' && v.trim().length > 0

export function validateSourceForecast(value: unknown): SourceRevenueForecast {
  const bad = (): never => { throw new Error('Respons proyeksi tidak valid; tidak ada angka yang ditampilkan.') }
  if (!isRecord(value) || !isRecord(value.source) || !isRecord(value.input_window) || !isRecord(value.backtest)) return bad()
  const source = value.source
  if (value.label !== 'FORECAST_ESTIMATE' || value.scope !== 'COMPANY' || value.currency !== 'IDR') bad()
  if (source.source_batch_id !== GENERATOR_BATCH_ID) bad()
  if (!(value.method === 'seasonal_naive' || value.method === 'moving_average_3') || !isText(value.method_version)) bad()
  if (!isMonth(value.input_window.from) || !isMonth(value.input_window.to) ||
    !Array.isArray(value.input_window.months_used) || !value.input_window.months_used.every(isMonth)) bad()
  for (const key of ['generator', 'as_of_date', 'observation_from', 'observation_to', 'timezone', 'table']) if (!isText(source[key])) bad()
  if (!isAmount(source.rows_read) || !isAmount(source.qualifying_transactions)) bad()
  const history = value.monthly_history
  if (!Array.isArray(history) || history.length === 0 || !history.every((h) => isRecord(h) && isMonth(h.month) &&
    ['COMPLETE', 'PARTIAL', 'NO_DATA'].includes(String(h.observation_status)) &&
    (h.revenue === null || isAmount(h.revenue)) && (h.observation_status !== 'COMPLETE' || isAmount(h.revenue)) &&
    (h.observation_status !== 'NO_DATA' || h.revenue === null))) bad()
  const projections = value.projections
  if (!Array.isArray(projections) || projections.length < 1 || projections.length > 3 ||
    projections.length !== value.horizon_months || !projections.every((p) => isRecord(p) && isMonth(p.month) &&
      isAmount(p.point_forecast) && (p.interval_low === null || isAmount(p.interval_low)) &&
      (p.interval_high === null || isAmount(p.interval_high)))) bad()
  if (!Array.isArray(value.backtest.metrics) || !Array.isArray(value.limitations) || !value.limitations.every(isText) || value.limitations.length === 0) bad()
  if (!isRecord(value.segments) || value.scenario !== null) bad()
  return value as unknown as SourceRevenueForecast
}

export function forecastErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Sesi berakhir. Silakan masuk kembali.'
    if (error.status === 403) return 'Peran Anda tidak memiliki akses ke proyeksi pendapatan.'
    if (error.status === 404) return 'Data transaksi untuk batch generator ini tidak tersedia; proyeksi tidak dihitung.'
    if (error.kind === 'client_timeout') return 'Waktu permintaan proyeksi habis di klien sebelum server merespons (HTTP 408). Silakan coba lagi.'
    if (error.status === 408 || error.status === 504) return `Waktu permintaan proyeksi habis (HTTP ${error.status}). Server atau database mungkin sedang memulai ulang; silakan coba lagi.`
    if (error.status === 409) return error.message.startsWith('Insufficient history')
      ? 'Riwayat belum mencukupi untuk proyeksi (bulan yang hilang tidak diisi nol). Proyeksi tidak ditampilkan.'
      : 'Provenance batch tidak lengkap atau tidak konsisten. Proyeksi tidak ditampilkan.'
    if (error.status === 422) return 'Parameter proyeksi tidak valid.'
    if (error.status === 503) return 'Layanan database sementara sibuk saat memuat proyeksi (HTTP 503). Silakan coba lagi.'
    if (error.status === 0) return error.message
    return `Gagal memuat proyeksi (HTTP ${error.status}).`
  }
  return error instanceof Error && error.message.startsWith('Respons proyeksi') ? error.message : 'Gagal memuat proyeksi.'
}

const idr = (n: number) => new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(n)
const pct = (n: number) => `${(n * 100).toLocaleString('id-ID', { maximumFractionDigits: 1 })}%`

function idrCompact(n: number): string {
  if (n >= 1_000_000_000) return `${(n / 1_000_000_000).toLocaleString('id-ID', { maximumFractionDigits: 1 })}M`
  if (n >= 1_000_000) return `${(n / 1_000_000).toLocaleString('id-ID', { maximumFractionDigits: 1 })}Jt`
  if (n >= 1_000) return `${Math.round(n / 1_000)}Rb`
  return `${Math.round(n)}`
}

type SeriesPoint = {
  key: string
  month: string
  value: number | null
  kind: 'COMPLETE' | 'PARTIAL' | 'NO_DATA' | 'FORECAST'
  low?: number | null
  high?: number | null
}

function buildSeries(data: SourceRevenueForecast): SeriesPoint[] {
  return [
    ...data.monthly_history.map((h) => ({
      key: `${h.observation_status}-${h.month}`,
      month: h.month,
      value: h.revenue,
      kind: h.observation_status,
    })),
    ...data.projections.map((p) => ({
      key: `FORECAST-${p.month}`,
      month: p.month,
      value: p.point_forecast,
      kind: 'FORECAST' as const,
      low: p.interval_low,
      high: p.interval_high,
    })),
  ]
}

/* Chart 1: Actual vs Forecast Trend (Area + Line Chart with Backtest Interval Band) */
function ActualVsForecastTrendChart({ data }: { data: SourceRevenueForecast }) {
  const points = buildSeries(data)
  const maxVal = Math.max(1, ...points.map((p) => (p.high !== undefined && p.high !== null ? p.high : p.value ?? 0)))
  const padLeft = 56
  const padRight = 18
  const padTop = 16
  const padBottom = 30
  const plotW = 540
  const plotH = 180
  const width = padLeft + plotW + padRight
  const height = padTop + plotH + padBottom

  const xAt = (i: number) => (points.length <= 1 ? padLeft + plotW / 2 : padLeft + (i / (points.length - 1)) * plotW)
  const yAt = (v: number) => padTop + plotH - (v / maxVal) * plotH
  const ticks = [0, 0.25, 0.5, 0.75, 1]

  const completeCoords = points
    .map((p, i) => (p.kind === 'COMPLETE' && p.value !== null ? { i, x: xAt(i), y: yAt(p.value) } : null))
    .filter((c): c is { i: number; x: number; y: number } => c !== null)

  const observedLine = completeCoords.map((c, idx) => `${idx === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(' ')
  const observedArea = completeCoords.length >= 2
    ? `${observedLine} L ${completeCoords[completeCoords.length - 1].x.toFixed(1)} ${(padTop + plotH).toFixed(1)} L ${completeCoords[0].x.toFixed(1)} ${(padTop + plotH).toFixed(1)} Z`
    : ''

  const forecastCoords = points
    .map((p, i) => (p.kind === 'FORECAST' && p.value !== null ? { i, x: xAt(i), y: yAt(p.value), low: p.low, high: p.high } : null))
    .filter((c): c is { i: number; x: number; y: number; low: number | null | undefined; high: number | null | undefined } => c !== null)

  const bridgeStart = completeCoords.length > 0 ? completeCoords[completeCoords.length - 1] : null
  const forecastPathCoords = bridgeStart ? [{ x: bridgeStart.x, y: bridgeStart.y }, ...forecastCoords] : forecastCoords
  const forecastLine = forecastPathCoords.map((c, idx) => `${idx === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(' ')

  const bandPoints = forecastCoords.filter((c) => c.low !== null && c.low !== undefined && c.high !== null && c.high !== undefined)
  const bandPolygon = bandPoints.length >= 2
    ? [
        ...bandPoints.map((c) => `${c.x.toFixed(1)},${yAt(c.high!).toFixed(1)}`),
        ...[...bandPoints].reverse().map((c) => `${c.x.toFixed(1)},${yAt(c.low!).toFixed(1)}`),
      ].join(' ')
    : ''

  const labelStep = points.length > 10 ? 2 : 1

  return (
    <div className="vteki-forecast__chart-wrap">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        width={width}
        height={height}
        preserveAspectRatio="xMidYMid meet"
        role="img"
        aria-label="Grafik tren pendapatan aktual dibandingkan proyeksi baseline"
        className="vteki-forecast__svg"
      >
        <defs>
          <linearGradient id="vtekiObservedFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#051c2c" stopOpacity="0.16" />
            <stop offset="100%" stopColor="#051c2c" stopOpacity="0.01" />
          </linearGradient>
        </defs>

        {ticks.map((t) => {
          const val = maxVal * t
          const yPos = yAt(val)
          return (
            <g key={t}>
              <line
                x1={padLeft}
                y1={yPos}
                x2={padLeft + plotW}
                y2={yPos}
                stroke="#e5e7eb"
                strokeDasharray={t === 0 ? undefined : '3 3'}
              />
              <text x={padLeft - 8} y={yPos + 3.5} textAnchor="end" fontSize={10} fill="#5b6b79">
                {idrCompact(val)}
              </text>
            </g>
          )
        })}

        {observedArea && <path d={observedArea} fill="url(#vtekiObservedFill)" />}

        {bandPolygon && (
          <polygon points={bandPolygon} fill="#0e7c86" fillOpacity={0.14} stroke="#0e7c86" strokeOpacity={0.35} strokeWidth={1} />
        )}

        {observedLine && (
          <path d={observedLine} fill="none" stroke="#051c2c" strokeWidth={2.25} strokeLinejoin="round" strokeLinecap="round" />
        )}

        {forecastLine && (
          <path d={forecastLine} fill="none" stroke="#2251ff" strokeWidth={2.25} strokeDasharray="6 4" strokeLinejoin="round" strokeLinecap="round" />
        )}

        {points.map((p, i) => {
          const cx = xAt(i)
          const showTick = i % labelStep === 0 || i === points.length - 1
          return (
            <g key={p.key}>
              {p.value !== null && p.kind === 'COMPLETE' && (
                <circle cx={cx} cy={yAt(p.value)} r={3.5} fill="#051c2c" stroke="#ffffff" strokeWidth={1.5}>
                  <title>{`${p.month}: ${idr(p.value)} (teramati lengkap)`}</title>
                </circle>
              )}
              {p.value !== null && p.kind === 'PARTIAL' && (
                <circle cx={cx} cy={yAt(p.value)} r={4} fill="#fef6e6" stroke="#a8620b" strokeWidth={2}>
                  <title>{`${p.month}: ${idr(p.value)} (bulan parsial, tidak dipakai sebagai input)`}</title>
                </circle>
              )}
              {p.value !== null && p.kind === 'FORECAST' && (
                <rect
                  x={cx - 4}
                  y={yAt(p.value) - 4}
                  width={8}
                  height={8}
                  rx={1.5}
                  transform={`rotate(45 ${cx} ${yAt(p.value)})`}
                  fill="#2251ff"
                  stroke="#ffffff"
                  strokeWidth={1.5}
                >
                  <title>
                    {`${p.month}: ${idr(p.value)} (proyeksi${p.low !== null && p.low !== undefined && p.high !== null && p.high !== undefined ? `, rentang ${idr(p.low)} – ${idr(p.high)}` : ''})`}
                  </title>
                </rect>
              )}
              {showTick && (
                <text x={cx} y={padTop + plotH + 18} textAnchor="middle" fontSize={9.5} fill="#5b6b79">
                  {p.month.slice(2)}
                </text>
              )}
            </g>
          )
        })}
      </svg>
    </div>
  )
}

/* Chart 2: Monthly Revenue Breakdown & Forecast Bars (preserves E2E aria-label contract) */
function MonthlyBreakdownBarChart({ data }: { data: SourceRevenueForecast }) {
  const points = buildSeries(data)
  const maxVal = Math.max(1, ...points.map((p) => (p.high !== undefined && p.high !== null ? p.high : p.value ?? 0)))
  const padLeft = 56
  const padRight = 14
  const padTop = 16
  const padBottom = 30
  const plotW = 540
  const plotH = 180
  const width = padLeft + plotW + padRight
  const height = padTop + plotH + padBottom

  const step = plotW / points.length
  const barW = Math.max(8, Math.min(28, step * 0.62))
  const yAt = (v: number) => padTop + plotH - (v / maxVal) * plotH
  const ticks = [0, 0.25, 0.5, 0.75, 1]
  const labelStep = points.length > 10 ? 2 : 1

  return (
    <div className="vteki-forecast__chart-wrap">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        width={width}
        height={height}
        preserveAspectRatio="xMidYMid meet"
        role="img"
        aria-label="Grafik pendapatan bulanan teramati dan proyeksi"
        className="vteki-forecast__svg"
      >
        {ticks.map((t) => {
          const val = maxVal * t
          const yPos = yAt(val)
          return (
            <g key={t}>
              <line
                x1={padLeft}
                y1={yPos}
                x2={padLeft + plotW}
                y2={yPos}
                stroke="#e5e7eb"
                strokeDasharray={t === 0 ? undefined : '3 3'}
              />
              <text x={padLeft - 8} y={yPos + 3.5} textAnchor="end" fontSize={10} fill="#5b6b79">
                {idrCompact(val)}
              </text>
            </g>
          )
        })}

        {points.map((p, i) => {
          const x = padLeft + i * step + (step - barW) / 2
          const centerX = x + barW / 2
          const showTick = i % labelStep === 0 || i === points.length - 1
          if (p.value === null) {
            return (
              <g key={p.key}>
                <title>{`${p.month}: Tidak ada data (bukan nol)`}</title>
                <text x={centerX} y={padTop + plotH - 6} textAnchor="middle" fontSize={11} fill="#5b6b79">–</text>
                {showTick && (
                  <text x={centerX} y={padTop + plotH + 18} textAnchor="middle" fontSize={9.5} fill="#5b6b79">
                    {p.month.slice(2)}
                  </text>
                )}
              </g>
            )
          }

          const isForecast = p.kind === 'FORECAST'
          const isPartial = p.kind === 'PARTIAL'
          const barTop = yAt(p.value)
          const barHeight = Math.max(2, padTop + plotH - barTop)

          return (
            <g key={p.key}>
              <title>
                {`${p.month}: ${idr(p.value)}${isForecast ? ' (proyeksi)' : isPartial ? ' (bulan parsial)' : ' (teramati)'}`}
              </title>
              {isForecast && p.low !== null && p.low !== undefined && p.high !== null && p.high !== undefined && (
                <rect
                  x={x - 2}
                  y={yAt(p.high)}
                  width={barW + 4}
                  height={Math.max(2, yAt(p.low) - yAt(p.high))}
                  rx={3}
                  fill="#0e7c86"
                  fillOpacity={0.16}
                  stroke="#0e7c86"
                  strokeOpacity={0.35}
                />
              )}
              <rect
                x={x}
                y={barTop}
                width={barW}
                height={barHeight}
                rx={3}
                fill={isForecast ? '#2251ff' : isPartial ? '#f5b855' : '#051c2c'}
                fillOpacity={isForecast ? 0.14 : isPartial ? 0.45 : 0.88}
                stroke={isForecast ? '#2251ff' : isPartial ? '#a8620b' : 'none'}
                strokeWidth={isForecast || isPartial ? 1.5 : 0}
                strokeDasharray={isForecast ? '4 3' : undefined}
              />
              {showTick && (
                <text x={centerX} y={padTop + plotH + 18} textAnchor="middle" fontSize={9.5} fill="#5b6b79">
                  {p.month.slice(2)}
                </text>
              )}
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export function SourceRevenueForecastPanel({ token, canRead, onSessionExpired }: {
  token: string
  canRead: boolean
  onSessionExpired: (forToken: string) => void
}) {
  const [state, setState] = useState<{ token: string; data?: SourceRevenueForecast; error?: string; loading?: boolean } | null>(null)
  const [attempt, setAttempt] = useState(0)
  const expired = useRef(onSessionExpired)
  expired.current = onSessionExpired

  useEffect(() => {
    if (!canRead) return
    let active = true
    setState((prev) =>
      prev && prev.token === token && prev.data
        ? { token, data: prev.data, loading: true }
        : { token, loading: true },
    )
    api.sourceRevenueForecast(token, 3)
      .then((raw) => { if (active) setState({ token, data: validateSourceForecast(raw), loading: false }) })
      .catch((error: unknown) => {
        if (!active) return
        if (error instanceof ApiError && error.status === 401) expired.current(token)
        setState((prev) => ({
          token,
          data: prev?.token === token ? prev.data : undefined,
          error: forecastErrorMessage(error),
          loading: false,
        }))
      })
    return () => { active = false }
  }, [token, canRead, attempt])

  const current = state?.token === token ? state : null
  const data = current?.data
  const isInitialLoading = canRead && (!current || (Boolean(current.loading) && !data))
  const isBusy = canRead && (!current || Boolean(current.loading))
  const selected = data?.backtest.metrics.find((m) => m.method === data.method)

  // Valid aggregations strictly over API-returned values (never fabricated when data is absent)
  const totalProjection = data ? data.projections.reduce((acc, p) => acc + p.point_forecast, 0) : null
  const firstProjection = data ? data.projections[0] : null
  const completeMonths = data ? data.monthly_history.filter((h) => h.observation_status === 'COMPLETE' && h.revenue !== null) : []
  const avgObservedMonthly = completeMonths.length > 0
    ? completeMonths.reduce((acc, h) => acc + (h.revenue ?? 0), 0) / completeMonths.length
    : null
  const maxMae = data
    ? Math.max(1, ...data.backtest.metrics.map((m) => m.mae ?? 0))
    : 1

  return (
    <section className="panel vteki-forecast" aria-label="Proyeksi pendapatan" aria-busy={isBusy}>
      <header className="vteki-forecast__header">
        <div className="vteki-forecast__header-copy">
          <div className="vteki-forecast__kicker-row">
            <span className="vteki-forecast__kicker">PROYEKSI PENDAPATAN 1–3 BULAN (TINGKAT PERUSAHAAN)</span>
            <span className="provenance-pill provenance-pill-provisional">FORECAST_ESTIMATE</span>
            <span className="provenance-pill" title={GENERATOR_BATCH_ID}>
              Dataset generator · batch {GENERATOR_BATCH_ID.slice(0, 8)}…
            </span>
          </div>
          <h2 className="vteki-forecast__title">Dashboard Proyeksi Pendapatan Baseline</h2>
          <p className="vteki-forecast__subtitle">
            Pendapatan, bukan laba. Ramalan indikatif atas data sintetis, bukan komitmen.
          </p>
        </div>

        {canRead && (
          <div className="vteki-forecast__actions">
            <button
              type="button"
              className="vteki-forecast__refresh-btn"
              onClick={() => setAttempt((n) => n + 1)}
              disabled={isBusy}
            >
              <RefreshCw size={14} aria-hidden="true" />
              <span>Muat ulang</span>
            </button>
          </div>
        )}
      </header>

      {!canRead && (
        <div className="vteki-forecast__state vteki-forecast__state--restricted" role="status">
          <Lock size={18} className="vteki-forecast__state-icon" aria-hidden="true" />
          <div className="vteki-forecast__state-body">
            <p><strong>Peran Anda tidak memiliki akses ke proyeksi pendapatan.</strong></p>
            <p className="vteki-forecast__state-hint">
              Akses proyeksi pendapatan dibatasi sesuai kebijakan RBAC. Hubungi Administrator bila diperlukan.
            </p>
          </div>
        </div>
      )}

      {isInitialLoading && (
        <div role="status" aria-live="polite">
          <div className="vteki-forecast__state" style={{ marginBottom: 12 }}>
            <Activity size={18} className="vteki-forecast__state-icon" aria-hidden="true" />
            <div className="vteki-forecast__state-body">
              <p>Memuat proyeksi dari transaksi generator…</p>
              <p className="vteki-forecast__state-hint">Memvalidasi provenance batch, riwayat bulanan, dan hasil backtest.</p>
            </div>
          </div>
          <div className="vteki-forecast__skeleton-grid" aria-hidden="true">
            <div className="vteki-forecast__skeleton-card" />
            <div className="vteki-forecast__skeleton-card" />
            <div className="vteki-forecast__skeleton-card" />
            <div className="vteki-forecast__skeleton-card" />
          </div>
        </div>
      )}

      {current?.error && (
        <div className="vteki-forecast__state vteki-forecast__state--error" role="alert">
          <AlertCircle size={18} className="vteki-forecast__state-icon" aria-hidden="true" />
          <div className="vteki-forecast__state-body">
            <p>{current.error}</p>
            <div>
              <button type="button" className="button button-secondary" onClick={() => setAttempt((n) => n + 1)}>
                Coba Lagi Proyeksi
              </button>
            </div>
          </div>
        </div>
      )}

      {data && totalProjection !== null && firstProjection && (
        <>
          {/* Forecast Summary KPI Strip */}
          <div className="vteki-forecast__kpi-grid" role="region" aria-label="Ringkasan proyeksi pendapatan">
            <article className="vteki-forecast__kpi-card vteki-forecast__kpi-card--accent">
              <div className="vteki-forecast__kpi-label">
                <span>Total Proyeksi ({data.horizon_months} Bulan)</span>
                <TrendingUp size={15} aria-hidden="true" color="#2251ff" />
              </div>
              <div className="vteki-forecast__kpi-value">{idr(totalProjection)}</div>
              <div className="vteki-forecast__kpi-meta">
                {data.projections[0].month} s.d. {data.projections[data.projections.length - 1].month} · {data.currency}
              </div>
            </article>

            <article className="vteki-forecast__kpi-card vteki-forecast__kpi-card--navy">
              <div className="vteki-forecast__kpi-label">
                <span>Proyeksi Bulan +1 ({firstProjection.month})</span>
                <CalendarRange size={15} aria-hidden="true" color="#051c2c" />
              </div>
              <div className="vteki-forecast__kpi-value">{idr(firstProjection.point_forecast)}</div>
              <div className="vteki-forecast__kpi-meta">
                {firstProjection.interval_low !== null && firstProjection.interval_high !== null
                  ? `Rentang: ${idr(firstProjection.interval_low)} – ${idr(firstProjection.interval_high)}`
                  : 'Rentang backtest tidak dihitung'}
              </div>
            </article>

            <article className="vteki-forecast__kpi-card vteki-forecast__kpi-card--teal">
              <div className="vteki-forecast__kpi-label">
                <span>Rata-Rata Bulanan Lengkap</span>
                <BarChart3 size={15} aria-hidden="true" color="#0e7c86" />
              </div>
              <div className="vteki-forecast__kpi-value">
                {avgObservedMonthly !== null ? idr(avgObservedMonthly) : 'Tidak tersedia'}
              </div>
              <div className="vteki-forecast__kpi-meta">
                {completeMonths.length} bulan lengkap ({data.input_window.from} s.d. {data.input_window.to})
              </div>
            </article>

            <article className="vteki-forecast__kpi-card">
              <div className="vteki-forecast__kpi-label">
                <span>Akurasi Backtest ({data.method})</span>
                <Activity size={15} aria-hidden="true" color="#475569" />
              </div>
              <div className="vteki-forecast__kpi-value">
                {selected?.mape !== null && selected?.mape !== undefined ? `${pct(selected.mape)} MAPE` : 'Belum tersedia'}
              </div>
              <div className="vteki-forecast__kpi-meta">
                {selected?.mae !== null && selected?.mae !== undefined
                  ? `MAE ${idr(selected.mae)} · ${selected.points} titik uji`
                  : 'Titik uji backtest belum mencukupi'}
              </div>
            </article>
          </div>

          {/* Visualizations: Actual vs Forecast Trend + Monthly Breakdown */}
          <div className="vteki-forecast__charts-grid">
            <div className="vteki-forecast__card">
              <div className="vteki-forecast__card-header">
                <div>
                  <h3 className="vteki-forecast__card-title">
                    <TrendingUp size={16} aria-hidden="true" color="#2251ff" />
                    <span>Tren Aktual vs Proyeksi</span>
                  </h3>
                  <p className="vteki-forecast__card-desc">
                    Perbandingan deret waktu pendapatan bulanan lengkap dengan proyeksi {data.horizon_months} bulan dan pita rentang backtest.
                  </p>
                </div>
              </div>
              <ActualVsForecastTrendChart data={data} />
              <div className="vteki-forecast__legend" aria-label="Legenda grafik tren">
                <span className="vteki-forecast__legend-item">
                  <span className="vteki-forecast__swatch vteki-forecast__swatch--line-observed" /> Teramati lengkap
                </span>
                <span className="vteki-forecast__legend-item">
                  <span className="vteki-forecast__swatch vteki-forecast__swatch--partial" /> Bulan parsial
                </span>
                <span className="vteki-forecast__legend-item">
                  <span className="vteki-forecast__swatch vteki-forecast__swatch--line-forecast" /> Proyeksi titik
                </span>
                <span className="vteki-forecast__legend-item">
                  <span className="vteki-forecast__swatch vteki-forecast__swatch--band" /> Rentang backtest
                </span>
              </div>
            </div>

            <div className="vteki-forecast__card">
              <div className="vteki-forecast__card-header">
                <div>
                  <h3 className="vteki-forecast__card-title">
                    <BarChart3 size={16} aria-hidden="true" color="#051c2c" />
                    <span>Rincian Pendapatan Bulanan &amp; Proyeksi</span>
                  </h3>
                  <p className="vteki-forecast__card-desc">
                    Distribusi pendapatan bulanan teramati, bulan parsial, periode tanpa data (“–”), dan proyeksi baseline.
                  </p>
                </div>
              </div>
              <MonthlyBreakdownBarChart data={data} />
              <div className="vteki-forecast__legend" aria-label="Legenda grafik batang">
                <span className="vteki-forecast__legend-item">
                  <span className="vteki-forecast__swatch vteki-forecast__swatch--observed" /> Teramati
                </span>
                <span className="vteki-forecast__legend-item">
                  <span className="vteki-forecast__swatch vteki-forecast__swatch--partial" /> Parsial (tidak dipakai)
                </span>
                <span className="vteki-forecast__legend-item">
                  <span className="vteki-forecast__swatch vteki-forecast__swatch--forecast" /> Proyeksi
                </span>
                <span className="vteki-forecast__legend-item">
                  <span>“–” = tidak ada data (bukan nol)</span>
                </span>
              </div>
            </div>
          </div>

          {/* Primary Tables: Baseline Projections + Backtest Comparison */}
          <div className="vteki-forecast__details-grid">
            <div className="vteki-forecast__card">
              <div className="vteki-forecast__table-wrap" role="region" aria-label="Proyeksi bulanan" tabIndex={0}>
                <table>
                  <caption>Proyeksi baseline {data.horizon_months} bulan</caption>
                  <thead>
                    <tr>
                      <th scope="col">Bulan</th>
                      <th scope="col" className="vteki-forecast__num">Proyeksi titik (IDR)</th>
                      <th scope="col" className="vteki-forecast__num">Rentang backtest (IDR)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.projections.map((p) => (
                      <tr key={p.month}>
                        <th scope="row">{p.month} (+{p.horizon})</th>
                        <td className="vteki-forecast__num">{idr(p.point_forecast)}</td>
                        <td className="vteki-forecast__num">
                          {p.interval_low === null || p.interval_high === null
                            ? 'Tidak dihitung (backtest kurang)'
                            : `${idr(p.interval_low)} – ${idr(p.interval_high)}`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="vteki-forecast__card">
              {data.backtest.metrics.some((m) => m.mae !== null) && (
                <div className="vteki-forecast__mae-bars" aria-label="Perbandingan galat MAE backtest">
                  {data.backtest.metrics.map((m) => {
                    const isSelected = m.method === data.method
                    const widthPct = m.mae !== null ? Math.max(4, Math.round((m.mae / maxMae) * 100)) : 0
                    return (
                      <div key={m.method} className="vteki-forecast__mae-row">
                        <div className="vteki-forecast__mae-meta">
                          <strong>{m.method}</strong>
                          <span>{m.mae === null ? 'Tidak tersedia' : `MAE ${idr(m.mae)}`}</span>
                        </div>
                        <div className="vteki-forecast__mae-track">
                          <div
                            className={`vteki-forecast__mae-fill ${isSelected ? 'vteki-forecast__mae-fill--selected' : 'vteki-forecast__mae-fill--challenger'}`}
                            style={{ width: `${widthPct}%` }}
                          />
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}

              <div className="vteki-forecast__table-wrap" role="region" aria-label="Hasil backtest" tabIndex={0}>
                <table>
                  <caption>Backtest rolling-origin (data generator)</caption>
                  <thead>
                    <tr>
                      <th scope="col">Metode</th>
                      <th scope="col" className="vteki-forecast__num">Titik uji</th>
                      <th scope="col" className="vteki-forecast__num">MAE (IDR)</th>
                      <th scope="col" className="vteki-forecast__num">MAPE</th>
                      <th scope="col">Dipilih</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.backtest.metrics.map((m) => {
                      const isSelected = m.method === data.method
                      return (
                        <tr key={m.method}>
                          <th scope="row">{m.method}</th>
                          <td className="vteki-forecast__num">{m.points}</td>
                          <td className="vteki-forecast__num">{m.mae === null ? 'Tidak tersedia' : idr(m.mae)}</td>
                          <td className="vteki-forecast__num">{m.mape === null ? 'Tidak tersedia' : pct(m.mape)}</td>
                          <td>
                            <span className={`vteki-forecast__badge ${isSelected ? 'vteki-forecast__badge--selected' : 'vteki-forecast__badge--neutral'}`}>
                              {isSelected ? 'Ya' : 'Tidak'}
                            </span>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>

              {selected?.mape !== null && selected?.mape !== undefined && (
                <p className="muted" style={{ margin: 0 }}>
                  Galat rata-rata metode terpilih pada backtest: {pct(selected.mape)} (MAPE). Riwayat dataset generator pendek, jadi ketidakpastian tinggi.
                </p>
              )}
            </div>
          </div>

          {/* Monthly Observed History Table */}
          <div className="vteki-forecast__card">
            <div className="vteki-forecast__table-wrap" role="region" aria-label="Riwayat pendapatan bulanan" tabIndex={0}>
              <table>
                <caption>Pendapatan bulanan teramati</caption>
                <thead>
                  <tr>
                    <th scope="col">Bulan</th>
                    <th scope="col" className="vteki-forecast__num">Pendapatan (IDR)</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {data.monthly_history.map((h) => (
                    <tr key={h.month}>
                      <th scope="row">{h.month}</th>
                      <td className="vteki-forecast__num">{h.revenue === null ? 'Tidak ada data' : idr(h.revenue)}</td>
                      <td>
                        <span
                          className={`vteki-forecast__badge ${
                            h.observation_status === 'COMPLETE'
                              ? 'vteki-forecast__badge--complete'
                              : h.observation_status === 'PARTIAL'
                                ? 'vteki-forecast__badge--partial'
                                : 'vteki-forecast__badge--neutral'
                          }`}
                        >
                          {h.observation_status === 'PARTIAL'
                            ? 'Parsial (tidak dipakai)'
                            : h.observation_status === 'NO_DATA'
                              ? 'Tidak ada data (bukan nol)'
                              : 'Lengkap'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Provenance, Methodology & Limitations */}
          <div className="vteki-forecast__details-grid">
            <div className="vteki-forecast__card">
              <h3 className="vteki-forecast__card-title">Metodologi &amp; Provenance Data</h3>
              <dl className="vteki-forecast__facts">
                <dt>Metode</dt>
                <dd>{METHOD_LABEL[data.method]} · {data.method_version}</dd>
                <dt>Horizon</dt>
                <dd>{data.horizon_months} bulan, mulai {data.projections[0].month}</dd>
                <dt>Jendela input</dt>
                <dd>{data.input_window.from} s.d. {data.input_window.to} (bulan lengkap); dipakai: {data.input_window.months_used.join(', ')}</dd>
                <dt>Pemilihan metode</dt>
                <dd>Backtest rolling-origin horizon {data.backtest.horizons.join('/')}; challenger rata-rata 3 bulan hanya dipakai bila MAE-nya lebih kecil dari seasonal naive.</dd>
                <dt>Sumber</dt>
                <dd>{data.source.table} · {data.source.rows_read.toLocaleString('id-ID')} baris dibaca · {data.source.qualifying_transactions.toLocaleString('id-ID')} transaksi memenuhi syarat · cutoff {data.source.as_of_date} ({data.source.timezone})</dd>
                <dt>Basis</dt>
                <dd>{data.revenue_basis} (pendapatan setelah refund), {data.currency}</dd>
                <dt>Segment</dt>
                <dd>Belum tersedia — {data.segments.reason}</dd>
                <dt>Skenario kampanye</dt>
                <dd>Tidak ada; baseline saja.</dd>
              </dl>
            </div>

            <div className="vteki-forecast__card">
              <h3 className="vteki-forecast__card-title">
                <ShieldAlert size={16} aria-hidden="true" color="#a8620b" />
                <span>Keterbatasan &amp; Tata Kelola</span>
              </h3>
              <ul className="vteki-forecast__limitations">
                {data.limitations.map((line) => <li key={line}>{line}</li>)}
              </ul>
              <div className="vteki-forecast__footer-meta">
                <span>ID proyeksi: <code>{data.forecast_id.slice(0, 16)}…</code> (deterministik)</span>
                <span>Cutoff: {data.source.as_of_date}</span>
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  )
}
