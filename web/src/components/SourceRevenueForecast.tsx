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
// comes from that response; nothing is computed, defaulted or filled in on the client.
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
    if (error.status === 409) return error.message.startsWith('Insufficient history')
      ? 'Riwayat belum mencukupi untuk proyeksi (bulan yang hilang tidak diisi nol). Proyeksi tidak ditampilkan.'
      : 'Provenance batch tidak lengkap atau tidak konsisten. Proyeksi tidak ditampilkan.'
    if (error.status === 422) return 'Parameter proyeksi tidak valid.'
    if (error.status === 0) return error.message
    return `Gagal memuat proyeksi (HTTP ${error.status}).`
  }
  return error instanceof Error && error.message.startsWith('Respons proyeksi') ? error.message : 'Gagal memuat proyeksi.'
}

const idr = (n: number) => new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(n)
const pct = (n: number) => `${(n * 100).toLocaleString('id-ID', { maximumFractionDigits: 1 })}%`

function compactIdr(n: number): string {
  if (n >= 1_000_000_000) return `${(n / 1_000_000_000).toLocaleString('id-ID', { maximumFractionDigits: 1 })} M`
  if (n >= 1_000_000) return `${(n / 1_000_000).toLocaleString('id-ID', { maximumFractionDigits: 1 })} jt`
  if (n >= 1_000) return `${(n / 1_000).toLocaleString('id-ID', { maximumFractionDigits: 0 })} rb`
  return `${Math.round(n)}`
}

type ChartPoint = {
  month: string
  value: number | null
  kind: 'COMPLETE' | 'PARTIAL' | 'NO_DATA' | 'FORECAST'
  low?: number | null
  high?: number | null
}

function buildChartPoints(data: SourceRevenueForecast): ChartPoint[] {
  return [
    ...data.monthly_history.map((h) => ({ month: h.month, value: h.revenue, kind: h.observation_status })),
    ...data.projections.map((p) => ({
      month: p.month,
      value: p.point_forecast,
      kind: 'FORECAST' as const,
      low: p.interval_low,
      high: p.interval_high,
    })),
  ]
}

