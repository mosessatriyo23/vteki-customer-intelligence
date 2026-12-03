import { useEffect, useMemo, useState } from 'react'
import { Database, Lock, RotateCcw, ShieldCheck, X } from 'lucide-react'
import { api, type ApiAuditEvent, type ApiUser } from '../api'

export type GovernanceTab = 'rbac' | 'schema' | 'security'

const POSTGRES_SCHEMAS = [
  { name: 'core', desc: 'Pengguna, peran, dan data pelanggan utama' },
  { name: 'gov', desc: 'Riwayat aktivitas yang tidak bisa diubah' },
  { name: 'source', desc: 'Rekaman sumber transaksi & event ingestion mentah.' },
  { name: 'stg', desc: 'Data mentah yang dirapikan sebelum dicocokan' },
  { name: 'identity', desc: 'Golden Customer, source identity mapping, dan antrean manual review (D4).' },
  { name: 'customer360', desc: 'Snapshot Customer 360 dan retained revenue historis.' },
  { name: 'segmentation', desc: 'Definisi segmen pelanggan dan keanggotaan historis.' },
  { name: 'feat', desc: 'Feature store terhitung dan metadata versi fitur.' },
  { name: 'ml', desc: 'Prediction review runs, baris prediksi, dan izin pakai D1.' },
  { name: 'dec', desc: 'Hasil evaluasi Next-Best-Action dan human override.' },
  { name: 'act', desc: 'Draf kampanye, status persetujuan, dan antrean batch job worker.' },
  { name: 'msr', desc: 'Pengukuran hasil teramati vs inkremental pasca-simulasi.' },
]

const SECURITY_CONTROLS = [
  {
    title: 'Autentikasi & Password Hashing',
    detail: 'JWT HS256 dengan validasi user aktif per request; password di-hash menggunakan SHA-256 pre-hash + bcrypt (12 rounds).',
  },
  {
    title: 'Otorisasi Server-Side (RBAC)',
    detail: 'Seluruh endpoint bisnis dilindungi Depends(require_roles(...)) di FastAPI. UI hanya menyesuaikan visibilitas kontrol.',
  },
  {
    title: 'Audit Trail Append-Only',
    detail: 'AuditMiddleware mencatat X-Correlation-ID dan mutasi ke gov.audit_event; mutasi UPDATE/DELETE ditolak trigger PostgreSQL.',
  },
  {
    title: 'Pemisahan Review & Izin Pakai (D1)',
    detail: 'Reviewer harus independen dari submitter dan model author. Izin serving hanya dapat diberikan atau dicabut oleh admin.',
  },
  {
    title: 'Exact Golden ID Mapping (D4)',
    detail: 'Evaluasi NBA dan worker menolak fallback ke customer_code; hanya pemetaan Golden ID berstatus APPROVED yang diproses.',
  },
  {
    title: 'Pipeline CI/CD (Referensi Repo)',
    detail: 'Workflow GitHub Actions (.github/workflows/ci.yml) menjalankan ruff, mypy, black, pytest, alembic upgrade head, dan Playwright E2E.',
  },
]

