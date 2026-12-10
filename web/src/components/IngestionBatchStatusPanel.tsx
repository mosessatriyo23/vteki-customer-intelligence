import { useEffect, useState } from 'react'
import { api, type ApiIngestionBatchDetail, type ApiIngestionBatchSummary } from '../api'

export function IngestionBatchStatusPanel({ token }: { token: string }) {
  const [batches, setBatches] = useState<ApiIngestionBatchSummary[] | null>(null)
  const [emptyMessage, setEmptyMessage] = useState<string | null>(null)
  const [notPersisted, setNotPersisted] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<ApiIngestionBatchDetail | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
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
  }, [token])

  useEffect(() => {
    if (!selectedId) return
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
  }, [token, selectedId])

  return (
    <section className="panel ingestion-status" aria-labelledby="ingestion-status-title">
      <div className="panel-heading">
        <h2 id="ingestion-status-title">Status ingest &amp; kualitas data per batch</h2>
        <p className="muted">Hanya membaca. Tidak menampilkan isi payload sumber.</p>
      </div>

      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}

      {batches && batches.length === 0 && (
        <p className="empty-state">{emptyMessage ?? 'Belum ada batch yang dimuat.'}</p>
      )}

      {batches && batches.length > 0 && (
        <>
          <table className="data-table compact">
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
                <tr
                  key={batch.batch_id}
                  className={batch.batch_id === selectedId ? 'is-selected' : undefined}
                  onClick={() => setSelectedId(batch.batch_id)}
                >
                  <td className="mono">{batch.batch_id.slice(0, 12)}…</td>
                  <td>{batch.status}</td>
                  <td>{batch.as_of_date ?? '—'}</td>
                  <td>{batch.loaded_rows_total}</td>
                  <td>{batch.loaded_at ? new Date(batch.loaded_at).toLocaleString('id-ID') : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {detail && detail.batch_id === selectedId && (
            <div className="ingestion-detail">
              <p>
                Validasi: <strong>{detail.validation_state === 'VALIDATED_AND_LOADED' ? 'Lolos & dimuat' : 'Perlu tinjauan'}</strong>
                {' · '}Konsistensi jumlah baris dengan manifest:{' '}
                <strong>{detail.row_counts_consistent_with_manifest ? 'Sesuai' : 'Tidak sesuai'}</strong>
              </p>
              <p className="muted">
                Generator {detail.manifest.generator ?? '—'} · seed {detail.manifest.seed ?? '—'} · periode{' '}
                {detail.manifest.observation_from ?? '—'} s.d. {detail.manifest.observation_to ?? '—'}
              </p>
              <table className="data-table compact">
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
                      <td className="mono" title={row.sha256 ?? undefined}>
                        {row.sha256 ? `${row.sha256.slice(0, 12)}…` : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {detail.rejection_reasons && (
                <p className="form-error">
                  Alasan penolakan: {Object.entries(detail.rejection_reasons).map(([k, v]) => `${k} (${v})`).join(', ')}
                </p>
              )}
            </div>
          )}
        </>
      )}

      {notPersisted && <p className="muted">{notPersisted}</p>}
    </section>
  )
}
