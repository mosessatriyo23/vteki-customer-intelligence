import { useState } from 'react'
import { api, getStoredToken } from '../api'

export function GoldenIdentityApproval() {
  const [goldenId, setGoldenId] = useState('')
  const [rationale, setRationale] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function approve() {
    const token = getStoredToken()
    if (!token) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const result = await api.approveGoldenIdentity(token, goldenId.trim(), rationale.trim())
      setNotice(`Golden ID ${result.golden_customer_id} disetujui (sebelumnya ${result.previous_status}).`)
      setGoldenId('')
      setRationale('')
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Approval identitas gagal.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel nudge-draft-panel" aria-label="Approval identitas Golden" style={{ marginBottom: 14 }}>
      <div className="panel-heading">
        <div>
          <span className="panel-kicker">APPROVAL GOLDEN ID</span>
          <h2>Setujui identitas pelanggan</h2>
        </div>
      </div>
      <p className="campaign-execution-note">
        Approval ditolak selama masih ada kasus review yang belum diputuskan untuk Golden ID tersebut.
      </p>
      {error && (
        <div className="api-alert" role="alert">
          <span>{error}</span>
        </div>
      )}
      {notice && <p className="campaign-execution-note" role="status">{notice}</p>}
      <label className="field-label">
        Golden ID
        <input value={goldenId} onChange={(event) => setGoldenId(event.target.value)} placeholder="UUID Golden Customer" />
      </label>
      <label className="field-label">
        Alasan approval (min. 5 karakter)
        <input value={rationale} onChange={(event) => setRationale(event.target.value)} />
      </label>
      <div className="action-cell" style={{ marginTop: 8 }}>
        <button className="button button-primary" disabled={busy || goldenId.trim().length < 3 || rationale.trim().length < 5} onClick={() => void approve()}>
          Setujui identitas Golden
        </button>
      </div>
    </section>
  )
}
