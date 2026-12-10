# VTEKI Customer Intelligence — UI/UX Improvement Report

- **Date**: 2026-12-10
- **Branch**: `marvin/forecasting-dashboard-ui-vteki-brand`
- **Base `origin/main` SHA**: `c9177ba`

---

## 1. Brand Identity Preservation

All UI improvements strictly preserve the official V-TEKI visual identity defined in `web/src/styles/tokens.css` (aligned with `https://www.v-teki.com/` and `V-TEKI Company Profile 2026 v8.pdf`):
- **Typography**: `Inter` (`@fontsource/inter`) for UI/data tables (`tabular-nums`), `Bodoni Moda` (`@fontsource/bodoni-moda`) for editorial headlines, monospace for trace/batch IDs.
- **Color Palette**: V-TEKI Navy (`#051c2c`), Electric Blue (`#2251ff`), Teal (`#0e7c86`), Amber (`#a8620b` / `#f5b855`), crisp light surfaces (`#fafafa`, `#ffffff`, `#f5f7f9`) and hairline borders (`#e5e7eb`).

---

## 2. Module-by-Module UI/UX Audit & Enhancements

| Module / Page | Improvements Implemented & Verified | Governance / Empty State Behavior |
| --- | --- | --- |
| **A. Main Dashboard** | Fixed mobile CTA button wrapping inside `.dashboard-hero` (`@media (max-width: 640px)` in `web/src/styles/app.css`) so buttons like *"Lihat riwayat aktivitas"* no longer clip on 390px viewports. Displays live KPI summary, system health, and embedded V-TEKI Revenue Forecasting Dashboard. | Unknown/failed summary counts render `"tidak diketahui"`, never `"0"`. |
| **B. Customer 360** | Backend (`api/golden_customers.py`) now serves authoritative live `identity_status` from `identity.golden_customers` so approved customers display `APPROVED` instead of stale `PROVISIONAL`. Retains batch provenance pill, server pagination, search, filter, and CSV export. | Missing revenue or unapproved CLV/churn renders `"Belum tersedia"`, never `"Rp 0"`. |
| **C. Segmentation** | Rule-based RFM & Lifecycle badges integrated cleanly in Customer 360 table and profile cards with search/filter support. | Clearly distinguished from ML predictions; `WIN_BACK` awaits business definition. |
| **D. Revenue Forecasting** | Upgraded (`e816621`, `SourceRevenueForecast.tsx` + `SourceRevenueForecast.css`) with 4-card KPI Summary strip, Actual vs Forecast Trend (Area+Line chart with backtest band), Monthly Revenue & Forecast Breakdown (Bar chart), Backtest MAE horizontal comparison bars, structured tables, methodology/provenance, and limitations. Responsive at `1280×800` and `390×844` with 0 horizontal overflow and 0 console errors. | Explicit `FORECAST_ESTIMATE` badge and *"Pendapatan, bukan laba. Ramalan indikatif atas data sintetis, bukan komitmen."* disclaimer. Loading skeleton, RBAC restricted notice, and HTTP 401/403/404/409/500 alert states never show `Rp 0`. |
| **E. Campaign Management** | Added separation-of-duties UX guard in `CampaignPage` (`web/src/App.tsx`): when `campaign.createdBy === currentUserId`, the **Setujui** button is disabled with an explanatory tooltip (*"Pembuat kampanye tidak dapat menyetujui kampanyenya sendiri (FRD §4)"*), synchronized with backend HTTP 403 enforcement. | Displays `AWAITING_OUTCOMES` honestly when live exposure/conversion outcomes are unavailable. |
| **F. Monitoring** | Displays drift metrics, pipeline status, worker health, and latest 100 audit events with trace ID search (`Cari aktivitas atau ID jejak`). | Empty state explicitly states when automated update status cannot yet be displayed. |
| **G. Model Governance** | Displays model runs, review records, independent reviewer metadata, and admin-only usage permission grant/revoke controls (`GovernancePage.tsx` + Models tab). | Fail-closed banner: *"Hasil model baru dipakai untuk rekomendasi setelah admin memberi izin."* |

---

## 3. Accessibility & Responsiveness Standards Verified

- Accessible landmark roles (`region`, `table`, `alert`, `status`, `img` with descriptive `aria-label`s).
- Chart series encoded with both stroke style (solid vs dashed) and marker shapes (circle, hollow circle, rotated diamond), never color alone.
- Zero console errors and zero page errors verified in Playwright Chromium.
- `prefers-reduced-motion: reduce` disables shimmer/transitions cleanly.
