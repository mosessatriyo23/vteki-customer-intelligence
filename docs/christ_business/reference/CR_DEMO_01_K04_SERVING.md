# CHANGE REQUEST & DEMO EXEMPTION (CR-DEMO-01)

**ID CR:** CR-DEMO-01  
**Tanggal:** 7 Desember 2026  
**Judul:** Otorisasi Status Serving Skor Prediksi Sintetis pada Lingkungan Demo Capstone  
**Pemohon:** Christ Jevicto (Orang 2 — Decisioning, Activation & Measurement Lead)  
**Status:** DISETUJUI & DITERAPKAN (Demo Mode Only)  

---

### 1. ALASAN KEBUTUHAN BISNIS

Dalam Laporan Review Capstone V-TEKI, reviewer mencatat bahwa layar Rekomendasi NBA, CLV, dan Kampanye selalu berstatus "Kosong" karena skor model tertahan pada status kontrak `SCHEMA_PARTIAL`. Agar pengujian UAT end-to-end (UAT-01, UAT-10, UAT-13) dan simulasi demo pada Staging (`https://vteki-customer-intelligence-three.vercel.app/`) dapat berjalan dinamis dan jujur, diperlukan otorisasi evaluasi skor untuk data sintetis demo.

---

### 2. CAKUPAN OTORISASI & ATURAN PENEGAKAN

1. **Persetujuan SoD Valid**: Run model ML sintetis wajib diajukan oleh peran `analyst` dan disetujui (`usage_approved = True`) secara resmi oleh peran `admin` atau `campaign_manager` (`reviewed_by != submitted_by`).
2. **Otorisasi Serving Demo**: Ketika gerbang `VTEKI_ALLOW_SYNTHETIC_DEMO=true` aktif, adapter/loader skor `load_serving_score_row()` diizinkan menganggap run sintetis yang sudah `usage_approved = True` sebagai status `VALID` (Serving Eligible).
3. **Pengaman Lingkungan Produksi**: Jika `VTEKI_ALLOW_SYNTHETIC_DEMO=false` atau pada mode Production biasa, loader tetap menegakkan aturan fail-closed (`SCHEMA_PARTIAL` ditolak).
4. **Pelabelan Visual**: Seluruh payload keputusan sintetis wajib membawa flag `is_simulated = true` dan antarmuka React wajib menampilkan badge "Data Contoh / Simulasi Demo".