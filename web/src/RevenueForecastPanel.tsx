import type { ApiForecast } from './api'

const idrFormatter = new Intl.NumberFormat('id-ID', {
  style: 'currency',
  currency: 'IDR',
  maximumFractionDigits: 0,
})

function formatIdr(value: number): string {
  return idrFormatter.format(value)
}

export function forecastStatusLabel(forecast: ApiForecast | null): string {
  if (!forecast) return 'Belum tersedia'
  if (forecast.status === 'COMPUTED_SCENARIOS') {
    return 'COMPUTED_SCENARIOS: proyeksi skenario berbasis pengukuran kampanye (ASSUMPTION_ONLY)'
  }
  if (forecast.status === 'AWAITING_OUTCOMES') {
    return 'AWAITING_OUTCOMES: menunggu hasil pengukuran kampanye'
  }
  if (forecast.status === 'INSUFFICIENT_BASELINE_DATA') {
    return 'INSUFFICIENT_BASELINE_DATA: data baseline transaksi atau jumlah treatment belum mencukupi'
  }
  return 'Proyeksi belum tersambung'
}

export function RevenueForecastPanel({ forecast }: { forecast: ApiForecast | null }) {
  const horizons = forecast?.horizons_months?.length ? forecast.horizons_months : [1, 2, 3]
  const baseScenario = forecast?.status === 'COMPUTED_SCENARIOS' ? forecast.scenarios?.base ?? null : null
  const conservative = forecast?.scenarios?.conservative ?? null
  const optimistic = forecast?.scenarios?.optimistic ?? null
  const width = 380
  const height = 156

  const maxValue = baseScenario
    ? Math.max(
        1,
        ...baseScenario.months.flatMap((m) => [m.baseline_revenue, m.campaign_revenue]),
      )
    : 1

  const groupWidth = 86
  const barWidth = 34
  const gap = (width - horizons.length * groupWidth) / (horizons.length + 1)

  return (
    <section className="panel" aria-label="Proyeksi pendapatan 1 sampai 3 bulan">
      <div className="panel-kicker" style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        PROYEKSI PENDAPATAN 1–3 BULAN
        <span className="provenance-pill provenance-pill-provisional">
          {forecast?.label || 'ASSUMPTION_ONLY'}
        </span>
        {forecast?.is_simulated !== false && (
          <span className="provenance-pill provenance-pill-provisional">
            Data Contoh / Simulasi Demo
          </span>
        )}
      </div>

      {baseScenario ? (
        <>
          <svg
            viewBox={`0 0 ${width} ${height + 30}`}
            role="img"
            aria-label="Grafik proyeksi baseline versus skenario kampanye 1 sampai 3 bulan"
            style={{ width: '100%', maxWidth: 540, marginTop: 12 }}
          >
            <line x1={0} y1={height} x2={width} y2={height} stroke="currentColor" strokeOpacity={0.25} />
            {baseScenario.months.map((m, index) => {
              const x = gap + index * (groupWidth + gap)
              const baseH = Math.max(4, Math.round((m.baseline_revenue / maxValue) * (height - 28)))
              const campH = Math.max(4, Math.round((m.campaign_revenue / maxValue) * (height - 28)))
              return (
                <g key={m.month_index}>
                  <rect
                    x={x}
                    y={height - baseH}
                    width={barWidth}
                    height={baseH}
                    fill="currentColor"
                    fillOpacity={0.28}
                    rx={4}
                  />
                  <rect
                    x={x + barWidth + 8}
                    y={height - campH}
                    width={barWidth}
                    height={campH}
                    fill="currentColor"
                    fillOpacity={0.78}
                    rx={4}
                  />
                  <text
                    x={x + groupWidth / 2}
                    y={height + 18}
                    textAnchor="middle"
                    fontSize={12}
                    fill="currentColor"
                  >
                    Bulan +{m.month_index}
                  </text>
                </g>
              )
            })}
          </svg>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit,minmax(175px,1fr))',
              gap: 12,
              marginTop: 12,
            }}
          >
            <div className="golden-kpi-card">
              <small>Baseline ({baseScenario.horizon_months} bln)</small>
              <b>{formatIdr(baseScenario.baseline_total)}</b>
              <span>Basis: {baseScenario.revenue_basis}</span>
            </div>
            {conservative && (
              <div className="golden-kpi-card">
                <small>Skenario Konservatif</small>
                <b>{formatIdr(conservative.campaign_total)}</b>
                <span>Lift: {formatIdr(conservative.incremental_total)}</span>
              </div>
            )}
            <div className="golden-kpi-card">
              <small>Skenario Basis</small>
              <b>{formatIdr(baseScenario.campaign_total)}</b>
              <span>
                Lift: {formatIdr(baseScenario.incremental_total)}
                {baseScenario.incremental_pct_of_baseline !== null
                  ? ` (${(baseScenario.incremental_pct_of_baseline * 100).toFixed(1)}%)`
                  : ''}
              </span>
            </div>
            {optimistic && (
              <div className="golden-kpi-card">
                <small>Skenario Optimistis</small>
                <b>{formatIdr(optimistic.campaign_total)}</b>
                <span>Lift: {formatIdr(optimistic.incremental_total)}</span>
              </div>
            )}
          </div>

          {forecast?.data_source && (
            <p className="muted" style={{ marginTop: 10 }}>
              Sumber: <code>{forecast.data_source.baseline_table ?? 'source.transactions'}</code> (
              {forecast.data_source.baseline_months_count ?? 0} bulan) &amp;{' '}
              <code>{forecast.data_source.measurement_table ?? 'msr.campaign_measurements'}</code>{' '}
              (Kampanye #{forecast.data_source.campaign_id ?? '—'},{' '}
              {forecast.data_source.treated_customers ?? 0} pelanggan treatment, mode{' '}
              {forecast.data_source.source_mode ?? '—'}).
            </p>
          )}

          {forecast?.assumptions && forecast.assumptions.length > 0 && (
            <ul className="muted" style={{ marginTop: 8, paddingLeft: 18 }}>
              {forecast.assumptions.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          )}
        </>
      ) : (
        <>
          <svg
            viewBox={`0 0 ${width} ${height + 28}`}
            role="img"
            aria-label="Grafik proyeksi kosong: menunggu hasil kampanye"
            style={{ width: '100%', maxWidth: 520, marginTop: 12 }}
          >
            <line x1={0} y1={height} x2={width} y2={height} stroke="currentColor" strokeOpacity={0.25} />
            {horizons.map((month, index) => {
              const slotWidth = 64
              const slotGap = (width - horizons.length * slotWidth) / (horizons.length + 1)
              const x = slotGap + index * (slotWidth + slotGap)
              return (
                <g key={month}>
                  <rect
                    x={x}
                    y={height - 60}
                    width={slotWidth}
                    height={60}
                    fill="none"
                    stroke="currentColor"
                    strokeOpacity={0.35}
                    strokeDasharray="4 4"
                    rx={4}
                  />
                  <text
                    x={x + slotWidth / 2}
                    y={height - 66}
                    textAnchor="middle"
                    fontSize={11}
                    fill="currentColor"
                    opacity={0.7}
                  >
                    Kosong
                  </text>
                  <text
                    x={x + slotWidth / 2}
                    y={height + 18}
                    textAnchor="middle"
                    fontSize={12}
                    fill="currentColor"
                  >
                    Bulan +{month}
                  </text>
                </g>
              )
            })}
          </svg>
          <p className="muted" style={{ marginTop: 8 }}>
            Status: {forecastStatusLabel(forecast)}
            {forecast?.reason ? ` — ${forecast.reason}` : ''}. Langkah berikutnya: jalankan simulasi
            kampanye yang disetujui lalu catat hasil pengukuran berstatus <code>COMPUTED</code> pada
            halaman Monitoring agar skenario proyeksi dapat dihitung dari data aktual.
          </p>
        </>
      )}
    </section>
  )
}
