import { useState } from 'react'
import { api, type ApiAudiencePreview } from '../api'

const LIFECYCLE_OPTIONS = [
  'ACTIVE', 'AT_RISK', 'CHURNED', 'DORMANT', 'LOYAL', 'NEW', 'OCCASIONAL', 'REACTIVATED',
] as const
const BAND_OPTIONS = ['LOW', 'MEDIUM', 'HIGH', 'VERY_HIGH'] as const

const REASON_LABEL: Record<string, string> = {
  IDENTITY_NOT_APPROVED: 'Identitas Golden belum disetujui',
  LIFECYCLE_NOT_SELECTED: 'Segmen lifecycle tidak dipilih',
  NO_APPROVED_SCORE: 'Tidak ada skor yang disetujui',
  SCORE_EXPIRED: 'Skor sudah kedaluwarsa',
  BAND_NOT_SELECTED: 'Band skor tidak dipilih',
}

function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value]
}

export function AudiencePreviewPanel({ token }: { token: string }) {
  const [lifecycles, setLifecycles] = useState<string[]>(['LOYAL', 'AT_RISK'])
  const [bands, setBands] = useState<string[]>(['HIGH', 'VERY_HIGH'])
  const [preview, setPreview] = useState<ApiAudiencePreview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function run() {
    setBusy(true)
    setError(null)
    try {
      setPreview(await api.campaignAudiencePreview(token, { lifecycle: lifecycles, band: bands }))
    } catch (cause) {
      setPreview(null)
      const message = cause instanceof Error ? cause.message : 'Pratinjau gagal dimuat.'
      setError(
        message.includes('403') || message.toLowerCase().includes('pembaca model')
          ? 'Pratinjau berbasis skor hanya tersedia untuk peran Admin dan Analis (kebijakan akses skor).'
          : message,
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel nudge-draft-panel" aria-labelledby="audience-preview-title" style={{ marginBottom: 14 }}>
      <div className="panel-heading">
        <h2 id="audience-preview-title">Pratinjau audiens: segmen + skor</h2>
        <p className="muted">
          Hanya membaca. Skor berasal dari run yang sudah ditinjau dan diberi izin pakai. Consent dan
          kelayakan diterapkan saat keputusan NBA.
        </p>
      </div>

      <fieldset style={{ border: 0, padding: 0, margin: '0 0 12px' }}>
        <legend>Segmen lifecycle</legend>
        {LIFECYCLE_OPTIONS.map((value) => (
          <label key={value} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, marginRight: 14 }}>
            <input
              type="checkbox"
              checked={lifecycles.includes(value)}
              onChange={() => setLifecycles(toggle(lifecycles, value))}
            />
            {value}
          </label>
        ))}
      </fieldset>

      <fieldset style={{ border: 0, padding: 0, margin: '0 0 12px' }}>
        <legend>Band churn</legend>
        {BAND_OPTIONS.map((value) => (
          <label key={value} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, marginRight: 14 }}>
            <input
              type="checkbox"
              checked={bands.includes(value)}
              onChange={() => setBands(toggle(bands, value))}
            />
            {value}
          </label>
        ))}
      </fieldset>

      <button type="button" className="button button-primary" onClick={run} disabled={busy}>
        {busy ? 'Memuat…' : 'Pratinjau audiens'}
      </button>

      {error && (
        <div className="api-alert" role="alert">
          <span>{error}</span>
        </div>
      )}

      {preview && (
        <div style={{ marginTop: 14 }}>
          <p role="status">
            Kandidat: <strong>{preview.raw_count}</strong> · Lolos: <strong>{preview.final_count}</strong>
          </p>

          {Object.keys(preview.removed_counts_by_reason).length > 0 && (
            <div className="data-table-wrap"><table className="campaign-table">
              <caption>Tersaring per alasan (pemeriksaan pertama yang gagal)</caption>
              <thead>
                <tr>
                  <th>Alasan</th>
                  <th>Jumlah</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(preview.removed_counts_by_reason).map(([reason, count]) => (
                  <tr key={reason}>
                    <td>{REASON_LABEL[reason] ?? reason}</td>
                    <td>{count}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          )}

          <div className="data-table-wrap"><table className="campaign-table">
            <caption>Pelanggan lolos{preview.included_truncated ? ' (sebagian ditampilkan)' : ''}</caption>
            <thead>
              <tr>
                <th>Golden ID</th>
                <th>Lifecycle</th>
                <th>Band</th>
                <th>Skor</th>
                <th>Kode alasan</th>
              </tr>
            </thead>
            <tbody>
              {preview.included.length === 0 && (
                <tr>
                  <td colSpan={5}>Kosong: tidak ada pelanggan yang lolos filter ini.</td>
                </tr>
              )}
              {preview.included.map((row) => (
                <tr key={row.golden_customer_id}>
                  <td>{row.golden_customer_id}</td>
                  <td>{row.lifecycle}</td>
                  <td>{row.churn_band}</td>
                  <td>{row.churn_score?.toFixed(3) ?? '—'}</td>
                  <td>{row.reason_codes.join(', ')}</td>
                </tr>
              ))}
            </tbody>
          </table></div>

          <p className="muted">{preview.consent_and_eligibility}</p>
        </div>
      )}
    </section>
  )
}
