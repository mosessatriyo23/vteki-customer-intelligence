# Runbook demo Jalan B — skor sintetis berlabel

**Pemilik skrip:** Moses. **Status data:** seluruh skor adalah **SINTETIS, bukan hasil model**. Demo ini membuktikan *jalur* izin pakai skor, bukan kualitas model.

## Yang dibuktikan

Impor → evaluasi (belum direview) → review oleh orang lain → izin pakai oleh admin → evaluasi score gate → izin dicabut → reevaluasi score gate → reconstruction audit.

Tiga keadaan skor tampil sekaligus:

| Pelanggan | Skor sintetis | Keadaan yang diharapkan setelah izin |
|---|---|---|
| `SINTETIS-A` | lengkap (7 kolom) | `SCORE_READY` |
| `SINTETIS-B` | sengaja tidak lengkap | `SCORE_PRESENT_NOT_APPROVED` (kolom kurang) |
| `SINTETIS-C` | tidak ada baris skor | `SCORE_MISSING` |

Sebelum review, B tetap memiliki baris skor, sehingga evaluator mengembalikan `SCORE_PRESENT_NOT_APPROVED` dengan alasan review belum selesai (`SCORE_NOT_REVIEWED`), bukan `SCORE_MISSING`. Setelah grant, B tetap `SCORE_PRESENT_NOT_APPROVED` karena field wajibnya tidak lengkap (`SCORE_INCOMPLETE`); B tidak menjadi siap serving/promosi.

## Prasyarat (James Marvin)

1. Stack ter-deploy, migrasi `0027` sudah diterapkan.
2. Tiga akun berbeda: author (admin/analyst), reviewer (**analyst**, bukan author), decider (**admin**).
3. Tiga customer dan identity mapping sintetis khusus demo dengan Golden ID `APPROVED`: `SINTETIS-A/B/C`. Jangan gunakan customer nyata.
4. File `demo_customers.json`:

```json
{"A": {"golden_id": "<uuid A>", "customer_id": 1},
 "B": {"golden_id": "<uuid B>", "customer_id": 2},
 "C": {"golden_id": "<uuid C>", "customer_id": 3}}
```

Gunakan customer sintetis saja. File ini menyimpan identifier customer dan Golden ID, bukan kredensial.

## Menjalankan

```bash
export DEMO_AUTHOR_EMAIL=... DEMO_AUTHOR_PASSWORD=...
export DEMO_REVIEWER_EMAIL=... DEMO_REVIEWER_PASSWORD=...
export DEMO_DECIDER_EMAIL=... DEMO_DECIDER_PASSWORD=...
python scripts/demo_synthetic_score_flow.py \
  --base-url http://<host>:8000 --customers demo_customers.json \
  --out demo_synthetic_result.json
```

Simpan JSON hasil pada direktori evidence yang aksesnya dibatasi dan tidak otomatis dikomit ke repository. File tersebut berisi identifier customer/Golden ID dan respons API; jangan menaruhnya di direktori publik atau membagikannya tanpa peninjauan.

Skrip membuat satu correlation ID untuk login dan seluruh langkah demo, mengirimkannya sebagai `X-Correlation-ID`, lalu membandingkan header response dengan ID tersebut. JSON keluaran memuat demo/run ID, correlation ID request/response, identifier customer dan Golden ID, run/model version, actor ID yang tersedia dari API, expected behavior, actual HTTP/response, hasil validasi, error, langkah yang dilewati, serta hasil `GET /governance/reconstruct/{correlation_id}`. Token dan password tidak disimpan.

`status=COMPLETED` hanya berarti pemeriksaan respons dan correlation ID yang diwajibkan cocok. `COMPLETED_WITH_ISSUES` atau `BLOCKED` perlu ditinjau; jangan menafsirkannya sebagai lulus. Jika grant tidak terkonfirmasi, skrip melewati evaluasi/revoke dan meminta operator memeriksa status run sebelum tindakan berikutnya. Jika revoke tidak terkonfirmasi, reevaluasi dilewati dan status “score tidak lagi digunakan” tidak boleh diklaim.

Admin juga dapat memberikan atau mencabut izin dari panel **Review model Moses** setelah review independen. UI menampilkan status dari response server dan meminta konfirmasi. Ketersediaan kontrol UI tidak membuktikan status NBA; jalankan reevaluasi setelah revoke.

## Batasan yang wajib disebutkan saat presentasi

- Skor pada demo ini sintetis. Review dan izin pakai di demo bukan persetujuan model riil.
- Demo score gate tidak membuktikan kualitas model, kesiapan NBA real, atau kelayakan promosi. B tetap tidak lengkap walaupun run memperoleh izin.
- `expected_value` tetap kosong dan `serving_ready` tetap `false` walau score gate menunjukkan `SCORE_READY`, karena consent, riwayat komplain, kelayakan, dan kecocokan produk belum tersambung. Ini bukan bukti action NBA berhasil atau score menghasilkan nilai bisnis.
- Skor churn riil masih `SCHEMA_PARTIAL`; propensity, CLV, dan lifecycle belum punya produser yang disetujui.
- Correlation ID yang sama membantu mengelompokkan audit event, tetapi reconstruction hanya membuktikan event yang benar-benar tersimpan dan dikembalikan API.

## Verifikasi

`tests/test_demo_synthetic_score_flow.py` mencakup flow API pada SQLite in-memory/TestClient dan failure handling terisolasi. Ini bukan PostgreSQL migration, UI/browser, shared deployment, UAT resmi, atau bukti runtime demo.