function ActualVsForecastTrendChart({ data }: { data: SourceRevenueForecast }) {
  const points = buildChartPoints(data)
  const max = Math.max(1, ...points.map((p) => (p.high != null ? p.high : p.value ?? 0)))
  const padL = 56
  const padR = 18
  const padT = 18
  const padB = 34
  const plotW = 500
  const plotH = 176
  const width = padL + plotW + padR
  const height = padT + plotH + padB

  const xAt = (i: number) => (points.length <= 1 ? padL + plotW / 2 : padL + (i / (points.length - 1)) * plotW)
  const yAt = (v: number) => padT + plotH - (v / max) * plotH
  const ticks = [0, 0.25, 0.5, 0.75, 1]

  // Build observed segments (COMPLETE months only; break on PARTIAL / NO_DATA so gaps are honest)
  const observedSegments: Array<Array<{ x: number; y: number }>> = []
  let currentSeg: Array<{ x: number; y: number }> = []
  points.forEach((p, i) => {
    if (p.kind === 'COMPLETE' && p.value !== null) {
      currentSeg.push({ x: xAt(i), y: yAt(p.value) })
    } else if (currentSeg.length > 0) {
      observedSegments.push(currentSeg)
      currentSeg = []
    }
  })
  if (currentSeg.length > 0) observedSegments.push(currentSeg)

  // Forecast segment (connects from last COMPLETE/PARTIAL observed point if adjacent)
  const forecastPoints: Array<{ x: number; y: number; lowY: number | null; highY: number | null; p: ChartPoint }> = []
  const firstForecastIdx = points.findIndex((p) => p.kind === 'FORECAST')
  const prevPoint = firstForecastIdx > 0 ? points[firstForecastIdx - 1] : null
  const connectorStart =
    prevPoint && prevPoint.value !== null && prevPoint.kind !== 'NO_DATA'
      ? { x: xAt(firstForecastIdx - 1), y: yAt(prevPoint.value) }
      : null

  points.forEach((p, i) => {
    if (p.kind === 'FORECAST' && p.value !== null) {
      forecastPoints.push({
        x: xAt(i),
        y: yAt(p.value),
        lowY: p.low != null ? yAt(p.low) : null,
        highY: p.high != null ? yAt(p.high) : null,
        p,
      })
    }
  })

  const forecastLinePts = [
    ...(connectorStart ? [`${connectorStart.x},${connectorStart.y}`] : []),
    ...forecastPoints.map((fp) => `${fp.x},${fp.y}`),
  ].join(' ')

  const bandPoints = forecastPoints.filter((fp) => fp.lowY !== null && fp.highY !== null)
  const bandPolygon =
    bandPoints.length >= 2
      ? [
          ...bandPoints.map((fp) => `${fp.x},${fp.highY}`),
          ...[...bandPoints].reverse().map((fp) => `${fp.x},${fp.lowY}`),
        ].join(' ')
      : null

  const labelStep = points.length > 10 ? 2 : 1

  return (
    <div className="srf-chart-card">
      <div className="srf-chart-head">
        <div>
          <span className="panel-kicker">TREN AKTUAL VS PROYEKSI</span>
          <h3>Actual vs Forecast Trend</h3>
          <p className="srf-chart-sub">Garis kontinu untuk bulan lengkap teramati; garis putus dan pita rentang untuk proyeksi {data.horizon_months} bulan.</p>
        </div>
      </div>
      <div className="srf-svg-wrap">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label="Grafik tren aktual versus proyeksi pendapatan bulanan"
          style={{ width: '100%', minWidth: 320, display: 'block' }}
        >
          <defs>
            <linearGradient id="srfObservedFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#244c3a" stopOpacity="0.22" />
              <stop offset="100%" stopColor="#244c3a" stopOpacity="0.02" />
            </linearGradient>
          </defs>
          {ticks.map((t) => {
            const val = max * t
            const y = yAt(val)
            return (
              <g key={t}>
                <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="#e5e7de" strokeWidth={1} />
                <text x={padL - 8} y={y + 3} textAnchor="end" fontSize={9.5} fill="#78847a">
                  {compactIdr(val)}
                </text>
              </g>
            )
          })}
          {observedSegments.map((seg, idx) => {
            const linePath = seg.map((pt, j) => `${j === 0 ? 'M' : 'L'}${pt.x},${pt.y}`).join(' ')
            const areaPath =
              seg.length >= 2
                ? `${linePath} L${seg[seg.length - 1].x},${padT + plotH} L${seg[0].x},${padT + plotH} Z`
                : null
            return (
              <g key={idx}>
                {areaPath && <path d={areaPath} fill="url(#srfObservedFill)" />}
                {seg.length >= 2 && (
                  <path d={linePath} fill="none" stroke="#244c3a" strokeWidth={2.2} strokeLinejoin="round" strokeLinecap="round" />
                )}
              </g>
            )
          })}
          {bandPolygon && (
            <polygon points={bandPolygon} fill="#75a994" fillOpacity={0.2} stroke="#75a994" strokeOpacity={0.45} strokeDasharray="3 3" />
          )}
          {forecastPoints.length > 0 && (
            <polyline
              points={forecastLinePts}
              fill="none"
              stroke="#c7785e"
              strokeWidth={2.2}
              strokeDasharray="5 4"
              strokeLinejoin="round"
              strokeLinecap="round"
            />
          )}
          {points.map((p, i) => {
            const cx = xAt(i)
            const showLabel = i % labelStep === 0 || i === points.length - 1
            if (p.value === null) {
              return (
                <g key={`${p.kind}-${p.month}`}>
                  <text x={cx} y={padT + plotH - 6} textAnchor="middle" fontSize={10} fill="#78847a">–</text>
                  {showLabel && (
                    <text x={cx} y={height - 10} textAnchor="middle" fontSize={9.5} fill="#78847a">{p.month.slice(2)}</text>
                  )}
                </g>
              )
            }
            const cy = yAt(p.value)
            const isForecast = p.kind === 'FORECAST'
            const isPartial = p.kind === 'PARTIAL'
            return (
              <g key={`${p.kind}-${p.month}`}>
                <title>
                  {`${p.month}: ${idr(p.value)}${isForecast ? ' (proyeksi)' : isPartial ? ' (bulan parsial)' : ' (teramati lengkap)'}`}
                </title>
                <circle
                  cx={cx}
                  cy={cy}
                  r={isForecast ? 4.2 : 3.5}
                  fill={isPartial ? '#fffefa' : isForecast ? '#c7785e' : '#244c3a'}
                  stroke={isPartial ? '#d7b45f' : isForecast ? '#fffefa' : '#fffefa'}
                  strokeWidth={isPartial ? 2 : 1.5}
                />
                {showLabel && (
                  <text
                    x={cx}
                    y={height - 10}
                    textAnchor="middle"
                    fontSize={9.5}
                    fontWeight={isForecast ? 600 : 400}
                    fill={isForecast ? '#c7785e' : '#78847a'}
                  >
                    {p.month.slice(2)}
                  </text>
                )}
              </g>
            )
          })}
        </svg>
      </div>
      <div className="srf-legend">
        <span className="srf-legend-item"><span className="srf-swatch srf-swatch-observed" />Teramati (lengkap)</span>
        <span className="srf-legend-item"><span className="srf-swatch srf-swatch-partial" />Bulan parsial</span>
        <span className="srf-legend-item"><span className="srf-swatch srf-swatch-forecast" />Proyeksi titik</span>
        <span className="srf-legend-item"><span className="srf-swatch srf-swatch-band" />Rentang backtest</span>
      </div>
    </div>
  )
}

