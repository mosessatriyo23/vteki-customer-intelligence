import { useEffect, useMemo, useState } from 'react'
import { Check, Copy, RotateCcw } from 'lucide-react'
import { api, type ApiGoldenCustomer } from './api'

const currency = new Intl.NumberFormat('id-ID', {
  style: 'currency',
  currency: 'IDR',
  maximumFractionDigits: 0,
})

const PAGE_SIZE = 10

function formatSnapshotDate(raw: string | null | undefined): string {
  if (!raw) return 'Belum tersedia'
  const parsed = new Date(raw)
  if (Number.isNaN(parsed.getTime())) return 'Belum tersedia'
  return new Intl.DateTimeFormat('id-ID', { dateStyle: 'medium' }).format(parsed)
}

export function GoldenSnapshotsPanel({ token, canReview }: { token: string | null; canReview: boolean }) {
  const [snapshots, setSnapshots] = useState<ApiGoldenCustomer[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [provenance, setProvenance] = useState<Record<string, unknown> | null>(null)
  const [selected, setSelected] = useState('')
  const [copiedId, setCopiedId] = useState('')
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [batchFilter, setBatchFilter] = useState('all')
  const [pageIndex, setPageIndex] = useState(0)
  const [reloadTick, setReloadTick] = useState(0)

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

  useEffect(() => {
    if (!token) {
      setLoading(false)
      return
    }
    let active = true
    setLoading(true)
    setError('')
    void api
      .goldenCustomers(token, {
        limit: 200,
        identity_status: statusFilter === 'all' ? undefined : statusFilter,
        source_batch_id: batchFilter === 'all' ? undefined : batchFilter,
      })
      .then((rows) => {
        if (active) setSnapshots(Array.isArray(rows) ? rows : [])
      })
      .catch((problem: unknown) => {
        if (active) {
          setSnapshots([])
          setError(problem instanceof Error ? problem.message : 'Gagal memuat snapshot pelanggan terpadu.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [token, statusFilter, batchFilter, reloadTick])

  const batchOptions = useMemo(
    () => [...new Set(snapshots.map((row) => row.source_batch_id).filter(Boolean))].sort(),
    [snapshots],
  )

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return snapshots
    return snapshots.filter(
      (row) =>
        row.golden_customer_id.toLowerCase().includes(q) ||
        row.identity_status.toLowerCase().includes(q) ||
        (row.lifecycle ?? '').toLowerCase().includes(q) ||
        (row.rfm_code ?? '').toLowerCase().includes(q) ||
        (row.crm_customer_name ?? '').toLowerCase().includes(q) ||
        row.source_batch_id.toLowerCase().includes(q),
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
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <span className="panel-kicker">ID PELANGGAN TERPADU · D4</span>
            {snapshots.some((row) => row.is_simulated) && (
              <span className="provenance-pill provenance-pill-provisional">Data Contoh</span>
            )}
          </div>
          <h2>Golden Customer — Snapshot PostgreSQL ({filtered.length})</h2>
          <p className="data-note">
            Data hasil pencocokan identitas dari <code>customer360.profile_snapshots</code>. Status PROVISIONAL berarti belum disetujui.
          </p>
        </div>
        {token && (
          <div className="action-cell" style={{ flexWrap: 'wrap', gap: 8 }}>
            <div className="search-box">
              <input
                type="search"
                value={query}
                onChange={(event) => {
                  setQuery(event.target.value)
                  setPageIndex(0)
                }}
                placeholder="Cari Golden ID, lifecycle, RFM…"
                aria-label="Filter Golden ID"
              />
            </div>
            <select
              aria-label="Filter status Golden Snapshot"
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value)
                setPageIndex(0)
              }}
            >
              <option value="all">Semua status</option>
              <option value="PROVISIONAL">PROVISIONAL</option>
              <option value="APPROVED">APPROVED</option>
              <option value="REJECTED">REJECTED</option>
            </select>
            {batchOptions.length > 0 && (
              <select
                aria-label="Filter batch Golden Snapshot"
                value={batchFilter}
                onChange={(event) => {
                  setBatchFilter(event.target.value)
                  setPageIndex(0)
                }}
              >
                <option value="all">Semua batch ({batchOptions.length})</option>
                {batchOptions.map((batchId) => (
                  <option key={batchId} value={batchId}>
                    Batch {batchId.slice(0, 12)}…
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              className="button button-secondary"
              onClick={() => setReloadTick((n) => n + 1)}
              disabled={loading}
              aria-label="Muat ulang Golden Snapshot"
            >
              <RotateCcw size={14} /> Muat ulang
            </button>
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
            <button
              type="button"
              className="button button-secondary"
              onClick={() => setReloadTick((n) => n + 1)}
            >
              Coba lagi
            </button>
          )}
        </div>
      )}
      {token && !loading && !error && snapshots.length === 0 && (
        <div className="empty-state">
          Belum ada Golden Snapshot tersimpan pada tabel <code>customer360.profile_snapshots</code> di database ini (0 snapshot). Data tampil otomatis setelah proses ingest, identity resolution, dan publish resmi dijalankan dengan otorisasi database.
        </div>
      )}
      {token && !loading && !error && snapshots.length > 0 && filtered.length === 0 && (
        <div className="empty-state">
          Tidak ada Golden Snapshot yang cocok dengan filter saat ini.
          <div style={{ marginTop: 10 }}>
            <button
              type="button"
              className="button button-secondary"
              onClick={() => {
                setQuery('')
                setStatusFilter('all')
                setBatchFilter('all')
                setPageIndex(0)
              }}
            >
              Reset filter
            </button>
          </div>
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
                  <th>Transaksi &amp; Retained revenue</th>
                  <th>Lifecycle &amp; RFM</th>
                  <th>Status identitas</th>
                  <th>Provenance</th>
                </tr>
              </thead>
              <tbody>
                {paged.map((row) => (
                  <tr key={row.golden_customer_id}>
                    <td>
                      {/* simulated badge */}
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
                      <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
                        {row.crm_customer_name ?? 'Nama pelanggan belum terhubung'}
                      </div>
                    </td>
                    <td className="customer-date-cell">{formatSnapshotDate(row.cutoff_at)}</td>
                    <td>
                      <b>{currency.format(row.retained_revenue)}</b>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                        {row.transaction_count.toLocaleString('id-ID')} trx · {row.visit_count} kunjungan · {row.renewal_count} renewal
                      </div>
                    </td>
                    <td>
                      <span className="segment-chip">{row.lifecycle ?? 'Belum tersedia'}</span>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
                        RFM: <code>{row.rfm_code ?? 'Belum tersedia'}</code>
                      </div>
                    </td>
                    <td>
                      <span
                        className={`status-badge status-${row.identity_status === 'APPROVED' ? 'approved' : 'pending'}`}
                        title={`Status aktual: ${row.identity_status}`}
                      >
                        <i />
                        {row.identity_status}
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
              Registry version:{' '}
              <b>{String((provenance.snapshot as ApiGoldenCustomer | undefined)?.identity_registry_version ?? '—')}</b>
            </span>
            <span>
              Rule version:{' '}
              <b>{String((provenance.snapshot as ApiGoldenCustomer | undefined)?.rule_version ?? '—')}</b>
            </span>
            <span>
              Source batch:{' '}
              <b>{String((provenance.snapshot as ApiGoldenCustomer | undefined)?.source_batch_id ?? '—')}</b>
            </span>
            <span>
              Source mappings: <b>{Array.isArray(provenance.mapping) ? provenance.mapping.length : 0}</b>
            </span>
            <span>
              Review audit entries: <b>{Array.isArray(provenance.review_audit) ? provenance.review_audit.length : 0}</b>
            </span>
            <span>
              Audit events: <b>{Array.isArray(provenance.audit) ? provenance.audit.length : 0}</b>
            </span>
          </div>
        </div>
      )}
    </section>
  )
}
