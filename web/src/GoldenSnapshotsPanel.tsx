import { useEffect, useMemo, useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { api, type ApiGoldenCustomer } from './api'

const currency = new Intl.NumberFormat('id-ID', {
  style: 'currency',
  currency: 'IDR',
  maximumFractionDigits: 0,
})

const PAGE_SIZE = 10

export function GoldenSnapshotsPanel({ token, canReview }: { token: string | null; canReview: boolean }) {
  const [snapshots, setSnapshots] = useState<ApiGoldenCustomer[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [provenance, setProvenance] = useState<Record<string, unknown> | null>(null)
  const [selected, setSelected] = useState('')
  const [copiedId, setCopiedId] = useState('')
  const [query, setQuery] = useState('')
  const [pageIndex, setPageIndex] = useState(0)

  async function copyFullGoldenId(goldenId: string) {
    try {
      await navigator.clipboard.writeText(goldenId)
      setCopiedId(goldenId)
      window.setTimeout(() => {
        setCopiedId((current) => (current === goldenId ? '' : current))
      }, 2000)
    } catch {
      setCopiedId('')
    }
  }

  async function loadSnapshots(activeToken: string) {
    setLoading(true)
    setError('')
    try {
      setSnapshots(await api.goldenCustomers(activeToken))
    } catch (problem: unknown) {
      setError(problem instanceof Error ? problem.message : 'Gagal memuat snapshot pelanggan terpadu.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (!token) {
      setLoading(false)
      return
    }
    let active = true
    setLoading(true)
    setError('')
    void api
      .goldenCustomers(token)
      .then((rows) => {
        if (active) setSnapshots(rows)
      })
      .catch((problem: unknown) => {
        if (active) setError(problem instanceof Error ? problem.message : 'Gagal memuat snapshot pelanggan terpadu.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [token])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return snapshots
    return snapshots.filter(
      (row) =>
        row.golden_customer_id.toLowerCase().includes(q) ||
        row.identity_status.toLowerCase().includes(q) ||
        (row.lifecycle ?? '').toLowerCase().includes(q),
    )
  }, [snapshots, query])

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(pageIndex, totalPages - 1)
  const paged = filtered.slice(safePage * PAGE_SIZE, safePage * PAGE_SIZE + PAGE_SIZE)

  async function showLineage(goldenId: string) {
    if (!token || !canReview) return
    setSelected(goldenId)
    setProvenance(null)
    try {
      const details = await api.goldenProvenance(token, goldenId)
      setProvenance(details)
      setError('')
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'Gagal memuat provenance')
    }
  }

  return (
    <section className="panel golden-panel" aria-label="Golden Customer snapshots">
      <div className="panel-heading">
        <div>
          <span className="panel-kicker">ID PELANGGAN TERPADU · D4</span>
          <h2>Golden Customer — Snapshot PostgreSQL</h2>
          <p className="data-note">
            Data hasil pencocokan identitas pelanggan. Status SEMENTARA berarti belum disetujui.
          </p>
        </div>
        {snapshots.length > 0 && (
          <div className="search-box">
            <input
              type="search"
              value={query}
              onChange={(event) => {
                setQuery(event.target.value)
                setPageIndex(0)
              }}
              placeholder="Filter Golden ID atau status…"
              aria-label="Filter Golden ID"
            />
          </div>
        )}
      </div>

      {!token && <div className="empty-state">Login diperlukan untuk melihat snapshot asli.</div>}
      {token && loading && (
        <div className="empty-state" role="status">
          Memuat snapshot dari API…
        </div>
      )}
      {error && (
        <div className="api-alert" role="alert" style={{ marginBottom: 12 }}>
          <span>{error}</span>
          {token && (
            <button type="button" className="button button-secondary" onClick={() => void loadSnapshots(token)}>
              Coba lagi
            </button>
          )}
        </div>
      )}
      {token && !loading && !error && snapshots.length === 0 && (
        <div className="empty-state">
          Data pelanggan terpadu belum tersedia. Data muncul setelah impor data dan pencocokan identitas selesai. Hubungi admin data jika belum berjalan.
        </div>
      )}

      {paged.length > 0 && (
        <>
          <div className="data-table-wrap">
            <table className="customer-table">
              <thead>
                <tr>
                  <th>ID pelanggan terpadu</th>
                  <th>Cutoff</th>
                  <th>Retained revenue (IDR)</th>
                  <th>Lifecycle</th>
                  <th>Status identitas</th>
                  <th>Provenance</th>
                </tr>
              </thead>
              <tbody>
                {paged.map((row) => (
                  <tr key={row.golden_customer_id}>
                    <td>
                      <span className="golden-id-kv">
                        <code title={row.golden_customer_id}>{row.golden_customer_id.slice(0, 8)}</code>
                        <button
                          type="button"
                          className="copy-inline-btn"
                          aria-label={`Salin ID pelanggan terpadu ${row.golden_customer_id}`}
                          onClick={() => void copyFullGoldenId(row.golden_customer_id)}
                        >
                          {copiedId === row.golden_customer_id ? <Check size={12} /> : <Copy size={12} />}
                          {copiedId === row.golden_customer_id ? 'Tersalin' : 'Salin'}
                        </button>
                      </span>
                    </td>
                    <td>{new Date(row.cutoff_at).toLocaleDateString('id-ID')}</td>
                    <td>{currency.format(row.retained_revenue)}</td>
                    <td>{row.lifecycle ?? 'Belum tersedia'}</td>
                    <td>
                      <span
                        className={`status-badge status-${row.identity_status === 'APPROVED' ? 'approved' : 'pending'}`}
                        title={`Status aktual: ${row.identity_status}`}
                      >
                        <i />
                        {row.identity_status === 'PROVISIONAL'
                          ? 'SEMENTARA'
                          : row.identity_status === 'APPROVED'
                            ? 'DISETUJUI'
                            : row.identity_status}
                      </span>
                    </td>
                    <td>
                      {canReview ? (
                        <button
                          className="button button-secondary"
                          type="button"
                          onClick={() => void showLineage(row.golden_customer_id)}
                        >
                          Lihat
                        </button>
                      ) : (
                        <span className="profile-readonly">Akses terbatas</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {totalPages > 1 && (
            <div className="pagination-bar">
              <span>
                Halaman {safePage + 1} dari {totalPages} ({filtered.length} snapshot)
              </span>
              <div className="action-cell">
                <button
                  type="button"
                  className="button button-secondary"
                  disabled={safePage === 0}
                  onClick={() => setPageIndex((p) => Math.max(0, p - 1))}
                >
                  Sebelumnya
                </button>
                <button
                  type="button"
                  className="button button-secondary"
                  disabled={safePage >= totalPages - 1}
                  onClick={() => setPageIndex((p) => Math.min(totalPages - 1, p + 1))}
                >
                  Berikutnya
                </button>
              </div>
            </div>
          )}
        </>
      )}

      {selected && provenance && (
        <div className="override-box" aria-live="polite" style={{ marginTop: 16 }}>
          <b>Provenance: {selected}</b>
          <div className="nba-kv" style={{ marginTop: 8 }}>
            <span>
              Registry version: <b>{String((provenance.snapshot as ApiGoldenCustomer | undefined)?.identity_registry_version ?? '—')}</b>
            </span>
            <span>
              Source batch: <b>{String((provenance.snapshot as ApiGoldenCustomer | undefined)?.source_batch_id ?? '—')}</b>
            </span>
            <span>
              Source mappings: <b>{Array.isArray(provenance.mapping) ? provenance.mapping.length : 0}</b>
            </span>
            <span>
              Review audit entries: <b>{Array.isArray(provenance.review_audit) ? provenance.review_audit.length : 0}</b>
            </span>
          </div>
        </div>
      )}
    </section>
  )
}