function ForecastBreakdownChart({ data }: { data: SourceRevenueForecast }) {
  const points = buildChartPoints(data)
  const max = Math.max(1, ...points.map((p) => (p.high != null ? p.high : p.value ?? 0)))
  const padL = 56
  const padR = 14
  const padT = 18
  const padB = 34
  const plotW = 500
  const plotH = 176
  const width = padL + plotW + padR
  const height = padT + plotH + padB
  const step = plotW / points.length
  const bar = Math.max(8, Math.min(34, step * 0.62))
  const yAt = (v: number) => padT + plotH - (v / max) * plotH
  const ticks = [0, 0.25, 0.5, 0.75, 1]
  const labelStep = points.length > 10 ? 2 : 1

  return (
    <div className="srf-chart-card">
      <div className="srf-chart-head">
        <div>
          <span className="panel-kicker">RINCIAN BULANAN</span>
          <h3>Monthly Revenue &amp; Forecast Breakdown</h3>
          <p className="srf-chart-sub">Perbandingan volume pendapatan bulanan teramati, bulan parsial, dan proyeksi baseline.</p>
        </div>
      </div>
      <div className="srf-svg-wrap">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label="Grafik pendapatan bulanan teramati dan proyeksi"
          style={{ width: '100%', minWidth: 320, display: 'block' }}
        >
          {ticks.map((t) => {
            const val = max * t
            const y = yAt(val)
            return (
              <g key={t}>
                <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="#e5e7de" strokeWidth={1} />
                <text x={padL - 8} y={y + 3} textAnchor="end" fontSize={9.5} fill="#78847a">
                  {compactIdr(val)}
                </text>
              </g>
            )
          })}
          {points.map((p, i) => {
            const x = padL + i * step + (step - bar) / 2
            const showLabel = i % labelStep === 0 || i === points.length - 1
            if (p.value === null) {
              return (
                <g key={`${p.kind}-${p.month}`}>
                  <text x={x + bar / 2} y={padT + plotH - 6} textAnchor="middle" fontSize={10} fill="#78847a">–</text>
                  {showLabel && (
                    <text x={x + bar / 2} y={height - 10} textAnchor="middle" fontSize={9.5} fill="#78847a">{p.month.slice(2)}</text>
                  )}
                </g>
              )
            }
            const isForecast = p.kind === 'FORECAST'
            const isPartial = p.kind === 'PARTIAL'
            const barY = yAt(p.value)
            const barH = Math.max(2, padT + plotH - barY)
            return (
              <g key={`${p.kind}-${p.month}`}>
                <title>
                  {`${p.month}: ${idr(p.value)}${isForecast ? ' (proyeksi)' : isPartial ? ' (bulan parsial)' : ' (teramati)'}`}
                </title>
                {isForecast && p.low != null && p.high != null && (
                  <rect
                    x={x - 2}
                    y={yAt(p.high)}
                    width={bar + 4}
                    height={Math.max(2, yAt(p.low) - yAt(p.high))}
                    rx={3}
                    fill="#75a994"
                    fillOpacity={0.2}
                  />
                )}
                <rect
                  x={x}
                  y={barY}
                  width={bar}
                  height={barH}
                  rx={4}
                  fill={isForecast ? 'rgba(199, 120, 94, 0.16)' : isPartial ? '#d7b45f' : '#244c3a'}
                  fillOpacity={isPartial ? 0.65 : isForecast ? 1 : 0.85}
                  stroke={isForecast ? '#c7785e' : 'none'}
                  strokeWidth={isForecast ? 1.5 : 0}
                  strokeDasharray={isForecast ? '4 3' : undefined}
                />
                {showLabel && (
                  <text
                    x={x + bar / 2}
                    y={height - 10}
                    textAnchor="middle"
                    fontSize={9.5}
                    fontWeight={isForecast ? 600 : 400}
                    fill={isForecast ? '#c7785e' : '#78847a'}
                  >
                    {p.month.slice(2)}
                  </text>
                )}
              </g>
            )
          })}
        </svg>
      </div>
      <div className="srf-legend">
        <span className="srf-legend-item"><span className="srf-swatch srf-swatch-observed" />Batang penuh = teramati</span>
        <span className="srf-legend-item"><span className="srf-swatch srf-swatch-partial" />Kuning = bulan parsial</span>
        <span className="srf-legend-item"><span className="srf-swatch srf-swatch-forecast" />Garis putus = proyeksi</span>
        <span className="srf-legend-item">“–” = tidak ada data</span>
      </div>
    </div>
  )
}

