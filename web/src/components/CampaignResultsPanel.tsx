import { useState } from 'react'
import { api, type ApiCampaignResults } from '../api'

type Campaign = { apiId: number; name: string; status: string }

export function CampaignResultsPanel({
  token,
  campaigns,
  canRecord,
}: {
  token: string
  campaigns: Campaign[]
  canRecord: boolean
}) {
  const [campaignId, setCampaignId] = useState<number | null>(null)
  const [results, setResults] = useState<ApiCampaignResults | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [customer, setCustomer] = useState('')
  const [gross, setGross] = useState('')
  const [refund, setRefund] = useState('0')
  const [type, setType] = useState<'BOOKING' | 'PURCHASE' | 'MEMBERSHIP_RENEWAL' | 'UPGRADE'>('PURCHASE')
  const [notice, setNotice] = useState<string | null>(null)

  async function load(id: number) {
    setCampaignId(id)
    setError(null)
    try {
      setResults(await api.campaignResults(token, id))
    } catch (cause) {
      setResults(null)
      setError(cause instanceof Error ? cause.message : 'Hasil gagal dimuat.')
    }
  }

  async function recordOutcome() {
    if (campaignId === null) return
    setError(null)
    setNotice(null)
    try {
      const outcomeId = `ui-${campaignId}-${Date.now()}`
      const response = await api.recordCampaignOutcomes(token, campaignId, [
        {
          outcome_id: outcomeId,
          customer_ref: customer.trim(),
          conversion_type: type,
          occurred_at: new Date().toISOString(),
          gross_revenue: Number(gross),
          refund_amount: Number(refund || '0'),
        },
      ])
      setNotice(`Outcome tercatat: ${response.inserted} baru.`)
      await load(campaignId)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Outcome gagal dicatat.')
    }
  }

  return (
    <section className="panel nudge-draft-panel" aria-labelledby="campaign-results-title" style={{ marginTop: 14 }}>
      <div className="panel-heading">
        <h2 id="campaign-results-title">Hasil kampanye (teramati, bukan dampak)</h2>
        <p className="muted">
          Incremental hanya dihitung bila kelompok kontrol tercatat. Saat ini belum tercatat.
        </p>
      </div>

      <label className="field-label">
        Kampanye
        <select value={campaignId ?? ''} onChange={(event) => void load(Number(event.target.value))}>
          <option value="" disabled>
            Pilih kampanye
          </option>
          {campaigns.map((campaign) => (
            <option key={campaign.apiId} value={campaign.apiId}>
              {campaign.name} ({campaign.status})
            </option>
          ))}
        </select>
      </label>

      {error && <div className="api-alert" role="alert"><span>{error}</span></div>}
      {notice && <p className="muted" role="status">{notice}</p>}

      {results && (
        <div style={{ marginTop: 12 }}>
          <p>
            Status: <strong>{results.status === 'AWAITING_OUTCOMES' ? 'Menunggu outcome' : 'Teramati'}</strong>
            {' · '}Kontak tersimpan: {results.touchpoints_recorded}
          </p>
          {results.observed ? (
            <p>
              Konversi: <strong>{results.observed.conversions}</strong> · Pendapatan kotor:{' '}
              <strong>Rp{results.observed.gross_revenue.toLocaleString('id-ID')}</strong> · Setelah refund:{' '}
              <strong>Rp{results.observed.refund_adjusted_revenue.toLocaleString('id-ID')}</strong> · Teratribusi (last-touch):{' '}
              <strong>{results.observed.attributed_conversions}</strong>
            </p>
          ) : (
            <p className="empty-state">{results.reason}</p>
          )}
          <p className="muted">Incremental: tidak tersedia. {results.incremental.reason}</p>
          <p className="muted">{results.reporting_note}</p>
        </div>
      )}

      {canRecord && campaignId !== null && (
        <details>
          <summary>Catat outcome nyata (admin/analis)</summary>
          <div className="form-grid-2">
            <label className="field-label">
              ID pelanggan (Golden)
              <input value={customer} onChange={(event) => setCustomer(event.target.value)} />
            </label>
            <label className="field-label">
              Jenis konversi
              <select value={type} onChange={(event) => setType(event.target.value as typeof type)}>
                <option value="PURCHASE">PURCHASE</option>
                <option value="BOOKING">BOOKING</option>
                <option value="MEMBERSHIP_RENEWAL">MEMBERSHIP_RENEWAL</option>
                <option value="UPGRADE">UPGRADE</option>
              </select>
            </label>
            <label className="field-label">
              Pendapatan kotor, IDR
              <input inputMode="numeric" value={gross} onChange={(event) => setGross(event.target.value)} />
            </label>
            <label className="field-label">
              Refund, IDR
              <input inputMode="numeric" value={refund} onChange={(event) => setRefund(event.target.value)} />
            </label>
          </div>
          <button type="button" className="button button-primary" onClick={recordOutcome} disabled={!customer || !gross}>
            Catat outcome
          </button>
        </details>
      )}
    </section>
  )
}
