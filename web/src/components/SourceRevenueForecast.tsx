import { useEffect, useRef, useState } from 'react'
import { api, ApiError } from '../api'
import { GENERATOR_BATCH_ID } from '../generatorDataset'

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

function ForecastChart({ data }: { data: SourceRevenueForecast }) {
  const history = data.monthly_history
  const points = [...history.map((h) => ({ month: h.month, value: h.revenue, kind: h.observation_status })),
    ...data.projections.map((p) => ({ month: p.month, value: p.point_forecast, kind: 'FORECAST' as const, low: p.interval_low, high: p.interval_high }))]
  const max = Math.max(1, ...points.map((p) => ('high' in p && p.high !== null ? p.high : p.value ?? 0)))
  const width = 720
  const height = 180
  const step = width / points.length
  const bar = Math.max(6, step * 0.6)
  const y = (v: number) => height - (v / max) * height
  return (
    <svg viewBox={`0 0 ${width} ${height + 34}`} role="img" aria-label="Grafik pendapatan bulanan teramati dan proyeksi" style={{ width: '100%', marginTop: 12 }}>
      <line x1={0} y1={height} x2={width} y2={height} stroke="currentColor" strokeOpacity={0.25} />
      {points.map((p, i) => {
        const x = i * step + (step - bar) / 2
        const label = p.month.slice(2)
        if (p.value === null) {
          return <g key={p.month}><text x={x + bar / 2} y={height - 4} textAnchor="middle" fontSize={9} opacity={0.6}>–</text>
            <text x={x + bar / 2} y={height + 14} textAnchor="middle" fontSize={9}>{label}</text></g>
        }
        const forecast = p.kind === 'FORECAST'
        return (
          <g key={p.month}>
            <title>{`${p.month}: ${idr(p.value)}${forecast ? ' (proyeksi)' : p.kind === 'PARTIAL' ? ' (bulan parsial)' : ''}`}</title>
            {forecast && 'low' in p && p.low !== null && p.high !== null && (
              <rect x={x} y={y(p.high)} width={bar} height={Math.max(1, y(p.low) - y(p.high))} fill="currentColor" fillOpacity={0.08} />
            )}
            <rect x={x} y={y(p.value)} width={bar} height={height - y(p.value)} rx={2}
              fill={forecast ? 'none' : 'currentColor'} fillOpacity={p.kind === 'PARTIAL' ? 0.25 : 0.55}
              stroke="currentColor" strokeDasharray={forecast ? '4 3' : undefined} strokeOpacity={forecast ? 0.9 : 0} />
            <text x={x + bar / 2} y={height + 14} textAnchor="middle" fontSize={9}>{label}</text>
          </g>
        )
      })}
      <text x={0} y={height + 30} fontSize={10} opacity={0.75}>Batang penuh = teramati · pudar = bulan parsial · garis putus = proyeksi (area = rentang backtest) · “–” = tidak ada data</text>
    </svg>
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
  return (
    <section className="panel" aria-label="Proyeksi pendapatan" aria-busy={canRead && !current}>
      <div className="panel-kicker" style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        PROYEKSI PENDAPATAN 1–3 BULAN (TINGKAT PERUSAHAAN)
        <span className="provenance-pill provenance-pill-provisional">FORECAST_ESTIMATE</span>
        <span className="provenance-pill" title={GENERATOR_BATCH_ID}>Dataset generator · batch {GENERATOR_BATCH_ID.slice(0, 8)}…</span>
      </div>
      <p className="muted" style={{ marginTop: 8 }}>Pendapatan, bukan laba. Ramalan indikatif atas data sintetis, bukan komitmen.</p>
      {!canRead && <p role="status">Peran Anda tidak memiliki akses ke proyeksi pendapatan.</p>}
      {canRead && !current && <p role="status">Memuat proyeksi dari transaksi generator…</p>}
      {current?.error && (
        <>
          <p role="alert">{current.error}</p>
          <button type="button" className="button button-secondary" onClick={() => setAttempt((n) => n + 1)}>Coba lagi</button>
        </>
      )}
      {data && (
        <>
          <div className="table-wrap" role="region" aria-label="Proyeksi bulanan" tabIndex={0}>
            <table>
              <caption>Proyeksi baseline {data.horizon_months} bulan</caption>
              <thead><tr><th scope="col">Bulan</th><th scope="col">Proyeksi titik (IDR)</th><th scope="col">Rentang backtest (IDR)</th></tr></thead>
              <tbody>
                {data.projections.map((p) => (
                  <tr key={p.month}>
                    <th scope="row">{p.month} (+{p.horizon})</th>
                    <td>{idr(p.point_forecast)}</td>
                    <td>{p.interval_low === null || p.interval_high === null ? 'Tidak dihitung (backtest kurang)' : `${idr(p.interval_low)} – ${idr(p.interval_high)}`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ForecastChart data={data} />
          <dl className="forecast-facts">
            <dt>Metode</dt><dd>{METHOD_LABEL[data.method]} · {data.method_version}</dd>
            <dt>Horizon</dt><dd>{data.horizon_months} bulan, mulai {data.projections[0].month}</dd>
            <dt>Jendela input</dt><dd>{data.input_window.from} s.d. {data.input_window.to} (bulan lengkap); dipakai: {data.input_window.months_used.join(', ')}</dd>
            <dt>Pemilihan metode</dt><dd>Backtest rolling-origin horizon {data.backtest.horizons.join('/')}; challenger rata-rata 3 bulan hanya dipakai bila MAE-nya lebih kecil dari seasonal naive.</dd>
            <dt>Sumber</dt><dd>{data.source.table} · {data.source.rows_read.toLocaleString('id-ID')} baris dibaca · {data.source.qualifying_transactions.toLocaleString('id-ID')} transaksi memenuhi syarat · cutoff {data.source.as_of_date} ({data.source.timezone})</dd>
            <dt>Basis</dt><dd>{data.revenue_basis} (pendapatan setelah refund), {data.currency}</dd>
            <dt>Segment</dt><dd>Belum tersedia — {data.segments.reason}</dd>
            <dt>Skenario kampanye</dt><dd>Tidak ada; baseline saja.</dd>
          </dl>
          <div className="table-wrap" role="region" aria-label="Hasil backtest" tabIndex={0}>
            <table>
              <caption>Backtest rolling-origin (data generator)</caption>
              <thead><tr><th scope="col">Metode</th><th scope="col">Titik uji</th><th scope="col">MAE (IDR)</th><th scope="col">MAPE</th><th scope="col">Dipilih</th></tr></thead>
              <tbody>
                {data.backtest.metrics.map((m) => (
                  <tr key={m.method}>
                    <th scope="row">{m.method}</th>
                    <td>{m.points}</td>
                    <td>{m.mae === null ? 'Tidak tersedia' : idr(m.mae)}</td>
                    <td>{m.mape === null ? 'Tidak tersedia' : pct(m.mape)}</td>
                    <td>{m.method === data.method ? 'Ya' : 'Tidak'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {selected?.mape !== null && selected?.mape !== undefined && (
            <p className="muted">Galat rata-rata metode terpilih pada backtest: {pct(selected.mape)} (MAPE). Riwayat dataset generator pendek, jadi ketidakpastian tinggi.</p>
          )}
          <div className="table-wrap" role="region" aria-label="Riwayat pendapatan bulanan" tabIndex={0}>
            <table>
              <caption>Pendapatan bulanan teramati</caption>
              <thead><tr><th scope="col">Bulan</th><th scope="col">Pendapatan (IDR)</th><th scope="col">Status</th></tr></thead>
              <tbody>
                {data.monthly_history.map((h) => (
                  <tr key={h.month}>
                    <th scope="row">{h.month}</th>
                    <td>{h.revenue === null ? 'Tidak ada data' : idr(h.revenue)}</td>
                    <td>{h.observation_status === 'PARTIAL' ? 'Parsial (tidak dipakai)' : h.observation_status === 'NO_DATA' ? 'Tidak ada data (bukan nol)' : 'Lengkap'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h3>Keterbatasan</h3>
          <ul>{data.limitations.map((line) => <li key={line}>{line}</li>)}</ul>
          <p className="muted">ID proyeksi: <code>{data.forecast_id.slice(0, 16)}…</code> (masukan sama menghasilkan proyeksi sama).</p>
        </>
      )}
    </section>
  )
}