function describeAuditEvent(event: ApiAuditEvent): { label: string; succeeded: boolean } {
  const path = (event.path || '').replace(/^\/api/, '')
  const method = (event.method || '').toUpperCase()
  const type = event.event_type || ''
  const succeeded =
    event.status_code >= 200 &&
    event.status_code < 400 &&
    !type.endsWith('.failed') &&
    !type.endsWith('.rejected')

  if (type === 'user.created') return { label: 'Admin membuat akun pengguna baru', succeeded }
  if (type === 'campaign.created') return { label: 'Membuat draf kampanye', succeeded }
  if (type === 'campaign.approval_requested') return { label: 'Mengajukan persetujuan kampanye', succeeded }
  if (type === 'campaign.approved') return { label: 'Menyetujui kampanye', succeeded }
  if (type === 'campaign.rejected') return { label: 'Menolak kampanye', succeeded }
  if (type === 'campaign.launched') return { label: 'Meluncurkan simulasi kampanye', succeeded }
  if (type === 'customer.created') return { label: 'Menambahkan data pelanggan', succeeded }
  if (type === 'customer.golden_identity_linked') return { label: 'Menautkan Golden ID pelanggan', succeeded }
  if (type === 'identity_review.created') return { label: 'Membuat antrean review identitas', succeeded }
  if (type === 'identity_review.resolved') return { label: 'Menyelesaikan review identitas', succeeded }
  if (type === 'nba.evaluated' || type === 'decision.evaluated') {
    return { label: 'Menjalankan evaluasi rekomendasi tindakan (NBA)', succeeded }
  }
  if (type === 'nba.overridden' || type === 'decision.overridden') {
    return { label: 'Melakukan penyesuaian keputusan (human override)', succeeded }
  }
  if (type === 'model.prediction_run.imported_for_review') {
    return { label: 'Mengunggah hasil prediksi model untuk ditinjau', succeeded }
  }
  if (type === 'model.prediction_import.queued') {
    return { label: 'Mengantrekan impor hasil model ke worker', succeeded }
  }
  if (type === 'model.prediction_run.reviewed') {
    return { label: 'Menyelesaikan tinjauan hasil model', succeeded }
  }
  if (type === 'model.prediction_run.rejected') {
    return { label: 'Menolak hasil prediksi model', succeeded }
  }
  if (type === 'model.prediction_run.usage_approved') {
    return { label: 'Admin memberi izin pemakaian hasil model', succeeded }
  }
  if (type === 'model.prediction_run.usage_revoked') {
    return { label: 'Admin mencabut izin pemakaian hasil model', succeeded }
  }
  if (type === 'batch.started') return { label: 'Worker memulai pemrosesan tugas', succeeded }
  if (type === 'batch.completed') return { label: 'Worker menyelesaikan pemrosesan tugas', succeeded }
  if (type === 'batch.failed') return { label: 'Pemrosesan tugas worker gagal', succeeded: false }
  if (type === 'batch.recovered') return { label: 'Worker memulihkan tugas yang tertunda', succeeded }
  if (type === 'batch.cancelled') return { label: 'Tugas worker dibatalkan', succeeded }

  if (type === 'http.request') {
    if (method === 'GET' && path === '/auth/me') return { label: 'Anda membuka profil akun', succeeded }
    if (method === 'POST' && path === '/auth/login') return { label: 'Masuk ke akun aplikasi', succeeded }
    if (method === 'POST' && path === '/auth/users') return { label: 'Membuat akun pengguna baru', succeeded }
    if (method === 'GET' && (path === '/customers' || path.startsWith('/customers/fixture-sample'))) {
      return { label: 'Membuka daftar pelanggan', succeeded }
    }
    if (method === 'GET' && path.startsWith('/customers/')) return { label: 'Membuka detail profil pelanggan', succeeded }
    if (method === 'GET' && path === '/campaigns') return { label: 'Membuka daftar kampanye', succeeded }
    if (method === 'GET' && path.startsWith('/monitoring/dashboard')) return { label: 'Membuka dasbor pemantauan', succeeded }
    if (method === 'GET' && path.startsWith('/audit/events')) return { label: 'Membuka riwayat aktivitas', succeeded }
    if (method === 'GET' && path.startsWith('/audit/')) return { label: 'Menelusuri jejak audit', succeeded }
    if (method === 'GET' && path.startsWith('/model-predictions/runs')) {
      return { label: 'Membuka daftar hasil model', succeeded }
    }
    if (method === 'POST' && path.startsWith('/model-predictions/runs/import')) {
      return { label: 'Mengunggah hasil prediksi model', succeeded }
    }
    if (method === 'GET' && path.startsWith('/governance/identity-reviews')) {
      return { label: 'Membuka antrean review identitas', succeeded }
    }
    if (method === 'GET' && path.startsWith('/governance/nba-decisions')) {
      return { label: 'Membuka daftar proposal tindakan', succeeded }
    }
    if (method === 'GET' && path.startsWith('/admin/health')) {
      return { label: 'Memeriksa kesehatan layanan admin', succeeded }
    }
    return { label: `Permintaan sistem (${method} ${path || '/'})`, succeeded }
  }

  return { label: `Aktivitas sistem (${type || 'tercatat'})`, succeeded }
}

