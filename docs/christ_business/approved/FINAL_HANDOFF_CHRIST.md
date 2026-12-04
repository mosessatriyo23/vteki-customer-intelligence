# FINAL HANDOFF TEKNO-BISNIS: MODUL DECISIONING, ACTIVATION & MEASUREMENT

**Dokumen:** `docs/christ_business/approved/FINAL_HANDOFF_CHRIST.md`  
**Platform:** V-TEKI Customer & Revenue Intelligence Platform (PT Nusantara Beauty & Wellness — 100% Data Sintetis Akademik UKDW)  
**Tanggal Penyerahan:** 4 Desember 2026 (WIB)  
**Versi:** v1.0 (Handoff Akhir Semester 7)

---

## 1. INFORMASI EKSEKUTIF & IDENTITY HANDOFF

### 1.1 Identitas Penanggung Jawab

| Atribut | Keterangan |
|---|---|
| **Judul Dokumen** | Dokumen Penyerahan Akhir Teknis & Bisnis (Final Handoff) — Modul Decisioning, Activation & Measurement |
| **Nama Mahasiswa** | Christ Jevicto |
| **NIM** | `71230997` |
| **Peran Tim** | Orang 2 — *Decisioning, Activation & Measurement Engineer* |
| **Status Milestone Utama** | **Gate A: APPROVED** & **Gate 2 Baseline (`INTG-v1.0`): FROZEN** (3 Desember 2026 WIB) |
| **Pemberi Persetujuan** | Kak Gio (Mentor V-TEKI), melalui pesan tertulis 3 Desember 2026 (bukti tangkapan layar disimpan Christ) |
| **Lingkup Implementasi Inti** | Selesai (Minggu 1–16) pada lapisan *pure domain services*, kontrak JSON K-06 s/d K-11, unit test, serta spesifikasi integrasi dan UAT sandbox |

### 1.2 Ringkasan Eksekutif & Batas Kepemilikan File (*Anti-Conflict Isolation*)

Modul *Decisioning, Activation & Measurement* bertindak sebagai lapisan pengambil keputusan otomatis (*Next-Best-Action Engine*), penegakan kebijakan protektif pelanggan (*Policy & Guardrail*), simulasi eksekusi kampanye berbasis kelompok kontrol (*Holdout Splitter & Channel Simulator*), serta pengukuran dampak inkremental dan proyeksi pendapatan (*Measurement, Attribution & Forecasting*).

Sesuai arsitektur pemisahan tanggung jawab tim (*Anti-Conflict Isolation*), seluruh logika bisnis Christ dibangun sebagai **fungsi murni (pure functions)** tanpa akses langsung ke basis data, jaringan eksternal, maupun framework HTTP. Pemanggilan dari API/Worker dan persistensi ke PostgreSQL dikelola oleh lapisan platform (James) dan disajikan ke pengguna oleh frontend (Marvin), sedangkan data dan skor prediktif disediakan oleh modul Data/ML (Moses):

- **Area Eksklusif Milik Christ (Orang 2):**
  - `docs/christ_business/` (`approved/`, `integration/`, `demo/`, `reference/`)
  - `contracts/` (`K-06` s/d `K-11` dan `INTG-v1.0.manifest.json`)
  - `services/decision/` (8 sub-modul domain + utilitas waktu)
  - `tests/decision/` (28 berkas suite pengujian Pytest)
- **Area Milik Rekan Tim (Hanya Acuan Baca / Lintas-Tim):**
  - **Moses (Orang 1 — Data & ML):** `services/data/`, `generator/`, `fixtures/`, `docs/moses_data_ai/`, `tests/data/`, serta kontrak `K-01` s/d `K-05` dan `K-12`.
  - **James & Marvin (Orang 3 — Platform & UI):** `api/`, `worker/`, `web/`, `migrations/`, `docs/james_platform/`, `tests/security/`.

> **Catatan Kejujuran Status (Audit Transparan):**  
> Meskipun logika inti di `services/decision/`, kontrak `K-06` s/d `K-11`, serta dokumen bisnis `target_definitions.md v1.5` dan `reason_taxonomy.md` telah selesai dan mendapat persetujuan Mentor pada **3 Desember 2026**, integrasi hilir (*end-to-end serving* penuh lewat API/UI, UAT resmi lingkungan bersama, dan penyediaan beberapa data produser) masih memiliki butir **PENDING / OUTSTANDING** yang dirinci secara transparan pada **Bab 6**.

---

## 2. ARSITEKTUR & INVENTARIS MODUL `services/decision/`

Seluruh implementasi logika keputusan berada di bawah `services/decision/` sebagai modul Python murni, deterministik, 100% *offline*, dan hanya bergantung pada pustaka standar Python. Selain berkas utilitas root `services/decision/__init__.py` dan `services/decision/timeutil.py` (`utc_now`, `to_naive_utc` untuk normalisasi stempel waktu UTC), terdapat **8 sub-folder** arsitektural sebagai berikut:

### 2.1 `services/decision/nba/` — *Next-Best-Action Engine & Serving Layer*

