import { useEffect, useState } from 'react'
import { Check, X } from 'lucide-react'
import { api, type ApiMessageVersion } from '../api'

const STATUS_LABEL: Record<string, string> = {
  GENERATED_DRAFT: 'Menunggu persetujuan',
  APPROVED: 'Disetujui',
  REJECTED: 'Ditolak',
}

const SOURCE_LABEL: Record<string, string> = {
  TEMPLATE: 'Dari template (tanpa LLM)',
  MANUAL: 'Ditulis manual',
}

export function NudgeVersionsPanel({
  token,
  campaignId,
  campaignName,
  campaignStatus,
  canManage,
  onChanged,
  onClose,
}: {
  token: string
  campaignId: number
  campaignName: string
  campaignStatus: string
  canManage: boolean
  onChanged: () => void
  onClose: () => void
}) {
  const [versions, setVersions] = useState<ApiMessageVersion[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [newBody, setNewBody] = useState('')
  const [rejectReason, setRejectReason] = useState('')

  const editable = canManage && campaignStatus === 'Draft'
  const latest = versions[0] ?? null

  async function load() {
    setLoading(true)
    try {
      setVersions(await api.campaignMessageVersions(token, campaignId))
      setError('')
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Gagal memuat versi pesan.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [campaignId])

  async function run(action: () => Promise<unknown>, success: string) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await action()
      setNotice(success)
      await load()
      onChanged()
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Permintaan gagal.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel nudge-draft-panel" aria-label={`Versi pesan untuk ${campaignName}`} style={{ marginBottom: 14 }}>
      <div className="panel-heading">
        <div>
          <span className="panel-kicker">VERSI PESAN (IMUTABEL, PER VERSI DISETUJUI)</span>
          <h2>{campaignName}</h2>
        </div>
        <button className="icon-button" aria-label="Tutup versi pesan" onClick={onClose}>
          <X size={18} />
        </button>
      </div>
      <p className="campaign-execution-note">
        Pesan yang dikirim hanya versi terbaru yang disetujui pengguna lain selain pembuatnya. Setiap versi tersimpan dan tidak
        pernah diubah.
      </p>
      {!editable && (
        <p className="nudge-draft-blocked" role="status">
          Versi pesan terkunci karena kampanye sudah diajukan atau disetujui.
        </p>
      )}
      {error && (
        <div className="api-alert" role="alert">
          <span>{error}</span>
        </div>
      )}
      {notice && <p className="campaign-execution-note" role="status">{notice}</p>}
      {loading && <p className="muted">Memuat versi…</p>}
      {!loading && versions.length === 0 && <p className="muted">Belum ada versi pesan untuk kampanye ini.</p>}

      {versions.map((version) => {
        const isLatest = latest?.id === version.id
        const canReview = editable && isLatest && version.status === 'GENERATED_DRAFT'
        return (
          <article key={version.id} className="nudge-version-row" style={{ marginBottom: 12 }}>
            <small className="campaign-execution-note">
              Versi {version.version_no} · {SOURCE_LABEL[version.source] ?? version.source} ·{' '}
              <b>{STATUS_LABEL[version.status] ?? version.status}</b>
              {version.action_id ? ` · aksi ${version.action_id}` : ''}
            </small>
            <blockquote className="nudge-draft-body">{version.body}</blockquote>
            {version.review_reason && (
              <small className="campaign-execution-note">Alasan penolakan: {version.review_reason}</small>
            )}
            {canReview && (
              <div className="action-cell" style={{ marginTop: 8, flexWrap: 'wrap' }}>
                <button className="button button-primary" disabled={busy} onClick={() => void run(() => api.approveMessageVersion(token, campaignId, version.id), `Versi ${version.version_no} disetujui.`)}>
                  <Check size={14} /> Setujui versi
                </button>
                <input
                  aria-label={`Alasan penolakan versi ${version.version_no}`}
                  placeholder="Alasan penolakan (min. 5 karakter)"
                  value={rejectReason}
                  onChange={(event) => setRejectReason(event.target.value)}
                />
                <button
                  className="button button-danger"
                  disabled={busy || rejectReason.trim().length < 5}
                  onClick={() =>
                    void run(
                      () => api.rejectMessageVersion(token, campaignId, version.id, rejectReason.trim()),
                      `Versi ${version.version_no} ditolak.`,
                    ).then(() => setRejectReason(''))
                  }
                >
                  <X size={14} /> Tolak
                </button>
              </div>
            )}
          </article>
        )
      })}

      {editable && (
        <div style={{ marginTop: 10 }}>
          <label className="field-label">
            {latest ? 'Edit: simpan sebagai versi baru' : 'Tulis versi pesan pertama'}
            <textarea
              aria-label="Teks versi pesan"
              value={newBody}
              onChange={(event) => setNewBody(event.target.value)}
              minLength={5}
              maxLength={1000}
              rows={3}
              placeholder="Tulis pesan penawaran. Akan diperiksa pemindai keamanan sebelum disimpan."
            />
          </label>
          <div className="action-cell" style={{ marginTop: 8, flexWrap: 'wrap' }}>
            <button
              className="button button-primary"
              disabled={busy || newBody.trim().length < 5}
              onClick={() =>
                void (latest
                  ? run(() => api.editMessageVersion(token, campaignId, latest.id, newBody.trim()), 'Versi baru disimpan dan menunggu persetujuan.')
                  : run(() => api.createManualMessageVersion(token, campaignId, newBody.trim()), 'Versi pertama disimpan dan menunggu persetujuan.')
                ).then(() => setNewBody(''))
              }
            >
              <Check size={14} /> {latest ? 'Simpan sebagai versi baru' : 'Simpan versi'}
            </button>
            <button
              className="button button-secondary"
              disabled={busy}
              onClick={() => void run(() => api.saveCampaignNudge(token, campaignId), 'Draf template disimpan sebagai versi baru.')}
            >
              Buat draf dari template
            </button>
          </div>
        </div>
      )}
    </section>
  )
}
