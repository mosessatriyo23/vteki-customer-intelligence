import { useEffect, useMemo, useState } from 'react'
import { Database, Lock, RotateCcw, ShieldCheck, X } from 'lucide-react'
import { api, type ApiAuditEvent, type ApiUser } from '../api'

export type GovernanceTab = 'rbac' | 'schema' | 'security'

const POSTGRES_SCHEMAS = [
  { name: 'core', desc: 'Pengguna, peran RBAC, sesi autentikasi, dan master pelanggan aplikasi.' },
  { name: 'gov', desc: 'Audit event append-only (gov.audit_event) dengan trigger penolak UPDATE/DELETE.' },
  { name: 'source', desc: 'Rekaman sumber transaksi & event ingestion mentah.' },
  { name: 'stg', desc: 'Staging & normalisasi data sebelum resolusi identitas.' },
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

  const filteredEvents = useMemo(() => {
    const q = eventFilter.trim().toLowerCase()
    if (!q) return events
    return events.filter(
      (event) =>
        event.event_type.toLowerCase().includes(q) ||
        event.path.toLowerCase().includes(q) ||
        event.correlation_id.toLowerCase().includes(q),
    )
  }, [events, eventFilter])

  const scopes = [
    { name: 'Baca data pelanggan, campaign, dan rekomendasi', roles: 'admin · analyst · campaign_manager · operator' },
    { name: 'Tinjau model Moses dan baca audit detail', roles: 'admin · analyst' },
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
          <h1>Governance, RBAC &amp; Audit Trail</h1>
          <p>
            Peran berasal dari API autentikasi; izin ditegakkan server-side. Telusuri audit event, arsitektur skema PostgreSQL, dan kontrol keamanan platform.
          </p>
        </div>
        <div className="heading-action">
          {canReadAudit && activeTab === 'rbac' && (
            <button className="button button-secondary" onClick={() => void loadEvents()} disabled={busy}>
              <RotateCcw size={15} /> {busy ? 'Memuat…' : 'Muat ulang audit'}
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
            RBAC &amp; Audit Service
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'schema'}
            className={activeTab === 'schema' ? 'selected' : ''}
            onClick={() => onTabChange('schema')}
          >
            Skema Data
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'security'}
            className={activeTab === 'security' ? 'selected' : ''}
            onClick={() => onTabChange('security')}
          >
            CI/CD &amp; Security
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
          <span>ROLE DARI SERVER</span>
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
          <span>AUDIT ACCESS</span>
          <b>{canReadAudit ? 'Tersedia' : 'Terbatas untuk role ini'}</b>
          <small>
            {canReadAudit
              ? `${events.length} event terakhir dimuat dari API.`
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
              <div className="panel-heading">
                <div>
                  <span className="panel-kicker">APPEND-ONLY EVENT STORE</span>
                  <h2>Aktivitas audit terbaru</h2>
                </div>
                {canReadAudit && events.length > 0 && (
                  <div className="search-box">
                    <input
                      type="search"
                      value={eventFilter}
                      onChange={(e) => setEventFilter(e.target.value)}
                      placeholder="Filter event atau correlation ID…"
                      aria-label="Filter audit event"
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
                  {events.length ? 'Tidak ada audit event yang cocok dengan filter.' : 'Belum ada audit event tersimpan.'}
                </div>
              )}
              {canReadAudit && filteredEvents.length > 0 && (
                <div className="governance-event-list">
                  {filteredEvents.map((event) => (
                    <article className="governance-event" key={event.id}>
                      <div>
                        <b>{event.event_type}</b>
                        <small>
                          {event.method} {event.path} · status {event.status_code} ·{' '}
                          {new Date(event.occurred_at).toLocaleString('id-ID')}
                        </small>
                        <code>{event.correlation_id}</code>
                      </div>
                      <button
                        type="button"
                        className="button button-secondary"
                        onClick={() => void openTrace(event.correlation_id)}
                      >
                        Trace
                      </button>
                    </article>
                  ))}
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
              <span className="panel-kicker">ARSITEKTUR DATA POSTGRESQL</span>
              <h2>12 Skema Terisolasi &amp; Tata Kelola Identitas</h2>
            </div>
            <Database size={20} />
          </div>
          <p className="data-note" style={{ marginTop: 0, marginBottom: 16 }}>
            Dokumentasi arsitektur skema migrasi Alembic (head 0027). Data aktual pelanggan dan snapshot tetap diambil langsung melalui API.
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
              <span className="panel-kicker">KEAMANAN &amp; KONTROL PIPELINE</span>
              <h2>Kontrol Keamanan Platform &amp; CI/CD</h2>
            </div>
            <Lock size={20} />
          </div>
          <p className="data-note" style={{ marginTop: 0, marginBottom: 16 }}>
            Ringkasan kontrol keamanan yang diterapkan pada backend &amp; pipeline CI. Status live workflow GitHub Actions belum terhubung ke endpoint API.
          </p>
          <div className="schema-grid">
            {SECURITY_CONTROLS.map((ctrl) => (
              <article className="schema-card" key={ctrl.title}>
                <span className="panel-kicker">TERPASANG DI KODE</span>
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