| Berkas | Komponen Utama & Tanggung Jawab Teknis |
|---|---|
| `catalogue.py` | Mendefinisikan `ACTION_CATALOGUE` berisi **11 aksi standar** (`NO_ACTION`, `COMPLAINT_RESOLUTION`, `RELATIONSHIP_MANAGER_CONTACT`, `RETENTION_OUTREACH`, `CROSS_SELL`, `UPSELL`, `RENEWAL_REMINDER`, `SERVICE_REMINDER`, `EDUCATION`, `LOYALTY_REWARD`, `WIN_BACK_OFFER`), lengkap dengan `ActionCategory`, `IncentiveBand`, `allowed_channels`, `action_weight`, `is_commercial`, `blocks_all_commercial`, dan `required_fact_package` (K-06). Menyediakan `export_k06_catalogue()`. |
| `evaluator.py` | Mengevaluasi **5 gerbang independen** (*ML_SCORE*, *BUSINESS_ELIGIBILITY*, *CUSTOMER_CONSENT*, *CONTACT_POLICY*, *PRODUCT_SUITABILITY*) secara terpisah melalui `evaluate_five_gates()` → `GateResult`. Menegakkan aturan kelayakan per aksi sesuai Requirement Bab 4 dan Bab 1 (`RETENTION_OUTREACH` hanya `HIGH`, `EDUCATION` hanya `NEW` + `LOW`, `RENEWAL_REMINDER` sisa ≤ 15 hari dan `propensity_renew ≥ 0.6`, `RELATIONSHIP_MANAGER_CONTACT` `PLATINUM` dengan `HIGH`/`VERY_HIGH` atau keluhan aktif, `WIN_BACK_OFFER` `DORMANT` Bab 1), serta `CONSENT_GATED_CHANNELS` (kewajiban consent kanal `phone` untuk `RELATIONSHIP_MANAGER_CONTACT`) dan jendela `SERVICE_REMINDER` (`-14` s/d `+7` hari, *fail-closed* bila `None`). |
| `ev_calculator.py` | Fungsi murni kalkulasi *Expected Value*: $\text{EV} = \text{Propensity} \times \text{Expected Revenue} \times \text{Action Weight} - \text{Incentive Cost}$, dibulatkan 2 desimal (`EV_ROUNDING_DIGITS = 2`). Menampung konstanta `REVENUE_FACTOR_BY_ACTION` dan `INCENTIVE_COST_RULES` per `IncentiveBand` (berstatus **PROVISIONAL** sebagai placeholder kebijakan). |
| `engine.py` | Orkestrator utama `NBAEngine` (`ENGINE_VERSION = "nba-engine-1.1.0"`). Menjalankan validasi numerik `scores_are_valid()` (termasuk penjaga `OverflowError`/`ValueError` untuk input ekstrem seperti `10**400`), pengecekan kedaluwarsa skor 30 hari, pemeriksaan suppression mutlak dan fatigue cap sebelum kandidat dihitung, `evaluate()`, dan `decide()` yang mengeluarkan `DecisionRecord` patuh **K-07** dengan `DEFAULT_MIN_EV_THRESHOLD = 1000.0` (Rp 1.000) dan fallback sadar `NO_ACTION` (`OPT_OUT_SUPPRESSED`, `FREQ_CAP_SUPPRESSED`, `ALL_CANDIDATES_BLOCKED`, `BELOW_MIN_EV`). |
| `context_factors.py` | Menghitung `compute_context_factors()` secara deterministik dari masukan engine (bukan kontribusi model ML): `MEMBERSHIP_EXPIRING` (≤ 15 hari) dan `UNRESOLVED_COMPLAINT` (`OPEN_SEVERE`, `OPEN_MILD`, `IN_PROGRESS`), berlabel `source = "BUSINESS_RULE"`. Sumber `None` tidak menghasilkan faktor; `NO_CROSS_CATEGORY` sengaja dinonaktifkan. |
| `explain.py` | Menghasilkan `plain_rationale` berbahasa Indonesia sederhana (`PLAIN_RATIONALE_VERSION = "plain-id-1.1"`) untuk UI staf bisnis (*"Kenapa keputusan ini?"*), terpisah dari formatter Moses `score_explanations.explain_contributions` (`score-explanation-id-1.0`, *"Kenapa skor ini?"*) yang disisipkan apa adanya bila skor dipakai. Menjaga agar saat skor hilang/kedaluwarsa (`degraded_input`) tidak ada angka contoh/EV yang ditampilkan. |
| `serving.py` | Jembatan murni `evaluate_customer(...) -> DecisionOutput` yang dipanggil oleh `api/decisions.py` dan `worker/tasks.py`. Menegakkan kontrak input minimum D5 (`D5_NBA_INPUT_CONTRACT.md`): satu cutoff terbaru yang sah per pelanggan tanpa mencampur komponen antar-cutoff, `clv_amount = 0` diperlakukan sah (`BELOW_MIN_EV`, `degraded_input=False`) sedangkan field hilang/NaN ditolak penuh (*fail-closed*; *mode terbatas per aksi* ditunda ke Tahap 2). Mengelola 3 keadaan skor UI (`SCORE_MISSING`, `SCORE_PRESENT_NOT_APPROVED`, `SCORE_READY`), memverifikasi review independen (`reviewed_by != submitted_by` dan `!= model_author`), izin pakai eksplisit `usage_approved is True`, status kontrak `SCHEMA_PARTIAL` / `INVALID_SCORE` (`SCORE_CONTRACT_NOT_SERVING`), ketidakcocokan ID (`SCORE_CUSTOMER_MISMATCH`), skor kedaluwarsa 30/31 hari dari cutoff (`SCORE_EXPIRED`), serta pelaporan jujur `unavailable_sources` dan `serving_ready`. |

### 2.2 `services/decision/policy/` — *Policy & Suppression Guardrails*

| Berkas | Komponen Utama & Tanggung Jawab Teknis |
|---|---|
| `fatigue.py` | Fungsi `check_frequency_cap()` menegakkan batas maksimum **2 kontak komersial per 14 hari rolling** (`FREQ_CAP_MAX_CONTACTS = 2`, `FREQ_CAP_WINDOW_DAYS = 14`). Menghasilkan `FREQ_CAP_SUPPRESSED`. Aksi non-komersial (`COMPLAINT_RESOLUTION`, `SERVICE_REMINDER`) dikecualikan dari penghitungan batas frekuensi. |
| `suppression.py` | Fungsi `check_suppression()`, `is_opted_out()`, `has_unresolved_complaint()`, dan `CustomerConsent.from_k10(...)`. Menegakkan pemblokiran mutlak pada `is_global_opt_out = True` (`OPT_OUT_SUPPRESSED`) maupun tiket keluhan aktif `OPEN_SEVERE_COMPLAINT` (`COMPLAINT_SUPPRESSED`, reason code `EXCL_OPEN_SEVERE_COMPLAINT` — hanya mengizinkan `COMPLAINT_RESOLUTION`). Memastikan status consent `UNKNOWN`, `EXPIRED`, `BLOCKED`, atau kanal tidak tercantum diperlakukan sebagai **BLOCKED** (*most restrictive wins*). |

### 2.3 `services/decision/nudge/` — *Personalized Nudge & Safety Scanner*

| Berkas | Komponen Utama & Tanggung Jawab Teknis |
|---|---|
| `generator.py` | Fungsi `generate_nudge()` dan `approve_draft()`. Menyusun draf pesan personal berbasis templat per aksi dengan substitusi variabel **whitelist** ketat (`ALLOWED_VARIABLES`: `first_name`, `preferred_branch`, `points_balance`, `offer_validity`). Fakta hilang menghasilkan `DRAFT_REJECTED_MISSING_FACTS` (tidak mengarang teks). Setiap draf berstatus `GENERATED_DRAFT` dengan `requires_human_approval = True` hingga disetujui manusia. |
| `safety.py` | Fungsi `scan_message()` (100% offline regex scanner). Memblokir pelanggaran (`MESSAGE_BLOCKED_BY_GUARDRAIL`) untuk: `MEDICAL_CLAIM`, `ABSOLUTE_GUARANTEE`, `DISCOUNT_ABOVE_CAP`, `FORBIDDEN_TERM`, dan `UNRESOLVED_PLACEHOLDER`. Menegakkan `MAX_DISCOUNT_PERCENT = 30.0` dan batas per band (`BAND_MAX_DISCOUNT_PERCENT`: NONE 0%, LOW ≤ 10%, MEDIUM ≤ 20%, HIGH ≤ 30%) dengan eskalasi `INCENTIVE_ESCALATED`. Dilengkapi deteksi anti-penghindaran: **homoglyph folding** (huruf Kiril/Yunani), **spaced-letter collapsing** (`p a s t i`), dan **konversi kata angka diskon** (*"sembilan puluh persen"* → 90%). |

### 2.4 `services/decision/campaign/` — *Holdout Splitter & Campaign Pipeline*

| Berkas | Komponen Utama & Tanggung Jawab Teknis |
|---|---|
| `holdout.py` | Fungsi `hash_bucket()`, `assign_group()`, dan `split_from_campaign()`. Membagi audiens menjadi **90% Treatment Group** dan **10% Holdout Control Group** (`DEFAULT_HOLDOUT_RATIO = 0.10`) secara acak-deterministik memakai hashing **SHA-256** (`customer_id:random_seed`, 53 bit teratas) sesuai Kontrak K-08. |
| `execution.py` | Fungsi `build_simulated_execution_result()` untuk ringkasan eksekusi simulator worker (`delivery_mode="simulated"`, `external_delivery=False`, wajib kanal `*_sim`). |
| `pipeline.py` | Fungsi orkestrator `run_campaign(...) -> CampaignRunResult`. Menggabungkan keputusan NBA → draf + Safety Scanner → persetujuan manusia (`approved_by` wajib) → Holdout Split → simulasi kanal offline (`control_exposure_count = 0`) → kalkulasi uplift bila outcome K-09 tersedia (atau `AWAITING_OUTCOMES` bila kosong), sekaligus mengeluarkan `audit_events()` dan `contact_rows`. |

### 2.5 `services/decision/simulator/` — *Internal Offline Channel Simulator*

| Berkas | Komponen Utama & Tanggung Jawab Teknis |
|---|---|
| `channel_sim.py` | Kelas `ChannelSimulator` untuk menyimulasikan kanal `email`, `push`, dan `sms` (`email_sim`, `push_sim`, `sms_sim`, `push_notification`) **100% offline** tanpa `socket`, `http`, atau panggilan jaringan eksternal (memenuhi **NFR-10 / T-SEC-03**). Memeriksa keanggotaan `CONTROL` sebelum langkah pengiriman agar kelompok kontrol selalu memiliki *zero exposure* (`SKIPPED_CONTROL_HOLDOUT`). |

