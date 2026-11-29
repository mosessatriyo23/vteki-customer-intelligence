# Runbook demo Jalan B — skor sintetis berlabel

**Pemilik skrip:** Moses. **Status data:** seluruh skor adalah **SINTETIS, bukan hasil model**. Demo ini membuktikan *jalur* izin pakai skor, bukan kualitas model.

## Yang dibuktikan

Impor → evaluasi (belum direview) → review oleh orang lain → izin pakai oleh admin → evaluasi (skor dipakai) → izin dicabut → evaluasi (skor berhenti dipakai).

Tiga keadaan skor tampil sekaligus:

| Pelanggan | Skor sintetis | Keadaan yang diharapkan setelah izin |
|---|---|---|
| `SINTETIS-A` | lengkap (7 kolom) | `SCORE_READY` |
| `SINTETIS-B` | sengaja tidak lengkap | `SCORE_PRESENT_NOT_APPROVED` (kolom kurang) |
| `SINTETIS-C` | tidak ada baris skor | `SCORE_MISSING` |

## Prasyarat (James Marvin)

1. Stack ter-deploy, migrasi `0027` sudah diterapkan.
2. Tiga akun berbeda: author (admin/analyst), reviewer (**analyst**, bukan author), decider (**admin**).
3. Tiga pelanggan non-demo dengan pemetaan Golden ID `APPROVED`: `SINTETIS-A/B/C`.
4. File `demo_customers.json`:

```json
{"A": {"golden_id": "<uuid A>", "customer_id": 1},
 "B": {"golden_id": "<uuid B>", "customer_id": 2},
 "C": {"golden_id": "<uuid C>", "customer_id": 3}}
```

## Menjalankan

```bash
export DEMO_AUTHOR_EMAIL=... DEMO_AUTHOR_PASSWORD=...
export DEMO_REVIEWER_EMAIL=... DEMO_REVIEWER_PASSWORD=...
export DEMO_DECIDER_EMAIL=... DEMO_DECIDER_PASSWORD=...
python scripts/demo_synthetic_score_flow.py \
  --base-url http://<host>:8000 --customers demo_customers.json \
  --out demo_synthetic_result.json
```

Setiap langkah dicetak beserta kode HTTP, dan seluruh respons tersimpan di `demo_synthetic_result.json` sebagai bukti. Langkah yang gagal tetap tercatat apa adanya.

## Batasan yang wajib disebutkan saat presentasi

- Skor pada demo ini sintetis. Review dan izin pakai di demo bukan persetujuan model riil.
- `expected_value` tetap kosong dan `serving_ready` tetap `false` walau skor `SCORE_READY`, karena consent, riwayat komplain, kelayakan, dan kecocokan produk belum tersambung. NBA karena itu tidak memilih aksi promosi. Itu perilaku fail-closed yang benar.
- Skor churn riil masih `SCHEMA_PARTIAL`; propensity, CLV, dan lifecycle belum punya produser yang disetujui.

## Verifikasi

`tests/test_demo_synthetic_score_flow.py` menjalankan skrip ini terhadap API nyata (DB sementara) dan memastikan ketiga keadaan skor serta pencabutan izin benar.
