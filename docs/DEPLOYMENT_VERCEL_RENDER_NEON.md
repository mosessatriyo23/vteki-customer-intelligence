# Production Deployment Guide — Vercel + Render + Neon

Arsitektur deployment production yang disiapkan:
- **Database:** Neon PostgreSQL (`sslmode=require`)
- **Backend & Worker:** Render (`render.yaml`)
- **Frontend:** Vercel (`web/`, `web/vercel.json`)

## 1. Neon PostgreSQL
1. Buat project PostgreSQL 15+ di Neon.
2. Salin connection string dengan format SQLAlchemy psycopg:
   `postgresql+psycopg://<user>:<password>@<host>/<db>?sslmode=require`
3. Catatan role: jalankan migrasi awal menggunakan owner connection string (`alembic upgrade head`), lalu opsional jalankan `scripts/runtime_roles.sql` jika ingin memisahkan role `vteki_api` dan `vteki_worker`.

## 2. Render (FastAPI API + Background Worker)
Gunakan `render.yaml` (Blueprint) atau buat service secara manual dari branch `main`:
- **Web Service (`vteki-api`):**
  - Build: `pip install -r requirements.txt`
  - Start: `alembic upgrade head && uvicorn api.main:app --host 0.0.0.0 --port $PORT`
  - Health check: `/health`
  - Env vars wajib: `DATABASE_URL`, `MIGRATION_DATABASE_URL`, `JWT_SECRET` (minimal 32 karakter acak baru), `CORS_ALLOW_ORIGINS` (URL domain Vercel, mis. `https://vteki.vercel.app`), `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`.
- **Background Worker (`vteki-worker`):**
  - Start: `python -m worker`
  - Catatan: Render tidak menyediakan tier gratis untuk Background Worker (`plan: starter` berbayar).
- **Bootstrap admin satu kali** (di Render Shell `vteki-api` setelah migrasi):
  `python -m api.bootstrap`

## 3. Vercel (React + Vite Frontend)
1. Import repo `mosessatriyo23/vteki-customer-intelligence` di Vercel.
2. Set **Root Directory** ke `web`.
3. Build Command: `npm run build` · Output Directory: `dist`.
4. Tambahkan Environment Variable:
   - `VITE_API_BASE_URL=https://<render-api-service>.onrender.com`
5. `web/vercel.json` sudah menyediakan rewrite SPA ke `/index.html`.