### 2.6 `services/decision/measurement/` — *Uplift Measurement Engine*

| Berkas | Komponen Utama & Tanggung Jawab Teknis |
|---|---|
| `uplift.py` | Fungsi `compute_uplift(...) -> UpliftResult`. Menghitung *True Incremental Revenue* dan *Incremental Conversions* secara *intent-to-treat*: $\text{Incremental Revenue} = \text{Rev}_T - \left(\text{Rev}_C \times \frac{N_T}{N_C}\right)$ beserta **CI 95%** (`Z_95`). Memisahkan secara tegas metrik `OBSERVED` dan `INCREMENTAL`, mendukung basis pendapatan `REFUND_ADJUSTED` (default), `GROSS`, dan `NET` pada jendela konversi default **30 hari** dan penyesuaian refund **14 hari** (status `PROVISIONAL` vs `FINAL`). |

### 2.7 `services/decision/attribution/` — *Last-Touch Attribution*

| Berkas | Komponen Utama & Tanggung Jawab Teknis |
|---|---|
| `touchpoint.py` | Mengatribusikan event konversi K-09 ke paparan kampanye (*touchpoint*) terakhir dalam jendela konversi (`STATUS_ATTRIBUTED`, `STATUS_NO_TOUCHPOINT`, `STATUS_OUTSIDE_WINDOW`). Mencatat konflik multi-kampanye (`competing`) dan *tie-breaking* deterministik. Menegaskan bahwa atribusi individu **bukan inkrementalitas** (`is_incremental` selalu `None` pada tingkat individu). |

### 2.8 `services/decision/forecasting/` — *Revenue Scenario Projector*

| Berkas | Komponen Utama & Tanggung Jawab Teknis |
|---|---|
| `projector.py` | Proyeksi pendapatan **1–3 bulan ke depan** (`MIN_HORIZON_MONTHS = 1`, `MAX_HORIZON_MONTHS = 3`) membandingkan `baseline_revenue` (*run-rate* historis) terhadap `campaign_revenue` (`Baseline + Incremental × realization × decay`). Setiap keluaran wajib membawa daftar `assumptions` eksplisit dan penanda `is_provisional` agar tidak disajikan sebagai kepastian fakta. |

---

## 3. KONTRAK INTEGRASI & PEMBEKUAN BASELINE (GATE 2 FROZEN)

Berdasarkan persetujuan tertulis Mentor V-TEKI (**Kak Gio**) pada **3 Desember 2026**: *"Pembekuan Kontrak (Gate 2) Boleh dan Wajib"*, enam kontrak integrasi milik Christ (`K-06` s/d `K-11`) dibekukan secara resmi pada baseline **`INTG-v1.0`**.

### 3.1 Inventaris & Hash SHA-256 Kanonik (`contracts/INTG-v1.0.manifest.json`)

Metode hash dihitung atas representasi JSON kanonik (`json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False)` dalam encoding UTF-8) sehingga kebal terhadap perbedaan *line ending* Windows (CRLF) dan CI Linux (LF).

| ID | Berkas Skema | Deskripsi Kontrak | SHA-256 Kanonik (`INTG-v1.0`) |
|---|---|---|---|
| **K-06** | `contracts/K-06_action_catalogue.json` | Katalog aksi NBA (10 aksi bisnis + `NO_ACTION`), kanal, band insentif, dan `required_fact_package` | `380924896ed2e38d9aa6c5977bb640f54b4fa108bb8d8b5c92a864369784c3a6` |
| **K-07** | `contracts/K-07_decision_record.json` | Struktur rekaman keputusan NBA (`decision_id`, `candidates[]`, `checks[]` 5 gerbang, `rationale_text`, `correlation_id`, `degraded_input`, `no_action_reason`) | `f245820e2aa8d145c36f74287f822a3c17154f2c58b7cbe60f75533cbc121811` |
| **K-08** | `contracts/K-08_campaign_identifier.json` | Identitas kampanye, jendela paparan/konversi 30 hari, adjustment 14 hari, `control_holdout_ratio` (0.10), dan `random_seed` | `b61e36dea43db3a34eef80e6d3e2763bcaf5509e11c7b546f8b3dc43caf35e48` |
| **K-09** | `contracts/K-09_outcome_definition.json` | Definisi konversi (`PURCHASE`, `MEMBERSHIP_RENEWAL`, `UPGRADE`, `BOOKING`), transisi `GROSS` → `NET_FINALIZED`, dan jendela penyesuaian | `4162746c85a282a37aaff72361668b88a2daf879f35d780dc0bdf537f50ff205` |
| **K-10** | `contracts/K-10_consent_contract.json` | Kontrak consent per kanal, `is_global_opt_out`, aturan fail-closed `UNKNOWN`/`EXPIRED`, dan `most_restrictive_wins: true` | `79ffebf7836872817e1ba5fee1d0ad8374e02e3fb2b3aa6d5fb56ddf6726f161` |
| **K-11** | `contracts/K-11_audit_event_contract.json` | Kontrak audit event terpusat dan kewajiban `X-Correlation-ID` | `058d9c4d2de5b9ee7450c250ed25ed7896a44046c8175eecb0571b4c93326ef7` |

**Penegakan Otomatis & Cakupan Kontrak Lain:**
- Integritas keenam hash di atas dikunci oleh `tests/decision/test_contract_baseline_frozen.py` (**16 test lulus**). Setiap perubahan isi kontrak tanpa pembaruan manifest otomatis menggagalkan CI.
- **Kontrak `K-01` s/d `K-05` dan `K-12` (Pemilik: Moses):** Sengaja dicatat pada `outside_this_manifest` di `INTG-v1.0.manifest.json`. Pada salinan repositori yang diverifikasi Christ, `K-01` s/d `K-05` telah hadir sedangkan `K-12` belum di-hash dalam manifest; pembekuan manifest Christ tetap aman dan tidak menghalangi penggabungan kontrak Moses melalui mekanisme Change Request.
- **Catatan K-11 vs `api/audit.py`:** `api/audit.py` saat ini masih memakai kolom datar (`actor_id`, `entity_type`, `path`) alih-alih objek K-11 (`actor`, `action`, `entity`, `status`). Penyelarasan implementasi API ke K-11 **bukan** perubahan kontrak dan tidak memerlukan CR.

### 3.2 Prosedur Change Request (CR) Formal

Acuan lengkap prosedur terdapat pada `docs/christ_business/approved/INTG_v1.0_BASELINE.md`:
1. **Klasifikasi:** **Minor (`INTG-v1.1`)** untuk penambahan field opsional atau nilai enum yang kompatibel mundur; **Mayor (`INTG-v2.0`)** untuk penghapusan/perubahan tipe atau makna field, penambahan field `required`, atau penghapusan enum. (Perubahan spasi, indentasi, atau urutan kunci bukan perubahan kontrak.)
2. **Alur 6 Langkah Wajib:** (1) Pengajuan templat CR (`CR-INTG-001` dst.), (2) Analisis dampak produsen & konsumen lintas tim (Moses, James, Marvin, Christ), (3) Persetujuan tertulis Mentor V-TEKI, (4) Implementasi kontrak + produsen + konsumen + test dalam satu PR, (5) Pembaruan versi manifest, hitung ulang SHA-256 kanonik, dan catat di riwayat baseline, (6) Verifikasi kelulusan `tests/decision/test_contract_baseline_frozen.py`.

---

## 4. TARGET DEFINISI BISNIS & TATA KELOLA (GATE A APPROVED)

