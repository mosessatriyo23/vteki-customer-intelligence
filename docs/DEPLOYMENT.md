# VTEKI Customer Intelligence — Deployment Architecture & Constraints

## 1. Local Docker Compose Deployment (`docker-compose.yml`)
Services defined with healthchecks:
- `db`: PostgreSQL 15 Alpine (`pg_isready` healthcheck).
- `api`: FastAPI + Uvicorn (`alembic upgrade head && uvicorn api.main:app --host 0.0.0.0 --port 8000`).
- `worker`: Persistent `python -m worker` daemon (`restart: unless-stopped`, DB + PID1 healthcheck).
- `web`: Nginx serving Vite production bundle (`web/dist`).

Required environment variables (configure via `.env`, never commit): `POSTGRES_PASSWORD`, `JWT_SECRET`, `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`.

## 2. Cloud Hosting Constraints (Vercel + Neon)
- **Web & API (`vercel.json`)**: Uses `@vercel/static-build` (frontend) and `@vercel/python` (API). Note: Vercel Hobby enforces a 10-second serverless execution limit (Pro/Fluid Compute up to 60s). Cold starts on Neon scale-to-zero can trigger HTTP 503/504 if not kept warm or configured with Fluid Compute.
- **Persistent Worker (`BLOCKED` for Production)**: Vercel Serverless **cannot** host the persistent `python -m worker` daemon. Deploy `Dockerfile.worker` to a dedicated container/VM host (e.g., Railway, Render, Fly.io, or Cloud Run) using least-privilege `vteki_worker_runtime` credentials.

## 3. Account Provisioning (Safe Official Mechanisms)
- Initial Admin (empty DB only): `python -m api.bootstrap` (`BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` ≥ 12 chars).
- Four demo role accounts (idempotent, never overwrites existing users): `python -m api.demo_accounts` (`DEMO_*_PASSWORD` ≥ 12 chars).
