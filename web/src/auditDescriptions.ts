export type AuditEventLike = {
  event_type?: unknown
  method?: unknown
  path?: unknown
  status_code?: unknown
  entity_type?: unknown
  entity_id?: unknown
  occurred_at?: unknown
}

export type AuditDescription = {
  label: string
  outcomeLabel: string
  succeeded: boolean
  usedFallback: boolean
}

function sanitizeSafePath(rawPath: string): string {
  const withoutQuery = rawPath.split('?')[0] ?? ''
  return withoutQuery.replace(/^\/api(?=\/|$)/, '') || '/'
}

function outcomeForStatus(statusCode: number, eventType: string): { outcomeLabel: string; succeeded: boolean } {
  if (eventType.endsWith('.failed')) return { outcomeLabel: 'Gagal', succeeded: false }
  if (eventType.endsWith('.rejected')) return { outcomeLabel: 'Ditolak', succeeded: false }
  if (statusCode === 401) return { outcomeLabel: 'Belum login', succeeded: false }
  if (statusCode === 403) return { outcomeLabel: 'Akses ditolak', succeeded: false }
  if (statusCode === 404) return { outcomeLabel: 'Tidak ditemukan', succeeded: false }
  if (statusCode === 409) return { outcomeLabel: 'Konflik status', succeeded: false }
  if (statusCode === 422) return { outcomeLabel: 'Data tidak valid', succeeded: false }
  if (statusCode === 429) return { outcomeLabel: 'Terlalu banyak permintaan', succeeded: false }
  if (statusCode >= 500) return { outcomeLabel: 'Kesalahan server', succeeded: false }
  if (statusCode >= 400) return { outcomeLabel: `Gagal (${statusCode})`, succeeded: false }
  if (statusCode >= 200 && statusCode < 400) return { outcomeLabel: 'Berhasil', succeeded: true }
  return { outcomeLabel: 'Tercatat', succeeded: true }
}

