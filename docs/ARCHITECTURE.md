# VTEKI Customer Intelligence — System Architecture

## 1. High-Level Architecture

```mermaid
flowchart LR
  UI["React 19 + TypeScript + Vite SPA (web/)"] -->|"HTTPS / JSON + Bearer JWT + X-Correlation-ID"| API["FastAPI Governance API (api/)"]
  API -->|"SQLAlchemy 2.0 Bounded Pool"| DB[("PostgreSQL 15 / Neon")]
  Worker["Standalone Batch Worker (python -m worker)"] -->|"Lease & Execution Loop"| DB
  Models["Model Artifacts (contract_manifest.json + records.jsonl)"] -->|"Import + Review + Admin Usage Approval"| API
```

## 2. Backend Layers (`api/`, `services/`, `worker/`)
- **Entrypoint & Middleware (`api/main.py`)**: `GovernanceFastAPI` normalizes `/api/*` prefixes and attaches `SecurityHeadersMiddleware`, `SafeExceptionMiddleware` (500/503 + `X-Request-ID`/`X-Correlation-ID` + `Retry-After`), `AuditMiddleware` (append-only audit writes off the event loop with transient pool-timeout retry), and optional `CORSMiddleware`.
- **Domain Routers (`api/*.py`)**: `auth`, `customers`, `golden_customers`, `identity_reviews`, `decisions`, `campaigns`, `campaign_nudge`, `forecasts`, `model_predictions`, `monitoring`, `governance`, `audit_router`, `jobs`.
- **Business & Analytics Services (`services/`)**: Ingestion (`services/data/ingestion/`), Identity Resolution & Customer 360 (`services/data/`), NBA EV Engine & Policy (`services/decision/nba/`, `services/decision/policy/`), Campaign Simulator (`services/decision/campaign/`), Revenue Forecasting (`services/decision/forecasting/source_baseline.py`).
- **Persistent Worker (`worker/`)**: Polls `BatchJob` queue for campaign simulation and prediction artifact imports; requires a persistent container/VM runtime (not Vercel Serverless).

## 3. Frontend Architecture (`web/src/`)
- **Design System**: Official V-TEKI tokens in `web/src/styles/tokens.css` (`Inter`, `Bodoni Moda`, Navy `#051c2c`, Electric Blue `#2251ff`, Teal `#0e7c86`).
- **API Client (`web/src/api.ts`)**: Typed `ApiErrorKind` classification (`client_timeout`, `server_timeout`, `cancelled`, `db_unavailable`, `network`, `auth`, `permission`, `server_error`), in-flight `GET` deduplication, 1x `Retry-After`-aware retry for idempotent `GET` HTTP 503, and 25s/45s `AbortController` timeouts.
- **Resilient Dashboard Loading (`web/src/App.tsx`)**: Loads workspace sections in 3 bounded waves (max 2–3 concurrent requests per wave) with independent per-section state and targeted `Coba Lagi <Section>` recovery.
- **Dedicated Components**: `SourceRevenueForecast.tsx` (KPI strip + SVG Area/Line Trend + Bar Breakdown + Backtest MAE), `GoldenSnapshotsPanel.tsx`, `GovernancePage.tsx`.
