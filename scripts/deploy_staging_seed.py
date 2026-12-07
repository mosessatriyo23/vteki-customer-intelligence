"""Deployment PostgreSQL untuk staging demo V-TEKI: migrasi, akun demo, run model SoD, NBA.

Skrip ini FAIL-CLOSED. Setiap langkah yang tidak memenuhi prasyarat berhenti dengan
alasan yang jelas, dan seluruh perubahan database dibatalkan (satu transaksi).

Prasyarat (semua dari environment variable; TIDAK ADA kredensial di dalam kode):
  DATABASE_URL / MIGRATION_DATABASE_URL  PostgreSQL target (bukan SQLite)
  VTEKI_ALLOW_SYNTHETIC_DEMO=true        gerbang demo sintetis (ditolak di produksi)
  DEMO100_ADMIN_PASSWORD                 >= 12 karakter, bukan placeholder
  DEMO100_ANALYST_PASSWORD               >= 12 karakter, bukan placeholder
  DEMO100_OPERATOR_PASSWORD              >= 12 karakter, bukan placeholder
  DEMO100_CAMPAIGN_PASSWORD              >= 12 karakter, bukan placeholder

Langkah:
  a) alembic upgrade head (kecuali --skip-migrate)
  b) 4 akun demo: admin, analyst, operator, campaign_manager (dibuat bila belum ada)
  c) 1 run model SoD: analyst mengajukan, admin meninjau dan memberi izin pakai
  c2) identitas Golden demo PROVISIONAL yang terpetakan pasti dipromosikan ke
     APPROVED (Opsi A, CR-DEMO-01; tercatat di audit).
  d) evaluasi NBA (run_nba_evaluation) untuk pelanggan aplikasi yang terpetakan ke
     Golden APPROVED; hasil disimpan sebagai keputusan K-07 sintetis.

Kode keluar: 0 sukses penuh, 2 prasyarat gagal (tidak ada perubahan), 3 sebagian
(akun/model tersimpan tetapi keputusan NBA belum bisa dibuat; lihat pesan).

Contoh (dari root repo):
    python scripts/deploy_staging_seed.py --dry-run
    python scripts/deploy_staging_seed.py
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

MIN_PASSWORD_LENGTH = 12
PLACEHOLDER_MARKERS = ("replace", "change", "example", "placeholder", "todo")

DEMO_ACCOUNTS: tuple[tuple[str, str, str, str], ...] = (
    ("admin", "admin.demo100@example.com", "DEMO100_ADMIN_PASSWORD", "admin"),
    ("analyst", "analyst.demo100@example.com", "DEMO100_ANALYST_PASSWORD", "analyst"),
    (
        "operator",
        "operator.demo100@example.com",
        "DEMO100_OPERATOR_PASSWORD",
        "operator",
    ),
    (
        "campaign_manager",
        "campaign.demo100@example.com",
        "DEMO100_CAMPAIGN_PASSWORD",
        "campaign_manager",
    ),
)


class DeployRefused(RuntimeError):
    """Prasyarat tidak terpenuhi; tidak ada perubahan yang disimpan."""


class DeployPartial(RuntimeError):
    """Akun dan model tersimpan, tetapi keputusan NBA belum bisa dibuat."""


def check_target_guards(env: Mapping[str, str]) -> str:
    """Tolak produksi dan dialek selain PostgreSQL. Mengembalikan URL target (tanpa kredensial)."""
    if (env.get("APP_ENV") or "").strip().lower() == "production" or (
        env.get("VERCEL_ENV") or ""
    ).strip().lower() == "production":
        raise DeployRefused(
            "Ditolak: lingkungan produksi terdeteksi (APP_ENV/VERCEL_ENV)."
        )
    if (env.get("VTEKI_ALLOW_SYNTHETIC_DEMO") or "").strip().lower() != "true":
        raise DeployRefused(
            "Ditolak: set VTEKI_ALLOW_SYNTHETIC_DEMO=true untuk staging demo."
        )
    url = env.get("MIGRATION_DATABASE_URL") or env.get("DATABASE_URL") or ""
    if not url:
        raise DeployRefused(
            "Ditolak: DATABASE_URL / MIGRATION_DATABASE_URL belum diset."
        )
    parsed = make_url(url.replace("postgres://", "postgresql://", 1))
    if not parsed.get_backend_name().startswith("postgresql"):
        raise DeployRefused("Ditolak: skrip ini hanya untuk PostgreSQL.")
    return f"{parsed.host}:{parsed.port or 5432}/{parsed.database}"


def check_passwords(env: Mapping[str, str]) -> dict[str, str]:
    """Validasi kata sandi dari env. Nilai tidak pernah dicetak."""
    problems: list[str] = []
    values: dict[str, str] = {}
    for _, _, password_env, _ in DEMO_ACCOUNTS:
        value = env.get(password_env, "")
        if len(value) < MIN_PASSWORD_LENGTH:
            problems.append(
                f"{password_env} kurang dari {MIN_PASSWORD_LENGTH} karakter"
            )
        elif any(marker in value.lower() for marker in PLACEHOLDER_MARKERS):
            problems.append(f"{password_env} berisi placeholder")
        values[password_env] = value
    if problems:
        raise DeployRefused("Kata sandi tidak valid: " + "; ".join(problems))
    return values


def run_migrations(url: str) -> None:
    """Jalankan `alembic upgrade head` dengan URL migrasi dari env (tidak dicetak)."""
    env = {**os.environ, "MIGRATION_DATABASE_URL": url}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        # stderr alembic dapat memuat URL; hanya baris pertama yang ditampilkan.
        first = (result.stderr or result.stdout).strip().splitlines()[:1]
        raise DeployRefused(
            f"Migrasi gagal (kode {result.returncode}): {first[0] if first else ''}"
        )


def _ensure_accounts(
    session: Session, env: Mapping[str, str], passwords: Mapping[str, str]
) -> list[dict[str, str]]:
    from api.models import Role, User
    from api.security import hash_password

    outcomes: list[dict[str, str]] = []
    for key, email, password_env, role_name in DEMO_ACCOUNTS:
        existing = session.scalar(select(User).where(User.email == email))
        if existing is not None:
            outcomes.append({"key": key, "email": email, "status": "exists_skipped"})
            continue
        role = session.scalar(select(Role).where(Role.name == role_name))
        if role is None:
            raise DeployRefused("Role belum ada; jalankan migrasi terlebih dahulu.")
        session.add(
            User(
                email=email,
                password_hash=hash_password(passwords[password_env]),
                roles=[role],
            )
        )
        outcomes.append({"key": key, "email": email, "status": "created"})
    session.flush()
    return outcomes


def deploy_seed(
    session: Session,
    env: Mapping[str, str],
    *,
    model_limit: int = 3,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Langkah b-d di dalam satu sesi (caller yang commit atau rollback)."""
    from api.decision_inputs import load_approved_customer_golden_refs
    from api.decisions import IdentityNotApprovedError, run_nba_evaluation
    from api.models import Customer, User
    from scripts.seed_demo_approved_model import SeedRefused, seed

    when = now or datetime.now(timezone.utc)
    passwords = check_passwords(env)
    accounts = _ensure_accounts(session, env, passwords)

    try:
        model = seed(session, limit=model_limit, env=env, now=when)
    except SeedRefused as error:
        raise DeployPartial(f"Model SoD belum dibuat: {error}") from error

    admin_user = session.scalar(
        select(User).where(User.email == "admin.demo100@example.com")
    )
    customers = (
        session.query(Customer)
        .filter(Customer.is_demo.is_(False), Customer.golden_customer_id.is_not(None))
        .order_by(Customer.id.asc())
        .all()
    )
    mapped = load_approved_customer_golden_refs(session, customers)
    targets = [c for c in customers if c.id in mapped]
    if not targets:
        raise DeployPartial(
            "Keputusan NBA belum dibuat: tidak ada pelanggan aplikasi yang terpetakan pasti ke "
            "Golden APPROVED. Daftarkan pelanggan (POST /customers, customer_code = source id "
            "yang sudah terpetakan) lalu PUT /customers/{id}/golden-identity."
        )

    decisions: list[dict[str, Any]] = []
    for customer in targets:
        try:
            row, output = run_nba_evaluation(
                session,
                customer,
                actor_id=admin_user.id,
                correlation_id=f"deploy-seed-{uuid.uuid4().hex[:12]}",
                request_id=uuid.uuid4().hex,
            )
        except IdentityNotApprovedError:
            continue
        decisions.append(
            {
                "decision_id": row.id,
                "customer_id": customer.id,
                "selected_action": output.selected_action_id,
                "score_state": output.score_lookup.state,
                "serving_ready": bool(
                    output.score_lookup.usable and not output.unavailable_sources
                ),
                "expected_value_present": row.rationale.get("expected_value")
                is not None,
                "is_simulated": output.is_simulated,
            }
        )
    ready = [d for d in decisions if d["score_state"] == "SCORE_READY"]
    summary = {
        "accounts": accounts,
        "model": {
            "run_id": model["run_id"],
            "import_state": model["import_state"],
            "usage_state": model["usage_state"],
            "submitted_by": model["submitted_by"],
            "reviewed_by": model["reviewed_by"],
            "usage_approved": model["usage_approved"],
            "golden_identities_approved": model["golden_identities_approved"],
        },
        "nba_decisions": decisions,
        "score_ready_count": len(ready),
    }
    if not ready:
        raise DeployPartial(
            "Tidak ada keputusan SCORE_READY; periksa status skor dan izin pakai."
        )
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Seed staging PostgreSQL V-TEKI (fail-closed)."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Periksa prasyarat saja, tanpa perubahan.",
    )
    parser.add_argument(
        "--skip-migrate", action="store_true", help="Lewati alembic upgrade head."
    )
    parser.add_argument("--model-limit", type=int, default=3)
    args = parser.parse_args(argv)
    env = os.environ

    try:
        target = check_target_guards(env)
        check_passwords(env)
    except DeployRefused as error:
        print(f"DITOLAK: {error}", file=sys.stderr)
        return 2
    print(f"Target: {target} (kredensial tidak ditampilkan)")
    if args.dry_run:
        print("Dry run: prasyarat terpenuhi. Tidak ada perubahan.")
        return 0

    url = env.get("MIGRATION_DATABASE_URL") or env.get("DATABASE_URL") or ""
    try:
        if not args.skip_migrate:
            run_migrations(url)
            print("Migrasi: alembic upgrade head selesai.")
        from api.database import SessionLocal

        with SessionLocal.begin() as session:
            summary = deploy_seed(session, env, model_limit=args.model_limit)
    except DeployRefused as error:
        print(f"DITOLAK: {error}", file=sys.stderr)
        return 2
    except DeployPartial as error:
        print(f"SEBAGIAN: {error}", file=sys.stderr)
        return 3
    print(json.dumps(summary, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
