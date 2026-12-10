import { useEffect, useState } from 'react'
import { api, getStoredToken, type ApiGoldenConsent } from './api'

const STATE_LABEL: Record<string, string> = {
  OPT_IN: 'Diizinkan (opt-in berlaku)',
  OPT_OUT: 'Ditolak (opt-out)',
  EXPIRED: 'Kedaluwarsa (diblokir)',
  UNKNOWN: 'Tidak diketahui (diblokir)',
  NO_RECORD: 'Tidak ada catatan (diblokir)',
}

function formatDate(value: string | null): string {
  return value ? new Date(value).toLocaleDateString('id-ID') : '—'
}

export function GoldenConsentSection({ goldenId }: { goldenId: string }) {
  const [view, setView] = useState<ApiGoldenConsent | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const token = getStoredToken()
    if (!token) return
    let active = true
    setView(null)
    setError('')
    api
      .goldenConsent(token, goldenId)
      .then((result) => {
        if (!active) return
        // Fail closed on an unexpected shape instead of crashing the profile panel.
        if (result && Array.isArray(result.channels)) setView(result)
        else setError('Respons consent tidak valid; kontak komersial diblokir.')
      })
      .catch((failure: unknown) => active && setError(failure instanceof Error ? failure.message : 'Gagal memuat consent.'))
    return () => {
      active = false
    }
  }, [goldenId])

  return (
    <section className="panel" aria-label="Consent pelanggan" style={{ marginTop: 14 }}>
      <div className="panel-heading">
        <div>
          <span className="panel-kicker">CONSENT (FAIL-CLOSED)</span>
          <h2>Izin komunikasi</h2>
        </div>
      </div>
      {error && (
        <div className="api-alert" role="alert">
          <span>{error}</span>
        </div>
      )}
      {!view && !error && <p className="muted">Memuat consent…</p>}
      {view?.status === 'UNAVAILABLE' && (
        <p className="nudge-draft-blocked" role="status">
          Sumber consent tidak tersedia. Semua kontak komersial diblokir.
        </p>
      )}
      {view?.status === 'NO_CONSENT_RECORD' && (
        <p className="muted" role="status">
          Belum ada catatan consent. Tidak ada kontak komersial yang diizinkan.
        </p>
      )}
      {view && view.status !== 'UNAVAILABLE' && (
        <div className="data-table-wrap">
          <table className="campaign-table">
            <thead>
              <tr>
                <th>Tujuan</th>
                <th>Kanal</th>
                <th>Status efektif</th>
                <th>Dicatat</th>
                <th>Berakhir</th>
              </tr>
            </thead>
            <tbody>
              {view.channels.map((channel) => (
                <tr key={`${channel.purpose}-${channel.channel_code}`}>
                  <td>{channel.purpose}</td>
                  <td><code>{channel.channel_code}</code></td>
                  <td>
                    <span
                      className={`consent-badge ${
                        channel.effective_state === 'OPT_IN'
                          ? 'consent-badge--allow'
                          : channel.effective_state === 'OPT_OUT'
                            ? 'consent-badge--block'
                            : 'consent-badge--warn'
                      }`}
                    >
                      {STATE_LABEL[channel.effective_state] ?? channel.effective_state}
                    </span>
                  </td>
                  <td>{formatDate(channel.captured_at)}</td>
                  <td>{formatDate(channel.expires_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {view && view.ignored_future_records > 0 && (
        <small className="campaign-execution-note">
          {view.ignored_future_records} catatan bertanggal masa depan diabaikan.
        </small>
      )}
    </section>
  )
}
