# Paket handoff sintetis — checklist

- [x] Inventaris fixture/manifest/jalur data; verifikasi checksum dan batas ground truth. Legacy intg_v1 ditolak schema; paket lengkap schema-v2 inbound/2026-09-06 valid.
- [x] Jalankan pipeline offline di folder sementara dan rekam hasil aktual. Demo bounded: 100 CRM sumber → 100 profile/segmen provisional, 0 approved; validasi FK/manifest dan hash dicatat di handoff. Audit full: 61.000 CRM → 50.640 profile/segmen; 50.000 latent truth bukan jumlah source/output.
- [x] Siapkan prosedur James untuk import/publish sesuai API yang nyata, dengan dry-run/preflight dan checkpoint; tanpa kredensial. Handoff 2026-12-03 mencatat transaction ownership; PostgreSQL/import produksi tetap pending, bukan resep executable teruji.
- [x] Uji pemeriksaan yang dapat diulang, review independen, jalankan quality gate. Exporter TDD RED lalu GREEN; validator subset/full valid. Suite penuh 2.159 passed, 22 skipped; Ruff/Black/Mypy lulus. Review independen mencocokkan 19 hash artefak dan seluruh FK tanpa mismatch; tidak ada blocker scope offline Windows. PostgreSQL produksi tetap belum dijalankan.
- [ ] PR dan laporkan status penerimaan produksi terpisah.