export function SourceRevenueForecastPanel({ token, canRead, onSessionExpired }: {
  token: string
  canRead: boolean
  onSessionExpired: (forToken: string) => void
}) {
  const [state, setState] = useState<{ token: string; data?: SourceRevenueForecast; error?: string } | null>(null)
  const [attempt, setAttempt] = useState(0)
  const expired = useRef(onSessionExpired)
  expired.current = onSessionExpired

  useEffect(() => {
    if (!canRead) return
    let active = true
    setState(null)
    api.sourceRevenueForecast(token, 3)
      .then((raw) => { if (active) setState({ token, data: validateSourceForecast(raw) }) })
      .catch((error: unknown) => {
        if (!active) return
        if (error instanceof ApiError && error.status === 401) expired.current(token)
        setState({ token, error: forecastErrorMessage(error) })
      })
    return () => { active = false }
  }, [token, canRead, attempt])

  const current = state?.token === token ? state : null
  const data = current?.data
  const selected = data?.backtest.metrics.find((m) => m.method === data.method)

  const totalForecast = data
    ? data.projections.reduce((acc, p) => acc + p.point_forecast, 0)
    : null
  const nextMonthProjection = data?.projections[0] ?? null
  const usedMonthSet = new Set(data?.input_window.months_used ?? [])
  const completeInputRevenues = data
    ? data.monthly_history
        .filter((h) => h.observation_status === 'COMPLETE' && h.revenue !== null && usedMonthSet.has(h.month))
        .map((h) => h.revenue as number)
    : []
  const avgObservedInput =
    completeInputRevenues.length > 0
      ? completeInputRevenues.reduce((a, b) => a + b, 0) / completeInputRevenues.length
      : null
  const maxMae = data
    ? Math.max(1, ...data.backtest.metrics.map((m) => (m.mae ?? 0)))
    : 1

  return (
    <section className="panel srf-panel" aria-label="Proyeksi pendapatan" aria-busy={canRead && !current}>
      <header className="srf-header">
        <div className="srf-header-copy">
          <div className="srf-kicker-row">
            <span className="panel-kicker">PROYEKSI PENDAPATAN 1–3 BULAN (TINGKAT PERUSAHAAN)</span>
            <span className="provenance-pill provenance-pill-provisional">FORECAST_ESTIMATE</span>
            <span className="provenance-pill" title={GENERATOR_BATCH_ID}>
              Dataset generator · batch {GENERATOR_BATCH_ID.slice(0, 8)}…
            </span>
          </div>
          <h2 className="srf-title">Enterprise Revenue Forecasting Dashboard</h2>
          <p className="srf-subtitle">
            Pendapatan, bukan laba. Ramalan indikatif berbasis transaksi aktual pada dataset generator, bukan komitmen hasil.
          </p>
        </div>
        {canRead && (
          <div className="srf-header-actions">
            <button
              type="button"
              className="button button-secondary"
              onClick={() => setAttempt((n) => n + 1)}
              disabled={!current}
              aria-label="Muat ulang proyeksi pendapatan"
            >
              <RefreshCw size={14} /> Muat ulang
            </button>
          </div>
        )}
      </header>

      {!canRead && (
        <div className="srf-state-box" role="status">
          <div className="srf-state-copy">
            <Lock size={17} aria-hidden="true" />
            <p>Peran Anda tidak memiliki akses ke proyeksi pendapatan.</p>
          </div>
        </div>
      )}

      {canRead && !current && (
        <div className="srf-state-box" role="status">
          <div className="srf-state-copy">
            <Activity size={17} aria-hidden="true" />
            <p>Memuat proyeksi dari transaksi generator…</p>
          </div>
        </div>
      )}

      {current?.error && (
        <div className="srf-state-box srf-state-box-error">
          <div className="srf-state-copy">
            <AlertCircle size={18} color="#c7785e" aria-hidden="true" />
            <p role="alert">{current.error}</p>
          </div>
          <button type="button" className="button button-secondary" onClick={() => setAttempt((n) => n + 1)}>
            Coba lagi
          </button>
        </div>
      )}

      {data && (
        <>
          <div className="srf-kpi-grid" aria-label="Ringkasan metrik proyeksi pendapatan">
            <article className="srf-kpi-card srf-kpi-card-primary">
              <div className="srf-kpi-label">
                <span>Total Proyeksi ({data.horizon_months} Bulan)</span>
                <span className="srf-kpi-icon" aria-hidden="true"><TrendingUp size={15} /></span>
              </div>
              <strong className="srf-kpi-value">{totalForecast !== null ? idr(totalForecast) : 'Tidak tersedia'}</strong>
              <span className="srf-kpi-foot">
                Periode {data.projections[0].month} s.d. {data.projections[data.projections.length - 1].month}
              </span>
            </article>

            <article className="srf-kpi-card">
              <div className="srf-kpi-label">
                <span>Proyeksi Bulan +1 ({nextMonthProjection?.month})</span>
                <span className="srf-kpi-icon srf-kpi-icon-coral" aria-hidden="true"><CalendarRange size={15} /></span>
              </div>
              <strong className="srf-kpi-value">
                {nextMonthProjection ? idr(nextMonthProjection.point_forecast) : 'Tidak tersedia'}
              </strong>
              <span className="srf-kpi-foot">
                {nextMonthProjection && nextMonthProjection.interval_low !== null && nextMonthProjection.interval_high !== null
                  ? `Rentang: ${idr(nextMonthProjection.interval_low)} – ${idr(nextMonthProjection.interval_high)}`
                  : 'Rentang backtest belum dihitung'}
              </span>
            </article>

            <article className="srf-kpi-card">
              <div className="srf-kpi-label">
                <span>Rata-Rata Bulanan Input</span>
                <span className="srf-kpi-icon srf-kpi-icon-teal" aria-hidden="true"><BarChart3 size={15} /></span>
              </div>
              <strong className="srf-kpi-value">
                {avgObservedInput !== null ? idr(avgObservedInput) : 'Tidak tersedia'}
              </strong>
              <span className="srf-kpi-foot">
                {completeInputRevenues.length} bulan lengkap ({data.input_window.from} s.d. {data.input_window.to})
              </span>
            </article>

            <article className="srf-kpi-card">
              <div className="srf-kpi-label">
                <span>Akurasi Backtest (MAPE)</span>
                <span className="srf-kpi-icon srf-kpi-icon-amber" aria-hidden="true"><ShieldAlert size={15} /></span>
              </div>
              <strong className="srf-kpi-value">
                {selected?.mape !== null && selected?.mape !== undefined ? pct(selected.mape) : 'Tidak tersedia'}
              </strong>
              <span className="srf-kpi-foot">
                Metode: {data.method} {selected?.mae != null ? `· MAE ${idr(selected.mae)}` : ''}
              </span>
            </article>
          </div>

          <div className="srf-charts-grid">
            <ActualVsForecastTrendChart data={data} />
            <ForecastBreakdownChart data={data} />
          </div>

          <div className="srf-detail-grid">
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16, minWidth: 0 }}>
              <div className="srf-card">
                <div className="srf-table-wrap" role="region" aria-label="Proyeksi bulanan" tabIndex={0}>
                  <table className="srf-table">
                    <caption>Proyeksi baseline {data.horizon_months} bulan</caption>
                    <thead>
                      <tr>
                        <th scope="col">Bulan</th>
                        <th scope="col">Proyeksi titik (IDR)</th>
                        <th scope="col">Rentang backtest (IDR)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.projections.map((p) => (
                        <tr key={p.month}>
                          <th scope="row">{p.month} (+{p.horizon})</th>
                          <td><strong>{idr(p.point_forecast)}</strong></td>
                          <td>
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

              <div className="srf-card">
                <div className="srf-table-wrap" role="region" aria-label="Hasil backtest" tabIndex={0}>
                  <table className="srf-table">
                    <caption>Backtest rolling-origin (data generator)</caption>
                    <thead>
                      <tr>
                        <th scope="col">Metode</th>
                        <th scope="col">Titik uji</th>
                        <th scope="col">MAE (IDR)</th>
                        <th scope="col">MAPE</th>
                        <th scope="col">Dipilih</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.backtest.metrics.map((m) => (
                        <tr key={m.method}>
                          <th scope="row">{m.method}</th>
                          <td>{m.points}</td>
                          <td>{m.mae === null ? 'Tidak tersedia' : idr(m.mae)}</td>
                          <td>{m.mape === null ? 'Tidak tersedia' : pct(m.mape)}</td>
                          <td>
                            {m.method === data.method ? (
                              <span className="srf-status-pill srf-status-chosen">Ya</span>
                            ) : (
                              'Tidak'
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {data.backtest.metrics.some((m) => m.mae !== null) && (
                  <div className="srf-backtest-bars" aria-label="Perbandingan galat MAE metode backtest">
                    {data.backtest.metrics.map((m) => {
                      const ratio = m.mae !== null ? Math.max(8, Math.round((m.mae / maxMae) * 100)) : 0
                      const isChosen = m.method === data.method
                      return (
                        <div className="srf-backtest-bar-row" key={m.method}>
                          <div className="srf-backtest-bar-meta">
                            <span><strong>{m.method}</strong> {isChosen ? '(Dipilih)' : ''}</span>
                            <span>{m.mae === null ? 'Tidak tersedia' : `MAE ${idr(m.mae)}`}</span>
                          </div>
                          <div className="srf-backtest-track">
                            <div
                              className={`srf-backtest-fill ${isChosen ? 'srf-backtest-fill-selected' : ''}`}
                              style={{ width: `${ratio}%` }}
                            />
                          </div>
                        </div>
                      )
                    })}
                  </div>
                )}

                {selected?.mape !== null && selected?.mape !== undefined && (
                  <p className="muted" style={{ margin: 0 }}>
                    Galat rata-rata metode terpilih pada backtest: {pct(selected.mape)} (MAPE). Riwayat dataset generator pendek, jadi ketidakpastian tinggi.
                  </p>
                )}
              </div>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 16, minWidth: 0 }}>
              <div className="srf-card">
                <h3>Metadata, Metode &amp; Provenance</h3>
                <dl className="forecast-facts srf-facts">
                  <dt>Metode</dt><dd>{METHOD_LABEL[data.method]} · {data.method_version}</dd>
                  <dt>Horizon</dt><dd>{data.horizon_months} bulan, mulai {data.projections[0].month}</dd>
                  <dt>Jendela input</dt><dd>{data.input_window.from} s.d. {data.input_window.to} (bulan lengkap); dipakai: {data.input_window.months_used.join(', ')}</dd>
                  <dt>Pemilihan metode</dt><dd>Backtest rolling-origin horizon {data.backtest.horizons.join('/')}; challenger rata-rata 3 bulan hanya dipakai bila MAE-nya lebih kecil dari seasonal naive.</dd>
                  <dt>Sumber</dt><dd>{data.source.table} · {data.source.rows_read.toLocaleString('id-ID')} baris dibaca · {data.source.qualifying_transactions.toLocaleString('id-ID')} transaksi memenuhi syarat · cutoff {data.source.as_of_date} ({data.source.timezone})</dd>
                  <dt>Basis</dt><dd>{data.revenue_basis} (pendapatan setelah refund), {data.currency}</dd>
                  <dt>Segment</dt><dd>Belum tersedia — {data.segments.reason}</dd>
                  <dt>Skenario kampanye</dt><dd>Tidak ada; baseline saja.</dd>
                </dl>
              </div>

              <div className="srf-card">
                <h3>Keterbatasan</h3>
                <ul className="srf-limitations">
                  {data.limitations.map((line) => <li key={line}>{line}</li>)}
                </ul>
              </div>
            </div>
          </div>

          <div className="srf-card">
            <div className="srf-table-wrap" role="region" aria-label="Riwayat pendapatan bulanan" tabIndex={0}>
              <table className="srf-table">
                <caption>Pendapatan bulanan teramati</caption>
                <thead>
                  <tr>
                    <th scope="col">Bulan</th>
                    <th scope="col">Pendapatan (IDR)</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {data.monthly_history.map((h) => (
                    <tr key={h.month}>
                      <th scope="row">{h.month}</th>
                      <td>{h.revenue === null ? 'Tidak ada data' : idr(h.revenue)}</td>
                      <td>
                        <span
                          className={`srf-status-pill ${
                            h.observation_status === 'COMPLETE'
                              ? 'srf-status-complete'
                              : h.observation_status === 'PARTIAL'
                                ? 'srf-status-partial'
                                : 'srf-status-nodata'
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

          <footer className="srf-footer-meta">
            <span>ID proyeksi: <code>{data.forecast_id.slice(0, 16)}…</code> (masukan sama menghasilkan proyeksi sama).</span>
            <span>SHA-256 transaksi: <code>{data.source.transactions_sha256.slice(0, 12)}…</code></span>
          </footer>
        </>
      )}
    </section>
  )
}