export function describeAuditEvent(event: AuditEventLike): AuditDescription {
  const rawPath = typeof event.path === 'string' ? event.path : ''
  const path = sanitizeSafePath(rawPath)
  const method = typeof event.method === 'string' ? event.method.toUpperCase() : ''
  const type = typeof event.event_type === 'string' ? event.event_type : ''
  const statusCode = typeof event.status_code === 'number' ? event.status_code : Number(event.status_code ?? 0)
  const { outcomeLabel, succeeded } = outcomeForStatus(statusCode, type)

  const domainLabels: Record<string, string> = {
    'user.created': 'Admin membuat akun pengguna baru',
    'campaign.created': 'Membuat draf kampanye',
    'campaign.approval_requested': 'Mengajukan persetujuan kampanye',
    'campaign.approved': 'Menyetujui kampanye',
    'campaign.rejected': 'Menolak kampanye',
    'campaign.launched': 'Meluncurkan simulasi kampanye',
    'campaign.measured': 'Mencatat hasil pengukuran kampanye',
    'customer.created': 'Menambahkan data pelanggan',
    'customer.golden_identity_linked': 'Menautkan ID pelanggan terpadu',
    'identity.review_queued': 'Menambahkan kasus cek kecocokan identitas',
    'identity.review_decided': 'Menyimpan keputusan cek kecocokan identitas',
    'identity_review.created': 'Menambahkan kasus cek kecocokan identitas',
    'identity_review.resolved': 'Menyimpan keputusan cek kecocokan identitas',
    'nba.engine_evaluated': 'Menjalankan evaluasi rekomendasi pelanggan (NBA)',
    'nba.evaluated': 'Menjalankan evaluasi rekomendasi pelanggan (NBA)',
    'decision.evaluated': 'Menjalankan evaluasi rekomendasi pelanggan (NBA)',
    'nba.human_override': 'Mengubah rekomendasi tindakan (override manual)',
    'nba.overridden': 'Mengubah rekomendasi tindakan (override manual)',
    'decision.overridden': 'Mengubah rekomendasi tindakan (override manual)',
    'model.prediction_run.imported_for_review': 'Mengunggah hasil prediksi model untuk ditinjau',
    'model.prediction_import.queued': 'Mengantrekan impor hasil model ke worker',
    'model.prediction_run.reviewed': 'Menyelesaikan tinjauan hasil model',
    'model.prediction_run.rejected': 'Menolak hasil prediksi model',
    'model.prediction_run.usage_approved': 'Admin memberi izin pemakaian hasil model',
    'model.prediction_run.usage_revoked': 'Admin mencabut izin pemakaian hasil model',
    'model.drift_measured': 'Mencatat metrik stabilitas model (drift)',
    'batch.started': 'Worker memulai pemrosesan tugas',
    'batch.completed': 'Worker menyelesaikan pemrosesan tugas',
    'batch.failed': 'Pemrosesan tugas worker gagal',
    'batch.recovered': 'Worker memulihkan tugas yang tertunda',
    'batch.cancelled': 'Tugas worker dibatalkan',
  }

  if (type && domainLabels[type]) {
    return { label: domainLabels[type], outcomeLabel, succeeded, usedFallback: false }
  }

  if (type === 'http.request') {
    if (method === 'GET' && path === '/auth/me') {
      return {
        label: statusCode === 401 ? 'Akses profil akun ditolak' : 'Anda membuka profil akun',
        outcomeLabel,
        succeeded,
        usedFallback: false,
      }
    }
    if (method === 'POST' && path === '/auth/login') {
      return {
        label: statusCode === 401 ? 'Percobaan masuk ditolak' : 'Masuk ke akun aplikasi',
        outcomeLabel: statusCode === 401 ? 'Kredensial salah' : outcomeLabel,
        succeeded,
        usedFallback: false,
      }
    }
    if (method === 'POST' && path === '/auth/users') {
      return { label: 'Membuat akun pengguna baru', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && (path === '/customers' || path.startsWith('/customers/fixture-sample'))) {
      return { label: 'Membuka daftar pelanggan', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && path === '/customers/golden') {
      return { label: 'Membuka snapshot pelanggan terpadu', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && path.startsWith('/customers/golden/') && path.endsWith('/provenance')) {
      return { label: 'Membuka asal data pelanggan terpadu', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && /^\/customers\/[^/]+\/provenance$/.test(path)) {
      return { label: 'Membuka asal data pelanggan', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && path.startsWith('/customers/')) {
      return { label: 'Membuka detail profil pelanggan', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && path === '/customers') {
      return { label: 'Menambahkan data pelanggan', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'PUT' && /^\/customers\/[^/]+\/golden-identity$/.test(path)) {
      return { label: 'Menautkan ID pelanggan terpadu', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && path === '/campaigns') {
      return { label: 'Membuka daftar kampanye', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && path === '/campaigns') {
      return { label: 'Membuat draf kampanye', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && /^\/campaigns\/[^/]+\/request-approval$/.test(path)) {
      return { label: 'Mengajukan persetujuan kampanye', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && /^\/campaigns\/[^/]+\/approve$/.test(path)) {
      return { label: 'Menyetujui kampanye', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && /^\/campaigns\/[^/]+\/launch$/.test(path)) {
      return { label: 'Meluncurkan simulasi kampanye', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && path.startsWith('/monitoring/dashboard')) {
      return { label: 'Membuka dasbor pemantauan', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && path.startsWith('/monitoring/drift')) {
      return { label: 'Mencatat metrik drift model', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && path.startsWith('/monitoring/measurements')) {
      return { label: 'Mencatat hasil pengukuran kampanye', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && path.startsWith('/audit/events')) {
      return { label: 'Membuka riwayat aktivitas', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && (path.startsWith('/audit/') || path.startsWith('/governance/reconstruct/'))) {
      return { label: 'Menelusuri jejak aktivitas', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && /^\/model-predictions\/runs\/[^/]+\/records$/.test(path)) {
      return { label: 'Membuka baris prediksi model', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && path.startsWith('/model-predictions/runs')) {
      return { label: 'Membuka daftar hasil model', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && path.startsWith('/model-predictions/runs/import')) {
      return { label: 'Mengunggah hasil prediksi model', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && /^\/model-predictions\/runs\/[^/]+\/review$/.test(path)) {
      return { label: 'Menyimpan tinjauan hasil model', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && /^\/model-predictions\/runs\/[^/]+\/usage$/.test(path)) {
      return { label: 'Mengatur izin pemakaian hasil model', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && (path.startsWith('/governance/identity-reviews') || path === '/identity-reviews')) {
      return { label: 'Membuka antrean cek kecocokan identitas', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && path === '/identity-reviews') {
      return { label: 'Menambahkan kasus cek kecocokan identitas', outcomeLabel, succeeded, usedFallback: false }
    }
    if (
      method === 'POST' &&
      (/^\/governance\/identity-reviews\/[^/]+\/resolve$/.test(path) || /^\/identity-reviews\/[^/]+\/decision$/.test(path))
    ) {
      return { label: 'Menyimpan keputusan cek kecocokan identitas', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && (path.startsWith('/governance/nba-decisions') || path.startsWith('/decisions/next-best-actions'))) {
      return { label: 'Membuka daftar rekomendasi tindakan', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && path.startsWith('/decisions/next-best-actions/evaluate')) {
      return { label: 'Menjalankan evaluasi rekomendasi pelanggan', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && /^\/governance\/nba-decisions\/[^/]+\/override$/.test(path)) {
      return { label: 'Mengubah rekomendasi tindakan (override)', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'POST' && /^\/governance\/campaigns\/[^/]+\/approval$/.test(path)) {
      return { label: 'Menyimpan persetujuan kampanye', outcomeLabel, succeeded, usedFallback: false }
    }
    if (method === 'GET' && path.startsWith('/admin/health')) {
      return { label: 'Memeriksa kesehatan layanan admin', outcomeLabel, succeeded, usedFallback: false }
    }

    if (statusCode === 401) {
      return {
        label: path !== '/' ? `Akses ditolak (${method || 'HTTP'} ${path})` : 'Akses ditolak',
        outcomeLabel: 'Belum login',
        succeeded: false,
        usedFallback: true,
      }
    }
    if (method && path) {
      return { label: `Permintaan ${method} ${path}`, outcomeLabel, succeeded, usedFallback: true }
    }
    return {
      label: statusCode >= 200 && statusCode < 400 ? 'Membuka data' : 'Permintaan sistem',
      outcomeLabel,
      succeeded,
      usedFallback: true,
    }
  }

  return {
    label: type ? `Aktivitas ${type}` : 'Aktivitas sistem',
    outcomeLabel,
    succeeded,
    usedFallback: true,
  }
}

export function formatActualTimestamp(value: unknown): string {
  if (typeof value !== 'string' || !value.trim()) return 'Waktu tidak tersedia'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleString('id-ID')
}
