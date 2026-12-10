# VTEKI Customer Intelligence — Data Integrity & Model Governance Report

- **Date**: 2026-12-10
- **Branch**: `marvin/forecasting-dashboard-ui-vteki-brand`
- **Base `origin/main` SHA**: `c9177ba`

---

## 1. Data Provenance & Integrity Principles

1. **No Synthetic/Mock Fabrication in Operational Flows**: Customer 360, Golden Customer snapshots, Revenue Forecasting, NBA, and Campaign measurement read strictly from persisted database tables and validated API payloads.
2. **Authoritative Live Identity Status (Fixed in this Upgrade)**:
   - Previously, `api/golden_customers.py` served `customer360.profile_snapshots.identity_status` directly, which could display a stale `PROVISIONAL` label even after `identity.golden_customers.status` was updated to `APPROVED`.
   - `_enrich()` and `_serialize()` now read the authoritative live `identity.golden_customers.status` in a batched nested-transaction query (safely falling back to `profile.identity_status` if no row exists or a restricted role lacks table access).
3. **Explicit Distinction of Data States**:
   - **Actual / Observed**: `COMPLETE` monthly revenue history, persisted transactions, and observed customer activity.
   - **Partial / No Data**: Partial months (`PARTIAL`) are explicitly excluded from forecast inputs; missing months (`NO_DATA`) are displayed as `"Tidak ada data (bukan nol)"` — never zero-filled.
   - **Provisional / Forecast Estimate**: Revenue forecasting carries explicit `FORECAST_ESTIMATE` and batch provenance badges; model predictions remain gated behind review and admin usage approval.
   - **Simulated**: Campaign execution strictly enforces simulator-only channels (`email_sim`, `sms_sim`, `push_sim`) validated at the API schema boundary (`api/campaigns.py`).
   - **Unavailable / Awaiting Outcomes**: Segment-level forecast, campaign uplift without exposure/conversion outcomes (`AWAITING_OUTCOMES`), and unapproved model scores are displayed honestly without placeholder zeros.

---

## 2. Model Governance & Fail-Closed Controls

| Control | Enforcement Point | Verified Behavior |
| --- | --- | --- |
| **Model Usage Fail-Closed** | `api/model_predictions.py`, `api/customer_prediction.py` | Predictions require explicit `usage_approved=True` by an `admin`; unapproved runs are never served to operational recommendations. |
| **Model Score Role Restriction** | `api/customer_prediction.py` (`MODEL_READ_ROLES`) | Churn, CLV, and Propensity scores are restricted to `admin` and `analyst`; `operator` and `campaign_manager` receive restricted responses. |
| **Campaign Separation of Duties (FRD §4 — Fixed)** | `api/campaigns.py` (`/approve`), `api/governance.py` (`/campaigns/{id}/approval`) | Campaign creator (`created_by == actor.id`) is now rejected with **HTTP 403** when attempting to self-approve. Independent authorized approver (`admin` or another `campaign_manager`) is required. |
| **Simulator-Only Channel Guard (NFR-10 — Fixed)** | `api/campaigns.py` (`CampaignCreate.channel`) | Request schema restricts `channel` to `Literal["email_sim", "sms_sim", "push_sim"]`, rejecting non-simulator channels (e.g., `"email"`) with **HTTP 422**. |
| **Consent Fail-Closed** | `services/decision/policy/`, `api/campaign_nudge.py` | Unknown/expired/opted-out consent blocks outreach; most-restrictive-wins applies across merged identities. |

---

## 3. Module-by-Module Data & Governance Status (16 Modules)

| # | Module | Status | Evidence & Remaining Blockers |
| --- | --- | --- | --- |
| 1 | Customer Data Integration | **PARTIAL** | Ingestion pipeline & PostgreSQL schema verified; UI batch ingestion status endpoint/screen remains a Christ-assigned module gap (`docs/HANDOFF_CHRIST_20261209.md`). |
| 2 | Identity Resolution | **PARTIAL** | Golden IDs & review queue backend/UI exist; manual Golden approval UI endpoint and non-empty review queue from generator output remain open. |
| 3 | Customer 360 | **PARTIAL** | Live `identity.golden_customers.status` now served over stale snapshot status (verified); consent display on profile card remains pending. |
| 4 | Feature Management | **COMPLETE (Dev/Generator)** | Point-in-time feature contracts & tests pass. |
| 5 | Customer Segmentation | **PARTIAL** | Rule-based RFM & lifecycle live in Customer 360; `WIN_BACK` definition awaits business team decision. |
| 6 | Churn Prediction | **BLOCKED (Governance)** | Pipeline & fail-closed serving verified; independent human peer review (non-author) and 90 vs 180-day churn window decision still required. |
| 7 | Customer Lifetime Value | **PARTIAL / BLOCKED** | Historical + 12m projection displayed; retention factor review, `BRONZE` vs frozen validator conflict, and `CLV_RUN_COMPLETED` audit remain open. |
| 8 | Propensity Scoring | **PARTIAL** | Retail & renewal propensity served under governance; booking source unsupported, isotonic retail calibration & renewal PSI retrain noted. |
| 9 | Next-Best-Action | **PARTIAL / BLOCKED** | EV engine & serving operational; EV parameters (`REVENUE_FACTOR_BY_ACTION`, `INCENTIVE_COST_RULES`, `ADJACENT_CATEGORIES`, `effect_decay_per_month`) remain provisional awaiting business sign-off. |
| 10 | Personalized Nudge | **PARTIAL** | Template preview, save, audit, and fail-closed consent work; reject/edit/versioning workflow remains open. |
| 11 | Campaign Management | **COMPLETE (Core + Dual Control)** | Draft -> PendingApproval -> Approved -> Launch queue works; self-approval now blocked (403) and simulator channels enforced (422). Segment+score audience preview remains enhancement. |
| 12 | Experimentation | **BLOCKED (Infra)** | Treatment/control holdout logic verified in unit tests; live campaign execution requires persistent standalone worker hosting outside Vercel Serverless. |
| 13 | Conversion & Revenue Attribution | **PARTIAL** | `compute_uplift` & `attribute_conversions` implemented; UI honestly reports `AWAITING_OUTCOMES` because generator data has no live exposure/conversion outcomes. |
| 14 | Revenue Forecasting | **PARTIAL** | V-TEKI branded dashboard + KPI strip + Actual vs Forecast Trend + Monthly Breakdown + Backtest MAE verified (11/11 E2E); segment-level forecast & campaign impact scenarios remain unavailable (`segments.status`). |
| 15 | Model & Strategy Monitoring | **COMPLETE (Core)** | Drift metrics, pipeline status, and audit feed operational and fail-closed. |
| 16 | Privacy, Consent & Audit | **COMPLETE (Core)** | Append-only audit middleware hardened with transient pool-timeout retry (17/17 pool tests pass); fail-closed consent & RBAC enforced on API. |

---

## 4. Open Business Decisions (Cannot Be Hardcoded)

1. **Churn Horizon**: 90 days vs 180 days.
2. **`WIN_BACK` Segment Definition**: Criteria for dormant reactivation.
3. **NBA Expected Value (EV) Parameters**: Final business sign-off on `REVENUE_FACTOR_BY_ACTION`, `INCENTIVE_COST_RULES`, `ADJACENT_CATEGORIES`, and `effect_decay_per_month`.
4. **CLV Tier Alignment**: Resolving FRD `BRONZE` tier vs frozen `contracts/INTG-v1.0` validator.
5. **Independent Human Model Review**: Run #1 was reviewed/approved by an agent under owner instruction; an independent human reviewer and business approver are required before production activation.
