import { useEffect, useState } from 'react'
import { api, getStoredToken, type ApiReviewQueueItem } from '../api'

export function IdentityReviewQueuePanel() {
  const [items, setItems] = useState<ApiReviewQueueItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [rationale, setRationale] = useState('')
  const [busyId, setBusyId] = useState<number | null>(null)

  async function load() {
    const token = getStoredToken()
    if (!token) return
    setLoading(true)
    try {
      setItems(await api.reviewQueue(token, 'PENDING'))
      setError('')
    } catch (failure) {
      setError(
        failure instanceof Error && /403|Insufficient/i.test(failure.message)
          ? 'Peran Anda tidak memiliki akses ke antrean review identitas.'
          : failure instanceof Error
            ? failure.message
            : 'Gagal memuat antrean review.',
      )
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  async function decide(item: ApiReviewQueueItem, action: 'APPROVE_MERGE' | 'REJECT_KEEP_SEPARATE') {
    const token = getStoredToken()
    if (!token) return
    setBusyId(item.id)
    setError('')
    setNotice('')
    try {
      const result = await api.decideReviewQueueItem(token, item.id, action, rationale.trim())
      setNotice(`Kasus #${item.id} diputuskan: ${result.status}.`)
      setRationale('')
      await load()
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Keputusan gagal disimpan.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section className="panel nudge-draft-panel" aria-label="Antrean review identitas" style={{ marginBottom: 14 }}>
      <div className="panel-heading">
        <div>
          <span className="panel-kicker">ANTREAN REVIEW IDENTITAS</span>
          <h2>Kasus yang perlu keputusan manusia</h2>
        </div>
      </div>
      {error && (
        <div className="api-alert" role="alert">
          <span>{error}</span>
        </div>
      )}
      {notice && <p className="campaign-execution-note" role="status">{notice}</p>}
      {loading && <p className="muted">Memuat antrean…</p>}
      {!loading && items.length === 0 && !error && <p className="muted">Tidak ada kasus review yang menunggu.</p>}
      {items.length > 0 && (
        <>
          <label className="field-label">
            Alasan keputusan (min. 5 karakter)
            <input value={rationale} onChange={(event) => setRationale(event.target.value)} placeholder="Jelaskan dasar keputusan" />
          </label>
          <div className="data-table-wrap">
            <table className="campaign-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Sumber</th>
                  <th>Skor heuristik</th>
                  <th>Alasan sistem</th>
                  <th>Keputusan</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id}>
                    <td>{item.id}</td>
                    <td>
                      {item.left_source_id} ↔ {item.right_source_id}
                    </td>
                    <td>{item.heuristic_score.toFixed(2)}</td>
                    <td>{item.reason}</td>
                    <td>
                      <div className="action-cell">
                        <button
                          className="button button-secondary"
                          disabled={busyId !== null || rationale.trim().length < 5 || !item.left_golden_id || !item.right_golden_id}
                          onClick={() => void decide(item, 'APPROVE_MERGE')}
                        >
                          Gabungkan
                        </button>
                        <button
                          className="button button-secondary"
                          disabled={busyId !== null || rationale.trim().length < 5}
                          onClick={() => void decide(item, 'REJECT_KEEP_SEPARATE')}
                        >
                          Pisahkan
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}
