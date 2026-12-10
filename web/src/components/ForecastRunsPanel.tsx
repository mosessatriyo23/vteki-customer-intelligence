import { useEffect, useState } from 'react'
import { Calculator, History, Sparkles } from 'lucide-react'
import { api, type ApiForecastRun } from '../api'
import { GENERATOR_BATCH_ID } from '../generatorDataset'
import './ForecastRunsPanel.css'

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
      <header className="forecast-runs__header">
        <div className="forecast-runs__kicker-row">
          <span className="forecast-runs__kicker">PENYIMPANAN &amp; SKENARIO FORECAST</span>
          <span className="provenance-pill provenance-pill-provisional">ASSUMPTION_ONLY (SKENARIO)</span>
        </div>
        <h2 id="forecast-runs-title" className="forecast-runs__title">
          Simpan forecast &amp; skenario kampanye
        </h2>
        <p className="forecast-runs__subtitle">
          Forecast disimpan bersama parameter input dan provenance batch. Skenario kampanye hanya berupa asumsi pengguna dan tidak masuk angka utama proyeksi.
        </p>
      </header>

      <div className="forecast-runs__grid">
        <label className="forecast-runs__field">
          <span className="forecast-runs__label">ID batch sumber (64 hex)</span>
          <input
            className="forecast-runs__input forecast-runs__input--mono"
            value={batchId}
            onChange={(event) => setBatchId(event.target.value)}
            placeholder="64 karakter hex SHA-256 batch"
          />
          <span className="forecast-runs__hint">Hanya batch generator PUBLISHED pada allowlist yang diterima.</span>
        </label>

        <label className="forecast-runs__field">
          <span className="forecast-runs__label">Horizon (bulan)</span>
          <select
            className="forecast-runs__select"
            value={horizon}
            onChange={(event) => setHorizon(Number(event.target.value) as 1 | 2 | 3)}
          >
            <option value={1}>1 bulan</option>
            <option value={2}>2 bulan</option>
            <option value={3}>3 bulan</option>
          </select>
          <span className="forecast-runs__hint">Rentang proyeksi baseline jangka pendek (1–3 bulan).</span>
        </label>

        <label className="forecast-runs__field">
          <span className="forecast-runs__label">Ukuran audiens rencana (opsional)</span>
          <input
            className="forecast-runs__input"
            inputMode="numeric"
            value={audience}
            onChange={(event) => setAudience(event.target.value)}
            placeholder="Contoh: 50"
          />
          <span className="forecast-runs__hint">Isi bersama asumsi incremental untuk simulasi dampak skenario.</span>
        </label>

        <label className="forecast-runs__field">
          <span className="forecast-runs__label">Asumsi incremental per pelanggan, IDR (opsional)</span>
          <input
            className="forecast-runs__input"
            inputMode="numeric"
            value={incrementalRpc}
            onChange={(event) => setIncrementalRpc(event.target.value)}
            placeholder="Contoh: 250000"
          />
          <span className="forecast-runs__hint">Nilai asumsi per pelanggan (IDR); dihitung terpisah dari baseline.</span>
        </label>
      </div>

      <div className="forecast-runs__actions">
        <button
          type="button"
          className="button button-primary"
          onClick={submit}
          disabled={busy || batchId.trim() === ''}
        >
          <Calculator size={15} aria-hidden="true" />
          <span>{busy ? 'Menyimpan…' : 'Hitung & simpan forecast'}</span>
        </button>

        {history.length > 0 && (
          <div className="forecast-runs__history" aria-label="Riwayat run forecast">
            <History size={14} aria-hidden="true" />
            <span>Riwayat terbaru:</span>
            {history.slice(0, 5).map((item) => (
              <span key={item.run_id} className="forecast-runs__pill">
                #{item.run_id}
              </span>
            ))}
          </div>
        )}
      </div>

      {error && (
        <p className="forecast-runs__error" role="alert">
          {error}
        </p>
      )}

      {run && segments && (
        <div className="forecast-runs__result">
          <div className="forecast-runs__result-meta">
            <span className="forecast-runs__pill">
              Forecast {run.forecast_id.slice(0, 12)}… tersimpan (run #{run.run_id})
            </span>
            <span className={`forecast-runs__pill ${segments.status === 'AVAILABLE' ? 'forecast-runs__pill--ok' : 'forecast-runs__pill--warn'}`}>
              Segmen: {segments.status === 'AVAILABLE' ? 'Tersedia' : 'Tidak tersedia'}
            </span>
            <span className={`forecast-runs__pill ${segments.reconciliation.matches_company_total ? 'forecast-runs__pill--ok' : 'forecast-runs__pill--warn'}`}>
              Rekonsiliasi total perusahaan: {segments.reconciliation.matches_company_total ? 'Sesuai' : 'Tidak sesuai'}
            </span>
          </div>

          <p className="muted" style={{ margin: 0 }}>{segments.basis}</p>

          <div className="forecast-runs__table-wrap" role="region" aria-label="Tabel proyeksi per segmen" tabIndex={0}>
            <table className="forecast-runs__table">
              <caption>Per segmen</caption>
              <thead>
                <tr>
                  <th scope="col">Segmen</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="forecast-runs__num">Teramati (total)</th>
                  <th scope="col" className="forecast-runs__num">Proyeksi bulan 1</th>
                </tr>
              </thead>
              <tbody>
                {segments.items.map((item) => (
                  <tr key={item.segment}>
                    <td>{item.segment}</td>
                    <td>{item.status === 'FORECASTED' ? 'Diramalkan' : 'Dikecualikan: riwayat kurang'}</td>
                    <td className="forecast-runs__num">{item.observed_total.toLocaleString('id-ID')}</td>
                    <td className="forecast-runs__num">
                      {item.projections?.[0] ? Math.round(item.projections[0].point_forecast).toLocaleString('id-ID') : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p className="muted" style={{ margin: 0 }}>
            Transaksi tanpa identitas terpetakan: {Math.round(segments.unmapped_revenue).toLocaleString('id-ID')}
            {' · '}Tanpa snapshot segmen: {Math.round(segments.no_snapshot_revenue).toLocaleString('id-ID')}
          </p>

          {scenario && (
            <div className="forecast-runs__scenario" aria-label="Skenario kampanye">
              <p>
                <Sparkles size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} aria-hidden="true" />
                <strong>{scenario.label}</strong> · tidak masuk angka utama
              </p>
              {scenario.status === 'AVAILABLE' && scenario.projection ? (
                <p>
                  Tambahan skenario (asumsi): <strong>{Math.round(scenario.projection.incremental_total).toLocaleString('id-ID')} IDR</strong>
                </p>
              ) : (
                <p className="muted">Skenario tidak tersedia: {scenario.reason}</p>
              )}
              {scenario.note && <p className="muted">{scenario.note}</p>}
            </div>
          )}
        </div>
      )}
    </section>
  )
}