Acuan normatif berada pada `docs/christ_business/approved/target_definitions.md` (**v1.5 — DISETUJUI 3 Desember 2026**) dan `docs/christ_business/approved/reason_taxonomy.md` (**`christ-reason-taxonomy-1.5-draft` — DISETUJUI 3 Desember 2026**). Persetujuan Mentor berlaku atas dokumen sebagaimana tertulis — seluruh label `PENDING` di dalam dokumen tetap terbuka (lihat Bab 6).

### 4.1 Definisi Churn, Cohort & Resolusi Horizon (`target_definitions.md` §1)

- **Churn Horizon:** **90 hari kalender WIB (UTC+7)** ke depan sejak tanggal prediksi (`(prediction_date, prediction_date + 90 hari]`). Kontradiksi teks pada `Requirement_Capstone.md` Bab 2.1 (yang menyebut 180 hari pada definisi churn dan 90 hari pada prediction horizon) telah diselesaikan ke **90 hari** (dikonfirmasi Mentor 29 Nov & disetujui 3 Des 2026; angka 180 hari hanya dipakai pada syarat keanggotaan segmen aturan `CHURNED`).
- **Cohort Aktif (*Eligible*):** Pelanggan dengan minimal **1 churn negation event** dalam jendela (`prediction_date - 365 hari, prediction_date]` berdasarkan tanggal WIB. Pelanggan `NEVER_TRANSACTED` dikeluarkan dari cohort ML. *(Catatan: `services/data/models/labels.py` lama masih menghitung cohort dari transaksi saja; penyelarasan ke 3 event diserahkan ke Moses sebagai `label_version` baru.)*
- **Label Tidak Lengkap:** Bila observasi belum mencapai `prediction_date + 90 hari`, label wajib `null`, **bukan** `0`.
- **3 Churn Negation Events (salah satu cukup untuk `Churn = 0`):**
  1. Minimal **1 transaksi POS** berstatus `COMPLETED` atau `PARTIAL_REFUND` (`CANCELLED`/`REFUNDED` tidak dihitung);
  2. **Kunjungan fisik terverifikasi** (`customer_visits.csv`, status `COMPLETED`);
  3. **Perpanjangan keanggotaan** (`membership_events.csv`, `event_type = RENEWAL`).
- **Parameter Skor:** Masa berlaku `valid_until = 30 hari` sejak `score_generated_at`; Risk Band cut-offs: `LOW` (< 0.30), `MEDIUM` (0.30–0.60), `HIGH` (0.60–0.80), `VERY_HIGH` (≥ 0.80).

### 4.2 Valuasi CLV & 4 Tier CLV (`target_definitions.md` §2)

$$\text{CLV} = \text{Historical\_Spend\_12m} + \left(\text{Avg\_Txn\_Value} \times \text{Freq\_Per\_Month} \times 12 \times \text{Retention\_Factor}\right)$$

- **Makna Gross/Net Revenue (Dikonfirmasi Mentor 3 Des 2026: *"sudah sangat sesuai"*):** CLV mengukur **pendapatan yang diterima bisnis**, bukan laba/margin. Nilai per transaksi didefinisikan sebagai `actual_revenue = net_amount - refund_amount`, dengan `net_amount = gross_amount - discount_amount` dalam jendela **rolling 365 hari WIB** untuk transaksi `COMPLETED` dan `PARTIAL_REFUND`. Refund yang memengaruhi CLV historis adalah yang sudah diketahui (`known_at ≤ prediction_date`).
- **Retention Factor:** Default lama `0.7` telah dicabut dan proxy `1 - churn_score` dilarang (*target leakage*). Disetujui secara semantik sebagai **proporsi retensi empiris 12 bulan per segmen lifecycle** (sel < 30 pelanggan → `null`), namun **tabel nilainya tetap PENDING dari Moses**.
- **Aturan Pembulatan (Dikonfirmasi Mentor 29 Nov 2026):** Penentuan tier memakai **nilai CLV eksak sebelum pembulatan** (selaras dengan `business_clv.py`); pembulatan `ROUND_HALF_UP` ke rupiah utuh (`Decimal`) hanya dilakukan untuk tampilan/penyimpanan.
- **4 Tier CLV:**

| Tier Bisnis | Ambang Nilai & Syarat | Label Sistem | Implikasi Aksi |
|---|---|---|---|
| **Sangat Tinggi** | `CLV >= Rp 1.000.000` (dan transaksi ≥ 2) | `PLATINUM` | Eligible `RELATIONSHIP_MANAGER_CONTACT`, insentif tertinggi |
| **Tinggi** | `Rp 500.000 <= CLV < Rp 1.000.000` (dan transaksi ≥ 2) | `GOLD` | Retensi proaktif (`RETENTION_OUTREACH`, `WIN_BACK_OFFER`, `LOYALTY_REWARD`) |
| **Sedang** | `Rp 200.000 <= CLV < Rp 500.000` (dan transaksi ≥ 2) | `SILVER` | Penawaran standar tanpa eskalasi insentif |
| **Rendah / Riwayat Kurang** | `CLV < Rp 200.000` **atau** transaksi `< 2` | `INSUFFICIENT_HISTORY` | Dikecualikan dari filter tier |

### 4.3 Matriks Lifecycle, Rekonsiliasi Bab 4 & Policy (`target_definitions.md` §3–§4)

- **9 Segmen Lifecycle (`REACTIVATED` > `LOYAL` > `NEW` > `NEVER_TRANSACTED` > `CHURNED` > `DORMANT` > `AT_RISK` > `ACTIVE` > `OCCASIONAL`):** Recency dijadikan kriteria primer pada celah `AT_RISK`/`DORMANT`. `OCCASIONAL` dan `NEVER_TRANSACTED` disetujui sebagai segmen pelengkap dengan perlakuan segmen `NO_ACTION` (dikunci di `tests/decision/test_lifecycle_matrix.py`). `CHURNED` dan masa tenang 30 hari `REACTIVATED` juga ber-aksi segmen `NO_ACTION`, namun tiga **aksi lintas segmen** (`COMPLAINT_RESOLUTION`, `RELATIONSHIP_MANAGER_CONTACT`, `RENEWAL_REMINDER`) tetap diizinkan sesuai **Opsi A** (`tests/decision/test_cross_segment_matrix.py`).
- **Konformansi Ketat Requirement Bab 4 & Bab 1 (`tests/decision/test_bab4_conformance.py`):** Atas arahan Mentor (*"Sesuaikan saja dengan Bab 4"*, 29 Nov 2026; WIN_BACK 30 Nov 2026), aturan kelayakan telah diselaraskan: `RETENTION_OUTREACH` hanya `HIGH`, `EDUCATION` hanya `NEW` + `LOW`, `RENEWAL_REMINDER` mewajibkan `propensity_renew ≥ 0.6`, `RELATIONSHIP_MANAGER_CONTACT` dipicu oleh `HIGH`/`VERY_HIGH` atau keluhan aktif, dan `WIN_BACK_OFFER` tetap mengikuti jendela `DORMANT` Bab 1 (`181–365 hari`) sesuai implementasi Moses. Segmentasi **RFM (kuintil)** ditetapkan **di luar cakupan MVP**.
- **Contact Policy (Fatigue Cap):** Maksimum **2 kontak komersial per 14 hari rolling** (`FREQ_CAP_SUPPRESSED`). `COMPLAINT_RESOLUTION` dan `SERVICE_REMINDER` dikecualikan.
- **Suppression Mutlak & Cakupan Opt-Out:** Model resmi adalah **channel-level + global hard stop** (`OPT_OUT_SUPPRESSED` bila `is_global_opt_out = true`; opt-out per kanal menutup kanal bersangkutan). Keluhan berat aktif `OPEN_SEVERE_COMPLAINT` memicu `EXCL_OPEN_SEVERE_COMPLAINT` dan hanya mengizinkan `COMPLAINT_RESOLUTION` (prioritas #1 di bawah global opt-out).
- **Parameter EV & Safety:** `min_ev_threshold = Rp 1.000` (`BELOW_MIN_EV`), pagu diskon global `30%`, batas band `NONE 0% / LOW ≤ 10% / MEDIUM ≤ 20% / HIGH ≤ 30%`, bobot aksi & faktor pendapatan berstatus **PROVISIONAL**.

### 4.4 Aturan 3 Reason Codes & Taxonomy (`reason_taxonomy.md`)

- **4 Konsep Model Aktif:** `RECENCY` (`recency_days`), `FREQUENCY` (`purchase_count_60d/90d/365d`), `SPEND` (`retained_revenue_90d/365d`), dan `TENURE` (`tenure_days`). Kontribusi fitur digabung secara aditif di tingkat konsep (kedua arah `INCREASES_RISK` dan `DECREASES_RISK` dihitung).
- **2 Faktor Konteks Bisnis (`BUSINESS_RULE`, bukan kontribusi model):** `MEMBERSHIP_EXPIRING` dan `UNRESOLVED_COMPLAINT` (`context_factors.py`). Konsep `NO_CROSS_CATEGORY` **dilarang keluar** sampai data kepemilikan kategori tersedia.
- **Aturan Pengisian Bertahap 3 Alasan (Diterima Mentor 3 Des 2026):**
  1. Pertahankan **daftar dasar** = konsep model kuat (`|jumlah| ≥ 0.05`, kedua arah) + faktor konteks aktif; bila jumlahnya sudah **≥ 3**, tampilkan apa adanya tanpa tambahan.
  2. Bila **< 3**, tambahkan bertahap hingga 3: (a) konsep model lemah (`|jumlah| < 0.05`) dengan penanda wajib *"Pengaruhnya kecil terhadap skor."*, lalu (b) rincian jendela waktu dari konsep yang sudah tampil (60/90/365 hari).
  3. Bila fitur observasi masih tidak mencukupi (< 3), tampilkan apa adanya dengan tanda `reasons_below_minimum` — **dilarang mengarang atau menduplikasi alasan**.

---

## 5. LAPORAN PENGUJIAN & ANALISIS UAT

### 5.1 Ringkasan Pengujian Otomatis (Unit, Kontrak & Integrasi Domain)

| Lingkup Pengujian | Perintah / Sumber Verifikasi | Hasil | Status Observasi |
|---|---|---|---|
| **Suite Eksklusif Christ (`tests/decision/`)** | `python -m pytest tests/decision -q` | **1.021 passed** (0 failed, 100%) | Diverifikasi langsung pada sesi handoff 4 Des 2026 (mencakup 28 berkas test: NBA, Policy, Nudge, Simulator, Campaign, Uplift, Attribution, Forecasting, Bab 4, Score States, Baseline Frozen 16 test). |
| **Suite Referensi Bisnis (`docs/christ_business/reference/test/`)** | `python -m pytest docs/christ_business/reference/test -q` | **107 passed** (0 failed, 100%) | Diverifikasi langsung pada sesi handoff 4 Des 2026 (5 berkas regresi katalog, engine, fatigue, suppression). |
| **Seluruh Repositori (Baseline CI SQLite)** | `pytest tests` (tanpa `tests/integration`, `DATABASE_URL=sqlite`) | **1.875 passed** (100% *Green*) | Tercatat pada log verifikasi `catatan8.md` §6 dan `conteks.md`. *(Catatan transparan: di lingkungan lokal tanpa pustaka opsional ML `requirements-models.txt`, `tests/data/test_behavioral.py` dan `test_training_metadata.py` membutuhkan dependensi environment CI penuh.)* |
| **Kualitas & Tipe Statis** | `ruff check .`, `black --check .`, `mypy services api worker` | **Clean / 0 errors** | Tercatat lulus penuh pada `catatan8.md` §6 sebelum penyerahan. |

### 5.2 Ringkasan Dry Run UAT 14 Skenario (`docs/christ_business/demo/UAT_HASIL_DRY_RUN.md`)

Pengujian *dry run* dijalankan memakai skrip otomatis `docs/christ_business/demo/uat_dry_run.py` pada lingkungan **sandbox lokal** (SQLite memori, API/worker, data uji sintetis, tanpa UI). Ringkasan hasil: **11 PASS, 3 TERHALANG, 0 FAIL**.

| ID | Skenario UAT | Level Uji Sandbox | Verdict Dry Run | Keterangan / Ketergantungan Teknis |
|---|---|---|---|---|
| `UAT-01` | Hasil valid (alur lengkap) | API sandbox + service murni | **TERHALANG** | Di API: `score_state = SCORE_READY`, tetapi `serving_ready = False`, `selected_action = NO_ACTION`, `expected_value = None` karena `unavailable_sources = ['consent', 'complaint_history', 'eligibility', 'product_suitability']`. Di *service* murni sintetis: `RETENTION_OUTREACH` (EV Rp 1.630.000). |
| `UAT-02` | Belum ada skor (keadaan 1) | API sandbox | **PASS** | `score_state = SCORE_MISSING`, alasan `SCORE_ROW_MISSING`, `NO_ACTION`, `expected_value = null`, `model_review_status = null`. *(Tampilan UI belum diperiksa di sandbox.)* |
| `UAT-03` | Run menunggu review (keadaan 2) | API sandbox | **PASS** | Impor berhasil (201), `score_state = SCORE_PRESENT_NOT_APPROVED`, `MODEL_RUN_NOT_REVIEWED`, `pending_review`, tanpa EV. *(Tampilan UI belum diperiksa.)* |
| `UAT-04` | Run ditolak (keadaan 2) | API sandbox | **PASS** | Reviewer independen menolak → `rejected`, izin pakai diblokir (409), `NO_ACTION`, tanpa EV. *(Tampilan UI belum diperiksa.)* |
| `UAT-05` | Review oleh pengunggah / pembuat model | API sandbox + service murni | **PASS** | Ditolak 409 saat review maupun izin pakai; pertahanan berlapis `MODEL_RUN_REVIEWED_BY_SUBMITTER` aktif di gerbang skor. |
| `UAT-06` | Sudah direview, belum ada izin pakai / izin dicabut | API sandbox | **PASS** | Tanpa izin → `MODEL_USAGE_NOT_APPROVED`; setelah izin → `SCORE_READY`; pasca-pencabutan (`200`) → langsung diblokir kembali. |
| `UAT-07` | Skor kedaluwarsa (batas 30/31 hari) | API sandbox + service murni | **PASS** | Umur ≤ 30 hari sah (`SCORE_READY`), umur 31 hari → `SCORE_EXPIRED`, `serving_ready = false`, `degraded_input = true`, EV `null`, `NO_ACTION`. |
| `UAT-08` | ID tidak cocok / tanpa pemetaan pasti | API sandbox + service murni | **PASS** | Pelanggan tanpa Golden mapping pasti ditolak API `409`; skor milik ID lain ditolak (`SCORE_CUSTOMER_MISMATCH`). |
| `UAT-09` | Data sebagian hilang (`SCHEMA_PARTIAL` / field kosong) | API sandbox | **PASS** | `SCHEMA_PARTIAL` → `SCORE_CONTRACT_NOT_SERVING` (Keadaan 2); hilangnya `clv_amount` → `SCORE_FIELDS_INCOMPLETE`; sumber non-skor terlaporkan jujur di `unavailable_sources`. |
| `UAT-10` | `NO_ACTION` karena kebijakan | Service murni (sintetis); API terhalang | **TERHALANG** | Di *service* murni lulus: global opt-out → `OPT_OUT_SUPPRESSED`, 2 kontak/14 hari → `FREQ_CAP_SUPPRESSED`, komplain berat → `COMPLAINT_RESOLUTION` + `context_factors`. Di API/UI **TERHALANG** karena feed consent/komplain/kelayakan belum tersambung. |
| `UAT-11` | Worker gagal / retry impor skor | API sandbox + test worker Moses | **PASS** | Impor ganda ditolak (`409`), checksum rusak ditolak (`400`), folder tak sah ditolak, tidak ada hasil parsial; 21 test worker Moses lulus. |
| `UAT-12` | Campaign tanpa persetujuan manusia | API sandbox + worker | **PASS** | Launch saat Draft / PendingApproval ditolak (`409`); kanal non-simulator ditolak `ValueError`. |
| `UAT-13` | Campaign berjalan dan pengukuran | API sandbox + worker + test service | **TERHALANG** | Campaign berizin dapat di-launch (`200`), `external_delivery = False`, `control_exposure_count = 0`, 47 test service lulus; namun di worker `targetable_count = 0`, `sent_count = 0` karena feed consent/komplain/kelayakan belum tersambung. |
| `UAT-14` | Data tersimpan, audit trail, UI kosong | API sandbox | **PASS** | Keputusan dan audit event tersimpan di DB; ditemukan catatan bahwa tiap permintaan API masih memakai `correlation_id` terpisah sehingga rantai `import → review → izin → NBA` belum terhubung oleh satu `correlation_id`. |

> **Penegasan Status UAT Resmi:** `UAT_HASIL_DRY_RUN.md` bukan pengganti UAT resmi. Pada `docs/christ_business/demo/UAT_PLAN.md`, seluruh kolom **"Hasil aktual"** masih berstatus **`BELUM DIJALANKAN`** karena menunggu jadwal sesi UAT bersama Mentor, penunjukan penguji non-pembuat-kode, penyambungan UI, dan lingkungan *deployment* bersama.

---

## 6. CATATAN REVISI & PEKERJAAN AKTIF YANG BELUM SELESAI (OUTSTANDING TASKS)

Bagian ini mendokumentasikan secara jujur seluruh pekerjaan revisi aktif pada **Modul A** dan **Modul B** yang berstatus **PENDING / IN-PROGRESS** per 4 Desember 2026. Sesuai batasan tata kelola dan *scope* penyerahan dokumen ini, butir-butir di bawah **TIDAK DIKLAIM SELESAI** dan **tidak dilakukan eksekusi kode revisinya**.

### 6.1 MODUL A: Audit Tata Kelola & Pemetaan UAT *(Status: PENDING / IN-PROGRESS)*

1. **Matriks Ekspektasi Skor & Perilaku Pasca-Revokasi Consent:**
   Pemetaan formal perilaku ujung-ke-ujung (API + Engine + UI) untuk tiga kondisi skor beserta revokasi izin harus diverifikasi di lingkungan terintegrasi:

   | Keadaan | Kondisi Sistem | `score_state` | `serving_ready` & EV | Aksi NBA | Catatan / Pasca-Revokasi |
   |---|---|---|---|---|---|
   | **(A)** | Skor lengkap, reviewed independen, `usage_approved = True`, umur ≤ 30 hari, seluruh feed sumber tersambung | `SCORE_READY` | `serving_ready = true`; `expected_value` berupa angka IDR sistem | Sesuai matriks aksi & EV ≥ Rp 1.000 | Pada kondisi API saat ini (`unavailable_sources` belum kosong), `serving_ready` tetap **`false`** dan `expected_value = null` (`NO_ACTION`). |
   | **(B)** | Baris skor ada, tetapi kontrak `SCHEMA_PARTIAL` / field wajib kosong (`SCORE_FIELDS_INCOMPLETE`) / umur > 30 hari (`SCORE_EXPIRED`) / `SCORE_CUSTOMER_MISMATCH` / belum direview (`pending_review`/`rejected`) / `usage_approved != True` | `SCORE_PRESENT_NOT_APPROVED` | `serving_ready = false`; `expected_value = null` (UI tulis `Kosong`) | `NO_ACTION` (kecuali jalur keluhan berat bila tersambung) | Bila `usage_approved` dicabut menjadi `False`, evaluasi berikutnya langsung memblokir skor (`MODEL_USAGE_NOT_APPROVED`, diuji di UAT-06). |
   | **(C)** | Tidak ada baris skor untuk Golden Customer (`SCORE_ROW_MISSING`) | `SCORE_MISSING` | `serving_ready = false`; `expected_value = null` (UI tulis `Kosong`) | `NO_ACTION` | Tidak pernah menampilkan angka dummy/contoh. |
   | **Pasca-Revokasi Consent** | Pelanggan melakukan *global opt-out* (`is_global_opt_out = true`) atau opt-out pada seluruh kanal aksi terkait setelah sebelumnya *opt-in* | Mengikuti keadaan skor | `expected_value = 0.0` (dari engine fallback) / blokir kanal | `NO_ACTION` (`OPT_OUT_SUPPRESSED`) atau blokir di `check_channel_availability` | Global opt-out mutlak, mengalahkan skor tinggi bahkan mengalahkan `COMPLAINT_RESOLUTION` keluar ke pelanggan (penanganan keluhan menjadi tugas internal). Belum dapat dipicu lewat API nyata sampai feed consent disambungkan James. |

2. **Eksekusi 14 Skenario UAT Deploy & Penetapan Butir 1–4 A3.2 `catatan5.md`:**
   - **UAT Resmi di Lingkungan Deploy:** Masih **`BELUM DIJALANKAN`** di `UAT_PLAN.md`. Hasil *dry run* mencatat **11 PASS, 3 TERHALANG (`UAT-01`, `UAT-10`, `UAT-13`), 0 FAIL**. Skenario terhalang wajib tetap dicatat apa adanya (*terhalang/gagal*) sampai feed API tersambung.
   - **Audit Butir 1–4 §3.2 `catatan5.md` (Aksi Lintas Segmen & Konformansi Bab 4):**
     - Secara logika *engine* (`evaluator.py` & `catalogue.py`), arahan Mentor (*"Sesuaikan saja dengan Bab 4"*, 29 Nov 2026) untuk 4 butir temuan Christ di `catatan5.md` §3.2 telah diselaraskan pada revisi 29 Nov (`catatan6.md`):
       1. `RETENTION_OUTREACH`: dikembalikan ke Churn Risk `HIGH` saja (pelanggan `GOLD` + `VERY_HIGH` menjadi `NO_ACTION`; `PLATINUM` + `VERY_HIGH` tetap ke `RM_CONTACT`).
       2. `EDUCATION`: dibatasi ke segmen `NEW` saja (`OCCASIONAL` menjadi `NO_ACTION`).
       3. `RENEWAL_REMINDER`: mewajibkan `propensity_renew ≥ 0.6` (placeholder `PROVISIONAL`). **Konsekuensi aktif:** karena belum ada produser `propensity_renew` yang disetujui, aksi ini tidak menyala pada data nyata sampai Moses menyediakannya.
       4. `RELATIONSHIP_MANAGER_CONTACT`: pemicu keluhan aktif (`OPEN_SEVERE`, `OPEN_MILD`, `IN_PROGRESS`) ditambahkan di `evaluator.py` bersama `HIGH`/`VERY_HIGH` untuk `PLATINUM` (tanpa pembatasan segmen lifecycle — sesuai Opsi A Bab 4).
     - **Yang masih outstanding dari audit ini:** (a) pembuktian ke-4 butir serta skenario `WIN_BACK` (Butir 5, Bab 1 `DORMANT`) dan `CROSS_SELL` kategori produk (Butir 6, menunggu feed `purchased_categories`) pada **UAT lingkungan deploy nyata**, (b) penyelarasan produser `propensity_renew`, dan (c) pengesahan hasil UAT resmi.

3. **Penegasan Batasan Presentasi (Kejujuran Realita Sistem Saat Ini):**
   - Walaupun skor berada pada status **`SCORE_READY`**, respons API keputusan saat ini menghasilkan **`expected_value = null`** dan **`serving_ready = false`**, lalu memilih **`NO_ACTION`** secara *fail-closed* karena 4 sumber data non-skor di `api/decisions.py` dan `worker/tasks.py` masih belum tersambung (`unavailable_sources = ['consent', 'complaint_history', 'eligibility', 'product_suitability']` — loader mengirim `None`, sedangkan riwayat kontak `load_contact_history` sudah tersambung di `api/decisions.py`).
   - Skor churn riil dari pipeline ML saat ini masih berstatus kontrak **`SCHEMA_PARTIAL`** (baru menyediakan skor `CHURN` + band FRD `0,30/0,60/0,80`), sehingga pada alur nyata akan tertahan sebagai Keadaan 2 (`SCORE_CONTRACT_NOT_SERVING`). Sesuai `D5_NBA_INPUT_CONTRACT.md` §1–§4, skor churn + band saja belum cukup untuk aksi apa pun karena seluruh aksi promosi wajib memakai `clv_amount` (`EV >= Rp 1.000`, terverifikasi pada 60 kombinasi lifecycle × tier × band), `churn_risk_band` harus berasal dari satu fungsi pemotong Moses (engine tidak mendeteksi inkonsistensi skor vs band), dan *mode terbatas per aksi* ditunda ke Tahap 2.
   - Komponen **`propensity`** (`propensity_purchase`, `propensity_renew`), **`CLV`** (`Retention_Factor` 12 bulan), dan **`lifecycle`** (`snapshot.py` sinkronisasi 3-event & pembersihan `UNCLASSIFIED`) belum memiliki produser produksi yang disetujui penuh; demikian pula `replenishment_cycle_days` sehingga `SERVICE_REMINDER` selalu non-aktif (*fail-closed*).
   - *(Catatan sinkronisasi `D5_NBA_INPUT_CONTRACT.md`)*: Temuan lama di D5 §5–§6 soal `api/decisions.py` mengirim `EligibilityProfile(tenure_days=0, ...)` dan fallback `customer_code` pada D4 telah diperbaiki di kode `api/decisions.py` saat ini (kini mengirim `eligibility=None` dan mewajibkan Golden Customer mapping eksak dengan `409`).

4. **Pemetaan Bukti & Gap UAT (14 Skenario, Audit Trail & Visual 3 Kondisi UI):**
   - Belum ada pemetaan bukti lintas-lingkungan (*screenshot* UI + `decision_id` PostgreSQL + rantai `correlation_id`) untuk 14 skenario `UAT_PLAN.md`.
   - Gap jejak audit (`UAT-14`): setiap panggilan endpoint API masih menerbitkan `correlation_id` terpisah sehingga rantai `import → review → usage_approved → NBA` belum tertaut dalam satu `correlation_id`, dan rekaman `dec.nba_decisions` mencatat `model_version` tetapi belum menautkan `run_id`.
   - Gap visual UI 3 kondisi skor (`UI_SCORE_STATES_SPEC.md` §8): pengujian fungsi `scoreServingStatus` dan `scoreAvailabilityLabel` pada `web/src/App.tsx` menggunakan `docs/christ_business/demo/ui_score_status_check.mjs` baru lolos **7 dari 11 kondisi** — kondisi `SCORE_CONTRACT_NOT_SERVING` + `pending_review`, `SCORE_CONTRACT_NOT_SERVING` + `reviewed`, `SCORE_EXPIRED`, dan `SCORE_CUSTOMER_MISMATCH` masih tertutup oleh pengecekan `modelReviewStatus` lebih awal di `App.tsx`, serta belum ada tangkapan layar resmi ketiga kondisi dari deployment berjalan.

5. **Status Persetujuan Mentor yang Masih `PENDING`:**
   Sesuai prinsip integritas dokumen, butir berikut **tetap berstatus `PENDING`** dan **TIDAK boleh ditulis sebagai disetujui**:
   - **Jadwal sesi UAT resmi & penandatangan lampiran UAT** (jawaban Mentor 3 Des 2026: *"nanti dibicarakan lagi"*).
   - **Definisi final *"campaign jalan beneran"*** untuk demo/UAT (usulan Christ: simulator berlabel sudah memadai, menunggu konfirmasi tertulis Mentor/Dosen — butir D7).
   - **Tabel empiris `Retention_Factor` 12 bulan per segmen lifecycle** (tugas Moses — §2.3 `target_definitions.md`).
   - **Jendela konversi spesifik per aksi, minimum *meaningful lift*, dan ukuran sampel minimum** untuk kriteria keberhasilan KPI (§7.1 & §7.4 `target_definitions.md` — pilihan bisnis Christ + Dosen).
   - **Data `replenishment_cycle_days` & `last_purchase_date` per kategori** (`SERVICE_REMINDER` — tugas Moses) serta **data kepemilikan kategori (`CROSS_SELL`) dan tier membership (`UPSELL`)** (tugas Moses/James).
   - **Acceptance test K-09** lintas produsen (James) dan konsumen (Christ), serta **konfirmasi akhir Dosen Pembimbing akademik** atas resolusi kontradiksi 180 vs 90 hari dan ambang KPI bila diperlukan sidang.

---

### 6.2 MODUL B: Integrasi Variabel Dashboard UI *(Status: PENDING / IN-PROGRESS)*

Seluruh pekerjaan pada Modul B berada pada area kode milik **James (`api/`, `migrations/`)** dan **Marvin (`web/`)** dan berstatus **belum dikerjakan / outstanding** pada penyerahan ini:

1. **Seeding Data Keputusan NBA Patuh Kontrak K-07 (`dec.nba_decisions`):**
   - Belum ada skrip *seeding* terstandar untuk mengisi tabel PostgreSQL `dec.nba_decisions` (dan `gov.decision_traces`) dengan rekaman keputusan sintetis yang valid terhadap skema JSON **K-07** (`decision_id`, `selected_action_id`, `candidates[]`, `checks[]`, `rationale_text`, `score_state`, `score_unavailable_reason`, `serving_ready`, `degraded_input`, `no_action_reason`, `correlation_id`).

2. **Wiring Variabel Agregat API ke Frontend:**
   - Pada `api/decisions.py` saat ini baru tersedia `GET /decisions/next-best-actions` (daftar keputusan per baris) dan `POST /decisions/next-best-actions/evaluate`; endpoint ringkasan **`GET /decisions/summary`** **belum tersedia**.
   - Pada `api/monitoring.py` saat ini baru tersedia `GET /monitoring/dashboard`, `POST /monitoring/drift`, dan `POST /monitoring/measurements`; endpoint **`GET /monitoring/metrics`** untuk menyalurkan variabel agregat ke dashboard frontend **belum tersedia**.
   - **5 Variabel Agregat yang Menunggu Wiring Endpoint → UI:**
     1. *Top 5 NBA Actions* (distribusi aksi teratas)
     2. *Total Evaluated Customers* (total pelanggan terevaluasi)
     3. *Suppression Breakdown* (`OPT_OUT_SUPPRESSED`, `EXCL_OPEN_SEVERE_COMPLAINT`, `FREQ_CAP_SUPPRESSED`, `ALL_CANDIDATES_BLOCKED`, `BELOW_MIN_EV`)
     4. *Rasio `NO_ACTION` vs Active Actions*
     5. *Proyeksi EV* (hanya dari keputusan dengan `serving_ready = true` dan `expected_value != null`; dilarang mengagregasi angka null sebagai Rp 0).

3. **Pembaruan UI React (`web/src/App.tsx`):**
   - Penyelarasan fungsi `scoreServingStatus` dan `scoreAvailabilityLabel` pada `web/src/App.tsx` agar memprioritaskan `SCORE_CUSTOMER_MISMATCH`, `SCORE_CONTRACT_NOT_SERVING`, dan `SCORE_EXPIRED` sebelum `modelReviewStatus` (mencapai **11/11** pada `docs/christ_business/demo/ui_score_status_check.mjs`), serta pembedaan visual 3 keadaan skor (`SCORE_MISSING`, `SCORE_PRESENT_NOT_APPROVED`, `SCORE_READY`).
   - Penambahan penanda eksplisit **"Data Sintetis"** dan penegakan aturan `expected_value == null` tampil sebagai `Kosong` (bukan `Rp 0` dan tanpa angka dummy).
   - Implementasi tampilan alasan skor sesuai **spec A9 / `UI_SCORE_STATES_SPEC.md` §9**: menampilkan `reason_display` dua arah (menaikkan vs menurunkan risiko), mempertahankan kalimat penanda *"Pengaruhnya kecil terhadap skor."* dan rincian jendela waktu tanpa disembunyikan, serta memisahkan panel **`context_factors`** dengan label wajib **"Faktor konteks (aturan bisnis, bukan hasil model)"**.
   - Integrasi widget dan grafik (*chart*) statistik Dashboard NBA yang membaca langsung variabel agregat dari `GET /decisions/next-best-actions`, `GET /decisions/summary`, dan `GET /monitoring/metrics`.

---

## 7. MANIFEST BERKAS REPOSITORI & PENUTUP

### 7.1 Inventaris Lengkap Berkas Milik Christ Jevicto

#### A. Kode Layanan Domain (`services/decision/` — 28 Berkas Python)

| Sub-Folder | Berkas |
|---|---|
| *Root* | `services/decision/__init__.py`, `services/decision/timeutil.py` |
| `nba/` | `services/decision/nba/__init__.py`, `catalogue.py`, `context_factors.py`, `engine.py`, `evaluator.py`, `ev_calculator.py`, `explain.py`, `serving.py` |
| `policy/` | `services/decision/policy/__init__.py`, `fatigue.py`, `suppression.py` |
| `nudge/` | `services/decision/nudge/__init__.py`, `generator.py`, `safety.py` |
| `simulator/` | `services/decision/simulator/__init__.py`, `channel_sim.py` |
| `campaign/` | `services/decision/campaign/__init__.py`, `execution.py`, `holdout.py`, `pipeline.py` |
| `measurement/` | `services/decision/measurement/__init__.py`, `uplift.py` |
| `attribution/` | `services/decision/attribution/__init__.py`, `touchpoint.py` |
| `forecasting/` | `services/decision/forecasting/__init__.py`, `projector.py` |

#### B. Skema JSON Kontrak Integrasi (`contracts/` — 7 Berkas Milik Christ)

| Berkas | Peran |
|---|---|
| `contracts/INTG-v1.0.manifest.json` | Manifest pembekuan baseline `INTG-v1.0` & hash SHA-256 kanonik K-06 s/d K-11 |
| `contracts/K-06_action_catalogue.json` | JSON Schema Draft-07 Katalog Aksi NBA |
| `contracts/K-07_decision_record.json` | JSON Schema Draft-07 Catatan Keputusan NBA |
| `contracts/K-08_campaign_identifier.json` | JSON Schema Draft-07 Identitas & Holdout Kampanye |
| `contracts/K-09_outcome_definition.json` | JSON Schema Draft-07 Definisi Hasil Konversi & Revenue Basis |
| `contracts/K-10_consent_contract.json` | JSON Schema Draft-07 Kontrak Consent Pelanggan |
| `contracts/K-11_audit_event_contract.json` | JSON Schema Draft-07 Kontrak Audit Event & `X-Correlation-ID` |

*(Catatan: `contracts/business_events.md` dan `K-01` s/d `K-05` merupakan kontrak bersama / sisi Data & ML milik Moses.)*

#### C. Suite Pengujian Otomatis (`tests/decision/` & `docs/christ_business/reference/test/` — 33 Berkas)

| Lokasi | Daftar Berkas Unit & Integration Test |
|---|---|
| `tests/decision/` (28 berkas, **1.021 passed**) | `test_attribution.py`, `test_bab4_conformance.py`, `test_campaign_execution_service.py`, `test_campaign_pipeline.py`, `test_catalogue_k06.py`, `test_channel_simulator.py`, `test_context_factors.py`, `test_contracts.py`, `test_contract_baseline_frozen.py`, `test_cross_segment_matrix.py`, `test_demo_script.py`, `test_e2e_decision_flow.py`, `test_evaluator.py`, `test_ev_calculator.py`, `test_forecasting.py`, `test_holdout.py`, `test_lifecycle_matrix.py`, `test_nba_engine.py`, `test_nba_input_contract.py`, `test_nba_serving.py`, `test_nudge_generator.py`, `test_phase3_integration.py`, `test_phase4_hardening.py`, `test_policy.py`, `test_safety_scanner.py`, `test_score_states.py`, `test_uplift.py`, `test_uplift_measurement.py` |
| `docs/christ_business/reference/test/` (5 berkas, **107 passed**) | `conftest.py`, `test_catalogue.py`, `test_engine.py`, `test_fatigue.py`, `test_suppression.py` |

#### D. Dokumentasi Bisnis, Integrasi, Demo & Logbook (`docs/christ_business/`)

| Direktori | Daftar Berkas |
|---|---|
| `docs/christ_business/` | `README.md` |
| `docs/christ_business/approved/` | `FINAL_HANDOFF_CHRIST.md` *(dokumen ini)*, `target_definitions.md` (v1.5 APPROVED), `reason_taxonomy.md` (v1.5 APPROVED), `GATE_A_REVIEW_REQUEST_2026-11-19.md`, `INTG_v1.0_BASELINE.md` |
| `docs/christ_business/integration/` | `D5_NBA_INPUT_CONTRACT.md`, `HANDOFF_JAMES_MARVIN.md`, `JAWABAN_P1_P8_ISSUE70_CHRIST.md`, `JAWABAN_TIM_D1_D7_CHRIST.md`, `UI_SCORE_STATES_SPEC.md` |
| `docs/christ_business/demo/` | `UAT_PLAN.md`, `UAT_HASIL_DRY_RUN.md`, `run_demo.py`, `uat_dry_run.py`, `ui_score_status_check.mjs` |
| `docs/christ_business/reference/` | `Requirement_Capstone.md`, `conteks.md`, `catatan.md`, `catatan2.md`, `catatan3.md`, `catatan4.md`, `catatan5.md`, `catatan6.md`, `catatan7.md`, `catatan8.md` |

---

### 7.2 Penutup & Pernyataan Serah Terima

Seluruh logika domain inti untuk pengambilan keputusan (*NBA Engine*), penegakan kebijakan pelanggan (*Suppression, Fatigue & Safety Guardrail*), pembekuan kontrak integrasi (`INTG-v1.0` untuk K-06 s/d K-11), kontrak definisi bisnis (`target_definitions.md v1.5` & `reason_taxonomy.md`), serta skema simulasi dan pengukuran inkremental telah diselesaikan, diuji secara menyeluruh (**1.021 unit test Pytest pada `tests/decision/`** dan **107 test referensi** lulus 100%), dan disahkan pada level Gate A dan Gate 2 oleh Mentor V-TEKI pada 3 Desember 2026.

Dengan disusunnya dokumen `FINAL_HANDOFF_CHRIST.md` ini, segala butir lanjutan yang bergantung pada lintas-modul (penyelarasan API audit K-11, penyambungan 4 sumber data non-skor pada API/worker, penyediaan tabel retensi/replenishment/propensity dari modul ML, pelaksanaan UAT resmi di lingkungan bersama, serta integrasi dashboard Modul B di `api/` dan `web/`) telah dipetakan secara eksplisit dan transparan sebagai **pekerjaan outstanding** untuk ditindaklanjuti pada fase integrasi berikutnya tanpa perubahan sepihak terhadap kontrak beku `INTG-v1.0`.

---

**Diserahkan oleh:**  
**Christ Jevicto (NIM: 71230997)**  
*Decisioning, Activation & Measurement Engineer (Orang 2)*  
*V-TEKI Customer Intelligence Platform — Capstone Project UKDW*  
*Tanggal: 4 Desember 2026*