export function GovernancePage({
  token,
  user,
  activeTab,
  onTabChange,
}: {
  token: string
  user: ApiUser
  activeTab: GovernanceTab
  onTabChange: (tab: GovernanceTab) => void
}) {
  const canReadAudit = user.roles.some((role) => ['admin', 'analyst'].includes(role))
  const [events, setEvents] = useState<ApiAuditEvent[]>([])
  const [eventFilter, setEventFilter] = useState('')
  const [trace, setTrace] = useState<{
    correlation_id: string
    audit_events: ApiAuditEvent[]
    decision_steps?: Array<Record<string, unknown>>
  } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function loadEvents() {
    if (!canReadAudit) return
    setBusy(true)
    try {
      setEvents(await api.auditEvents(token, 100))
      setError('')
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'Gagal memuat audit trail.')
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    void loadEvents()
  }, [token, canReadAudit])

  async function openTrace(correlationId: string) {
    try {
      setTrace(await api.auditTrace(token, correlationId))
      setError('')
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'Gagal memuat correlation trace.')
    }
  }

  const latestEvents = useMemo(
    () =>
      [...events]
        .sort((a, b) => new Date(b.occurred_at).getTime() - new Date(a.occurred_at).getTime())
        .slice(0, 100),
    [events],
  )

  const filteredEvents = useMemo(() => {
    const q = eventFilter.trim().toLowerCase()
    if (!q) return latestEvents
    return latestEvents.filter((event) => {
      const desc = describeAuditEvent(event).label.toLowerCase()
      return (
        desc.includes(q) ||
        event.event_type.toLowerCase().includes(q) ||
        event.path.toLowerCase().includes(q) ||
        event.correlation_id.toLowerCase().includes(q) ||
        event.request_id.toLowerCase().includes(q)
      )
    })
  }, [latestEvents, eventFilter])

  const scopes = [
    { name: 'Baca data pelanggan, campaign, dan rekomendasi', roles: 'admin · analyst · campaign_manager · operator' },
    { name: 'Tinjau Hasil Model dan baca audit detail', roles: 'admin · analyst' },
    { name: 'Putuskan manual review identitas', roles: 'admin · operator' },
    { name: 'Buat evaluasi NBA / proposal manual', roles: 'admin · analyst' },
    { name: 'Persetujuan campaign dan human override', roles: 'admin · campaign_manager' },
    { name: 'Pemberian & pencabutan izin pakai model (D1)', roles: 'admin' },
  ]

  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">GOVERNANCE & CONTROL PLANE</span>
          <h1>
            {activeTab === 'schema'
              ? 'Struktur Data'
              : activeTab === 'security'
                ? 'Keamanan Sistem'
                : 'Akses & Riwayat'}
          </h1>
          <p>
            Peran berasal dari API autentikasi; izin ditegakkan server-side. Telusuri riwayat aktivitas, struktur data, dan pengamanan sistem.
          </p>
        </div>
        <div className="heading-action">
          {canReadAudit && activeTab === 'rbac' && (
            <button className="button button-secondary" onClick={() => void loadEvents()} disabled={busy}>
              <RotateCcw size={15} /> {busy ? 'Memuat…' : 'Muat ulang aktivitas'}
            </button>
          )}
        </div>
      </div>

      <div className="campaign-toolbar">
        <div className="filter-tabs" role="tablist" aria-label="Sub-halaman governance">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'rbac'}
            className={activeTab === 'rbac' ? 'selected' : ''}
            onClick={() => onTabChange('rbac')}
          >
            Akses &amp; Riwayat
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'schema'}
            className={activeTab === 'schema' ? 'selected' : ''}
            onClick={() => onTabChange('schema')}
          >
            Struktur Data
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'security'}
            className={activeTab === 'security' ? 'selected' : ''}
            onClick={() => onTabChange('security')}
          >
            Keamanan Sistem
          </button>
        </div>
      </div>

      <div className="governance-summary-grid">
        <article className="panel governance-summary">
          <span>AKUN AKTIF</span>
          <b>{user.email}</b>
          <small>User ID #{user.id}</small>
        </article>
        <article className="panel governance-summary">
          <span>PERAN ANDA</span>
          <div className="governance-role-list">
            {user.roles.map((role) => (
              <span className="role-chip" key={role}>
                {role}
              </span>
            ))}
          </div>
          <small>UI hanya menampilkan aksi; API tetap menjadi sumber otorisasi.</small>
        </article>
        <article className="panel governance-summary">
          <span>AKSES RIWAYAT</span>
          <b>{canReadAudit ? 'Tersedia' : 'Terbatas untuk role ini'}</b>
          <small>
            {canReadAudit
              ? 'Menampilkan 100 aktivitas terakhir'
              : 'Detail audit memerlukan admin atau analyst.'}
          </small>
        </article>
      </div>

      {activeTab === 'rbac' && (
        <>
          <div className="governance-grid">
            <section className="panel governance-panel">
              <div className="panel-heading">
                <div>
                  <span className="panel-kicker">SERVER-SIDE AUTHORIZATION</span>
                  <h2>Cakupan RBAC</h2>
                </div>
              </div>
              <div className="governance-scope-list">
                {scopes.map((scope) => (
                  <div className="governance-scope" key={scope.name}>
                    <ShieldCheck size={16} />
                    <div>
                      <b>{scope.name}</b>
                      <small>{scope.roles}</small>
                    </div>
                  </div>
                ))}
              </div>
            </section>

            <section className="panel governance-panel audit-events-panel">
              <div className="panel-heading audit-panel-heading">
                <div>
                  <span className="panel-kicker">APPEND-ONLY EVENT STORE</span>
                  <h2>Aktivitas Terbaru</h2>
                </div>
                {canReadAudit && events.length > 0 && (
                  <div className="search-box audit-search-box">
                    <input
                      type="search"
                      value={eventFilter}
                      onChange={(e) => setEventFilter(e.target.value)}
                      placeholder="Cari aktivitas atau ID jejak"
                      aria-label="Cari aktivitas atau ID jejak"
                    />
                  </div>
                )}
              </div>

              {!canReadAudit && (
                <div className="empty-state">
                  Akses baca audit dibatasi. Role aktif Anda tetap dapat menggunakan halaman operasional yang diizinkan API.
                </div>
              )}
              {error && (
                <p className="field-error" role="alert">
                  {error}
                </p>
              )}
              {canReadAudit && filteredEvents.length === 0 && !busy && (
                <div className="empty-state">
                  {events.length ? 'Tidak ada aktivitas yang cocok dengan pencarian.' : 'Belum ada aktivitas tercatat.'}
                </div>
              )}
              {canReadAudit && filteredEvents.length > 0 && (
                <div className="governance-event-list">
                  {filteredEvents.map((event) => {
                    const summary = describeAuditEvent(event)
                    return (
                      <article className="governance-event" key={event.id}>
                        <div className="governance-event-body">
                          <div className="governance-event-headline">
                            <b>{summary.label}</b>
                            <span className={`audit-status-badge ${summary.succeeded ? 'ok' : 'fail'}`}>
                              {summary.succeeded ? 'Berhasil' : 'Gagal'}
                            </span>
                          </div>
                          <small className="governance-event-time">
                            {new Date(event.occurred_at).toLocaleString('id-ID')}
                          </small>
                          <div className="governance-event-tech">
                            <span>
                              {event.event_type} · {event.method} {event.path} ({event.status_code})
                            </span>
                            <code>ID Jejak: {event.correlation_id}</code>
                            {event.request_id && <code>Req: {event.request_id}</code>}
                          </div>
                        </div>
                        <button
                          type="button"
                          className="button button-secondary"
                          onClick={() => void openTrace(event.correlation_id)}
                        >
                          Trace
                        </button>
                      </article>
                    )
                  })}
                </div>
              )}
            </section>
          </div>

          {trace && (
            <section className="panel governance-panel governance-trace" aria-live="polite">
              <div className="panel-heading">
                <div>
                  <span className="panel-kicker">CORRELATION TRACE</span>
                  <h2>{trace.correlation_id}</h2>
                </div>
                <button className="icon-button" aria-label="Tutup trace" onClick={() => setTrace(null)}>
                  <X size={17} />
                </button>
              </div>
              {trace.audit_events.map((event) => (
                <div className="governance-trace-row" key={event.id}>
                  <time>{new Date(event.occurred_at).toLocaleString('id-ID')}</time>
                  <b>{event.event_type}</b>
                  <span>
                    {event.method} {event.path} · {event.status_code}
                  </span>
                  <small>
                    {event.entity_type ?? 'request'} {event.entity_id ?? ''}
                  </small>
                </div>
              ))}
              {trace.decision_steps?.map((step, index) => (
                <pre className="trace-output" key={`step-${index}`}>
                  {JSON.stringify(step, null, 2)}
                </pre>
              ))}
              {trace.audit_events.length === 0 && (
                <div className="empty-state">Tidak ada event untuk correlation ID ini.</div>
              )}
            </section>
          )}
        </>
      )}

      {activeTab === 'schema' && (
        <section className="panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">STRUKTUR DATA</span>
              <h2>Struktur Data</h2>
            </div>
            <Database size={20} />
          </div>
          <p className="data-note" style={{ marginTop: 0, marginBottom: 16 }}>
            Daftar kelompok data di sistem. Data pelanggan yang tampil di aplikasi tetap diambil langsung dari sistem.
          </p>
          <div className="schema-grid">
            {POSTGRES_SCHEMAS.map((schema) => (
              <article className="schema-card" key={schema.name}>
                <b>{schema.name}</b>
                <p>{schema.desc}</p>
              </article>
            ))}
          </div>
        </section>
      )}

      {activeTab === 'security' && (
        <section className="panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">KEAMANAN SISTEM</span>
              <h2>Pengamanan Sistem</h2>
            </div>
            <Lock size={20} />
          </div>
          <p className="data-note" style={{ marginTop: 0, marginBottom: 12 }}>
            Ringkasan pengamanan yang sudah aktif
          </p>
          <div className="notice-banner" role="status" style={{ marginBottom: 16 }}>
            <span>Status proses pembaruan otomatis belum bisa ditampilkan</span>
          </div>
          <div className="schema-grid">
            {SECURITY_CONTROLS.map((ctrl) => (
              <article className="schema-card" key={ctrl.title}>
                <span className="panel-kicker">Aktif</span>
                <h3 style={{ margin: '6px 0', fontSize: 15 }}>{ctrl.title}</h3>
                <p>{ctrl.detail}</p>
              </article>
            ))}
          </div>
        </section>
      )}
    </>
  )
}
