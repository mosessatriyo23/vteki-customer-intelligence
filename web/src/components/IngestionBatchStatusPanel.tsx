import { useEffect, useState } from 'react'
import { api, type ApiIngestionBatchDetail, type ApiIngestionBatchSummary } from '../api'

export function IngestionBatchStatusPanel({ token }: { token: string }) {
  const [batches, setBatches] = useState<ApiIngestionBatchSummary[] | null>(null)
  const [emptyMessage, setEmptyMessage] = useState<string | null>(null)
  const [notPersisted, setNotPersisted] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<ApiIngestionBatchDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [open, setOpen] = useState(false)

  // Loaded on request so the customer page does not start with two extra queries.
  useEffect(() => {
    if (!open) return
    let active = true
    api
      .ingestionBatches(token)
      .then((response) => {
        if (!active) return
        setBatches(response.batches)
        setEmptyMessage(response.empty_message)
        setNotPersisted(response.not_persisted_note)
        if (response.batches.length > 0) setSelectedId(response.batches[0].batch_id)
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Status ingest gagal dimuat.')
      })
    return () => {
      active = false
    }
  }, [token, open])

  useEffect(() => {
    if (!open || !selectedId) return
    let active = true
    api
      .ingestionBatch(token, selectedId)
      .then((response) => {
        if (active) setDetail(response)
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Detail batch gagal dimuat.')
      })
    return () => {
      active = false
    }
  }, [token, open, selectedId])

  return (
    <section className="panel nudge-draft-panel" aria-labelledby="ingestion-status-title" style={{ marginTop: 14 }}>
      <div className="panel-heading">
        <h2 id="ingestion-status-title">Status ingest &amp; kualitas data per batch</h2>
        <button type="button" className="button button-secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? 'Tutup' : 'Tampilkan'}
        </button>
      </div>
      <p className="muted">Hanya membaca. Tidak menampilkan isi payload sumber.</p>

      {open && (
        <>
          {error && (
            <div className="api-alert" role="alert">
              <span>{error}</span>
            </div>
          )}

          {batches && batches.length === 0 && (
            <p className="empty-state">{emptyMessage ?? 'Belum ada batch yang dimuat.'}</p>
          )}

          {batches && batches.length > 0 && (
            <>
              <div className="data-table-wrap"><table className="campaign-table">
                <caption>Batch terbaru</caption>
                <thead>
                  <tr>
                    <th>Batch</th>
                    <th>Status</th>
                    <th>Tanggal acuan</th>
                    <th>Baris dimuat</th>
                    <th>Dimuat</th>
                  </tr>
                </thead>
                <tbody>
                  {batches.map((batch) => (
                    <tr key={batch.batch_id}>
                      <td>
                        <button
                          type="button"
                          className="button button-secondary"
                          aria-pressed={batch.batch_id === selectedId}
                          onClick={() => setSelectedId(batch.batch_id)}
                        >
                          {batch.batch_id.slice(0, 12)}…
                        </button>
                      </td>
                      <td>{batch.status}</td>
                      <td>{batch.as_of_date ?? '—'}</td>
                      <td>{batch.loaded_rows_total}</td>
                      <td>{batch.loaded_at ? new Date(batch.loaded_at).toLocaleString('id-ID') : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>

              {detail && detail.batch_id === selectedId && (
                <div>
                  <p>
                    Validasi: <strong>{detail.validation_state === 'VALIDATED_AND_LOADED' ? 'Lolos & dimuat' : 'Perlu tinjauan'}</strong>
                    {' · '}Konsistensi jumlah baris dengan manifest:{' '}
                    <strong>{detail.row_counts_consistent_with_manifest ? 'Sesuai' : 'Tidak sesuai'}</strong>
                  </p>
                  <p className="muted">
                    Generator {detail.manifest.generator ?? '—'} · seed {detail.manifest.seed ?? '—'} · periode{' '}
                    {detail.manifest.observation_from ?? '—'} s.d. {detail.manifest.observation_to ?? '—'}
                  </p>
                  <div className="data-table-wrap"><table className="campaign-table">
                    <caption>Per tabel</caption>
                    <thead>
                      <tr>
                        <th>Tabel</th>
                        <th>Diharapkan</th>
                        <th>Dimuat</th>
                        <th>Baris mentah</th>
                        <th>Checksum (SHA-256)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.tables.map((row) => (
                        <tr key={row.table}>
                          <td>{row.table}</td>
                          <td>{row.expected_rows ?? '—'}</td>
                          <td>{row.loaded_rows ?? '—'}</td>
                          <td>{row.staged_raw_rows}</td>
                          <td title={row.sha256 ?? undefined}>
                            {row.sha256 ? `${row.sha256.slice(0, 12)}…` : '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table></div>
                  {detail.rejection_reasons && (
                    <p className="field-error">
                      Alasan penolakan: {Object.entries(detail.rejection_reasons).map(([k, v]) => `${k} (${v})`).join(', ')}
                    </p>
                  )}
                </div>
              )}
            </>
          )}

          {notPersisted && <p className="muted">{notPersisted}</p>}
        </>
      )}
    </section>
  )
}
