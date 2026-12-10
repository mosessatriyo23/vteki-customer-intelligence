import { useEffect, useState } from 'react'
import { api, type ApiForecastRun } from '../api'
import { GENERATOR_BATCH_ID } from '../generatorDataset'

export function ForecastRunsPanel({ token, canRun }: { token: string; canRun: boolean }) {
  const [batchId, setBatchId] = useState(GENERATOR_BATCH_ID)
  const [horizon, setHorizon] = useState<1 | 2 | 3>(3)
  const [audience, setAudience] = useState('')
  const [incrementalRpc, setIncrementalRpc] = useState('')
  const [run, setRun] = useState<ApiForecastRun | null>(null)
  const [history, setHistory] = useState<Array<{ run_id: number; forecast_id: string; created_at: string; has_scenario: boolean }>>([])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!canRun) return
    api.listForecastRuns(token)
      .then((response) => setHistory(Array.isArray(response?.runs) ? response.runs : []))
      .catch(() => setHistory([]))
  }, [token, canRun])

  if (!canRun) return null

  async function submit() {
    setBusy(true)
    setError(null)
    try {
      const scenarioGiven = audience.trim() !== '' || incrementalRpc.trim() !== ''
      const payload = {
        source_batch_id: batchId.trim(),
        horizon_months: horizon,
        ...(scenarioGiven
          ? {
              scenario: {
                planned_audience_size: Number(audience),
                assumed_incremental_revenue_per_customer: Number(incrementalRpc),
              },
            }
          : {}),
      }
      const response = await api.createForecastRun(token, payload)
      setRun(response)
      setHistory((current) => [
        { run_id: response.run_id, forecast_id: response.forecast_id, created_at: response.created_at, has_scenario: response.result.scenario !== null },
        ...current,
      ])
    } catch (cause) {
      setRun(null)
      setError(cause instanceof Error ? cause.message : 'Forecast gagal dibuat.')
    } finally {
      setBusy(false)
    }
  }

  const segments = run?.result.segments
  const scenario = run?.result.scenario

  return (
    <section className="panel forecast-runs" aria-labelledby="forecast-runs-title">
      <div className="panel-heading">
        <h2 id="forecast-runs-title">Simpan forecast &amp; skenario kampanye</h2>
        <p className="muted">
          Forecast disimpan dengan input-nya. Skenario hanya asumsi pengguna dan tidak masuk angka utama.
        </p>
      </div>

      <div className="form-row">
        <label>
          ID batch sumber (64 hex)
          <input value={batchId} onChange={(event) => setBatchId(event.target.value)} />
        </label>
        <label>
          Horizon (bulan)
          <select value={horizon} onChange={(event) => setHorizon(Number(event.target.value) as 1 | 2 | 3)}>
            <option value={1}>1</option>
            <option value={2}>2</option>
            <option value={3}>3</option>
          </select>
        </label>
        <label>
          Ukuran audiens rencana (opsional)
          <input inputMode="numeric" value={audience} onChange={(event) => setAudience(event.target.value)} />
        </label>
        <label>
          Asumsi incremental per pelanggan, IDR (opsional)
          <input inputMode="numeric" value={incrementalRpc} onChange={(event) => setIncrementalRpc(event.target.value)} />
        </label>
      </div>

      <button type="button" className="primary-button" onClick={submit} disabled={busy || batchId.trim() === ''}>
        {busy ? 'Menyimpan…' : 'Hitung & simpan forecast'}
      </button>

      {error && <p className="form-error" role="alert">{error}</p>}

      {run && segments && (
        <div className="forecast-result">
          <p className="muted">Forecast {run.forecast_id.slice(0, 12)}… tersimpan (run #{run.run_id}).</p>
          <p>
            Segmen: <strong>{segments.status === 'AVAILABLE' ? 'Tersedia' : 'Tidak tersedia'}</strong>
            {' · '}Rekonsiliasi dengan total perusahaan:{' '}
            <strong>{segments.reconciliation.matches_company_total ? 'Sesuai' : 'Tidak sesuai'}</strong>
          </p>
          <p className="muted">{segments.basis}</p>
          <table className="data-table compact">
            <caption>Per segmen</caption>
            <thead>
              <tr>
                <th>Segmen</th>
                <th>Status</th>
                <th>Teramati (total)</th>
                <th>Proyeksi bulan 1</th>
              </tr>
            </thead>
            <tbody>
              {segments.items.map((item) => (
                <tr key={item.segment}>
                  <td>{item.segment}</td>
                  <td>{item.status === 'FORECASTED' ? 'Diramalkan' : 'Dikecualikan: riwayat kurang'}</td>
                  <td>{item.observed_total.toLocaleString('id-ID')}</td>
                  <td>{item.projections?.[0] ? Math.round(item.projections[0].point_forecast).toLocaleString('id-ID') : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted">
            Transaksi tanpa identitas terpetakan: {Math.round(segments.unmapped_revenue).toLocaleString('id-ID')}
            {' · '}Tanpa snapshot segmen: {Math.round(segments.no_snapshot_revenue).toLocaleString('id-ID')}
          </p>

          {scenario && (
            <div className="scenario-block" aria-label="Skenario kampanye">
              <p>
                <strong>{scenario.label}</strong> · tidak masuk angka utama
              </p>
              {scenario.status === 'AVAILABLE' && scenario.projection ? (
                <p>
                  Tambahan skenario (asumsi): {Math.round(scenario.projection.incremental_total).toLocaleString('id-ID')} IDR
                </p>
              ) : (
                <p className="muted">Skenario tidak tersedia: {scenario.reason}</p>
              )}
              {scenario.note && <p className="muted">{scenario.note}</p>}
            </div>
          )}
        </div>
      )}

      {history.length > 0 && (
        <p className="muted">Riwayat terbaru: {history.slice(0, 5).map((item) => `#${item.run_id}`).join(', ')}</p>
      )}
    </section>
  )
}
