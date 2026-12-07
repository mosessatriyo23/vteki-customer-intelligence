"""Seed run model SINTETIS yang disetujui sah untuk demo capstone (CR-DEMO-01).

Dasar otorisasi: docs/christ_business/reference/CR_DEMO_01_K04_SERVING.md.

Yang dilakukan skrip ini (hanya bila gerbang demo sintetis aktif):
  1. Membuat akun demo bila belum ada: analyst.demo100 (pengaju & pembuat model)
     dan admin.demo100 (peninjau & pemberi izin pakai). Kata sandi hanya dari
     environment variable; tidak pernah ditulis ke kode atau log.
  2. Mengimpor artefak churn sintetis lewat jalur impor asli
     (validate_prediction_import + persist_prediction_import). Baris tetap
     berstatus SCHEMA_PARTIAL apa adanya; pengecualian CR-DEMO-01 dilakukan oleh
     loader saat evaluasi, bukan dengan mengubah data.
  3. Menerapkan review independen (reviewed_by = admin, bukan pengaju) dan izin
     pakai (usage_approved = True, model_author = analyst), dengan pemeriksaan
     Separation of Duties yang sama dengan endpoint API.
  4. Mempromosikan identitas Golden demo dari PROVISIONAL ke APPROVED (Opsi A,
     disetujui bisnis & governance). Hanya Golden yang terpetakan pasti ke pelanggan
     aplikasi non-demo; REVIEW_REQUIRED dan REJECTED tidak pernah disentuh. Setiap
     perubahan dicatat di audit (identity.demo_golden_approved, CR-DEMO-01).

Skrip TIDAK pernah membuat pelanggan. Hanya Golden Customer yang sudah APPROVED dan
terpetakan pasti ke pelanggan aplikasi yang dipakai. Tanpa itu, skrip berhenti.

Cara menjalankan (dari root repo):
    export DATABASE_URL=... JWT_SECRET=... VTEKI_ALLOW_SYNTHETIC_DEMO=true
    export DEMO100_ANALYST_PASSWORD=... DEMO100_ADMIN_PASSWORD=...   # hanya saat membuat akun
    python scripts/seed_demo_approved_model.py --limit 3
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

ANALYST_EMAIL_ENV = "DEMO100_ANALYST_EMAIL"
ANALYST_PASSWORD_ENV = "DEMO100_ANALYST_PASSWORD"
ADMIN_EMAIL_ENV = "DEMO100_ADMIN_EMAIL"
ADMIN_PASSWORD_ENV = "DEMO100_ADMIN_PASSWORD"
DEFAULT_ANALYST_EMAIL = "analyst.demo100@example.com"
DEFAULT_ADMIN_EMAIL = "admin.demo100@example.com"
MIN_PASSWORD_LENGTH = 12

PRODUCER_VERSION = "SINTETIS-cr-demo-01-producer"
MODEL_VERSION = "SINTETIS-churn-cr-demo-01"
FEATURE_SET_VERSION = "SINTETIS-features-cr-demo-01"
LABEL_VERSION = "SINTETIS-labels-cr-demo-01"
PREDICTION_TYPE = "CHURN"
REVIEW_NOTE = (
    "CR-DEMO-01: peninjauan independen untuk demo capstone; " "bukan review model riil."
)
USAGE_NOTE = "CR-DEMO-01: izin pakai untuk data sintetis demo, bukan produksi."

# Tiga profil sintetis agar keputusan NBA bervariasi (bukan angka tetap untuk semua).
PROFILES: tuple[dict[str, Any], ...] = (
    {
        "score": 0.72,
        "propensity_purchase": 0.50,
        "propensity_renew": 0.40,
        "clv_amount": 3_200_000.0,
        "clv_tier": "GOLD",
        "lifecycle_stage": "AT_RISK",
        "reason_codes": ["PURCHASE_RECENCY_90D", "VISIT_FREQUENCY_DROP"],
    },
    {
        "score": 0.88,
        "propensity_purchase": 0.45,
        "propensity_renew": 0.30,
        "clv_amount": 1_500_000.0,
        "clv_tier": "PLATINUM",
        "lifecycle_stage": "AT_RISK",
        "reason_codes": ["PURCHASE_RECENCY_90D", "COMPLAINT_SIGNAL"],
    },
    {
        "score": 0.20,
        "propensity_purchase": 0.72,
        "propensity_renew": 0.66,
        "clv_amount": 800_000.0,
        "clv_tier": "SILVER",
        "lifecycle_stage": "ACTIVE",
        "reason_codes": ["PURCHASE_FREQUENCY_90D", "MEMBERSHIP_ACTIVE"],
    },
)


class SeedRefused(RuntimeError):
    """Kondisi yang membuat seed tidak boleh dijalankan (gerbang, data, atau SoD)."""


def band_for(score: float) -> str:
    """Pemotong band churn resmi (contracts/K-04): LOW<0.30, MEDIUM<0.60, HIGH<0.80, VERY_HIGH>=0.80."""
    if score < 0.30:
        return "LOW"
    if score < 0.60:
        return "MEDIUM"
    if score < 0.80:
        return "HIGH"
    return "VERY_HIGH"


def _ensure_user(
    session: Session,
    *,
    email: str,
    password_env: str,
    role_name: str,
    env: Mapping[str, str],
    created: list[str],
) -> Any:
    from api.models import Role, User
    from api.security import hash_password

    user = session.scalar(select(User).where(User.email == email))
    if user is not None:
        return user
    password = env.get(password_env, "")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SeedRefused(
            f"Akun {email} belum ada; set {password_env} dengan minimal "
            f"{MIN_PASSWORD_LENGTH} karakter untuk membuatnya."
        )
    role = session.scalar(select(Role).where(Role.name == role_name))
    if role is None:
        raise SeedRefused("Role belum ada; jalankan migrasi database terlebih dahulu.")
    user = User(email=email, password_hash=hash_password(password), roles=[role])
    session.add(user)
    session.flush()
    created.append(email)
    return user


def _golden_targets(session: Session, limit: int) -> list[str]:
    from api.decision_inputs import load_approved_customer_golden_refs
    from api.models import Customer

    customers = (
        session.query(Customer)
        .filter(Customer.is_demo.is_(False), Customer.golden_customer_id.is_not(None))
        .order_by(Customer.id.asc())
        .all()
    )
    mapping = load_approved_customer_golden_refs(session, customers)
    refs = sorted(set(mapping.values()))
    return refs[:limit]


def _build_artifact(
    golden_ids: Sequence[str], now: datetime
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from api.synthetic_feed import SIMULATED_LABEL

    cutoff = (now - timedelta(days=1)).replace(microsecond=0)
    prediction_date = cutoff.astimezone(timezone(timedelta(hours=7))).date().isoformat()
    records: list[dict[str, Any]] = []
    for index, golden_id in enumerate(golden_ids):
        profile = PROFILES[index % len(PROFILES)]
        score = profile["score"]
        records.append(
            {
                "customer_id": golden_id,
                "cutoff_at": cutoff.isoformat(),
                "prediction_date": prediction_date,
                "model_version": MODEL_VERSION,
                "feature_set_version": FEATURE_SET_VERSION,
                "label_version": LABEL_VERSION,
                "prediction_type": PREDICTION_TYPE,
                "producer_version": PRODUCER_VERSION,
                "horizon_days": 90,
                "score": score,
                "band": band_for(score),
                "propensity_purchase": profile["propensity_purchase"],
                "propensity_renew": profile["propensity_renew"],
                "clv_amount": profile["clv_amount"],
                "clv_tier": profile["clv_tier"],
                "lifecycle_stage": profile["lifecycle_stage"],
                "reason_codes": list(profile["reason_codes"]),
                # Producer status jujur: belum ada prediction_id/masa berlaku resmi.
                "contract_status": "SCHEMA_PARTIAL",
                "serving_ready": False,
                "approved": False,
                "is_simulated": True,
                "synthetic_label": SIMULATED_LABEL,
            }
        )
    lines = [json.dumps(row, sort_keys=True, allow_nan=False) for row in records]
    records_bytes = ("\n".join(lines) + "\n").encode("utf-8")
    manifest = {
        "model_version": MODEL_VERSION,
        "feature_set_version": FEATURE_SET_VERSION,
        "label_version": LABEL_VERSION,
        "prediction_type": PREDICTION_TYPE,
        "producer_version": PRODUCER_VERSION,
        "development_only": True,
        "serving_ready": False,
        "approved": False,
        "prediction_id_produced": False,
        "rows": len(records),
        "is_simulated": True,
        "synthetic_label": SIMULATED_LABEL,
        "cr_reference": "CR-DEMO-01",
        "output_sha256": {
            "records.jsonl": hashlib.sha256(records_bytes).hexdigest(),
        },
    }
    return manifest, records


def _mapped_demo_golden_ids(session: Session) -> list[str]:
    """Golden ID milik pelanggan aplikasi non-demo yang terpetakan pasti (source ID cocok)."""
    from api.models import Customer, SourceIdentityMapping

    rows = (
        session.query(Customer.golden_customer_id)
        .join(
            SourceIdentityMapping,
            (SourceIdentityMapping.source_customer_id == Customer.customer_code)
            & (
                SourceIdentityMapping.golden_customer_id
                == Customer.golden_customer_id
            ),
        )
        .filter(Customer.is_demo.is_(False), Customer.golden_customer_id.is_not(None))
        .distinct()
        .all()
    )
    return sorted({str(row[0]) for row in rows})


def approve_demo_golden_identities(
    session: Session,
    *,
    admin: Any,
    env: Mapping[str, str],
    when: datetime,
    correlation_id: str,
) -> list[str]:
    """Promosikan Golden PROVISIONAL yang terpetakan pasti menjadi APPROVED (Opsi A).

    Hanya berlaku di bawah gerbang demo sintetis. Status lain tidak diubah:
    REVIEW_REQUIRED berarti identitas masih perlu keputusan manusia, dan REJECTED
    tidak pernah dihidupkan kembali. Mengembalikan daftar ID yang dipromosikan.
    """
    from api.audit import record_audit_event
    from api.models import GoldenCustomer
    from api.synthetic_feed import synthetic_feed_enabled

    if not synthetic_feed_enabled(env):
        raise SeedRefused(
            "Promosi identitas ditolak: gerbang demo sintetis tidak aktif."
        )
    promoted: list[str] = []
    for golden_id in _mapped_demo_golden_ids(session):
        golden = session.get(GoldenCustomer, golden_id)
        if golden is None or golden.status != "PROVISIONAL":
            continue
        previous = golden.status
        golden.status = "APPROVED"
        golden.updated_at = when
        record_audit_event(
            session,
            request_id=uuid.uuid4().hex,
            correlation_id=correlation_id,
            event_type="identity.demo_golden_approved",
            actor_id=admin.id,
            entity_type="golden_customer",
            entity_id=golden_id,
            details={
                "cr_reference": "CR-DEMO-01",
                "previous_status": previous,
                "status": "APPROVED",
                "synthetic": True,
            },
        )
        promoted.append(golden_id)
    session.flush()
    return promoted


def seed(
    session: Session,
    *,
    limit: int,
    env: Mapping[str, str],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Jalankan seed di dalam sesi (caller yang commit). Mengembalikan ringkasan."""
    from api.audit import record_audit_event
    from api.model_predictions import persist_prediction_import
    from api.models import User
    from api.synthetic_feed import synthetic_feed_enabled
    from services.data.models.prediction_review import validate_prediction_import

    if not synthetic_feed_enabled(env):
        raise SeedRefused(
            "Seed ditolak: gerbang demo sintetis tidak aktif. Set "
            "VTEKI_ALLOW_SYNTHETIC_DEMO=true pada lingkungan non-produksi."
        )
    if limit < 1:
        raise SeedRefused("--limit harus minimal 1.")

    when = now or datetime.now(timezone.utc)
    created_users: list[str] = []
    analyst = _ensure_user(
        session,
        email=(env.get(ANALYST_EMAIL_ENV) or DEFAULT_ANALYST_EMAIL).strip().lower(),
        password_env=ANALYST_PASSWORD_ENV,
        role_name="analyst",
        env=env,
        created=created_users,
    )
    admin = _ensure_user(
        session,
        email=(env.get(ADMIN_EMAIL_ENV) or DEFAULT_ADMIN_EMAIL).strip().lower(),
        password_env=ADMIN_PASSWORD_ENV,
        role_name="admin",
        env=env,
        created=created_users,
    )
    if analyst.id == admin.id:
        raise SeedRefused("Pengaju dan peninjau harus akun berbeda (SoD).")

    promoted = approve_demo_golden_identities(
        session,
        admin=admin,
        env=env,
        when=when,
        correlation_id=f"seed-cr-demo-01-identity-{uuid.uuid4().hex[:12]}",
    )
    golden_ids = _golden_targets(session, limit)
    if not golden_ids:
        raise SeedRefused(
            "Tidak ada Golden Customer APPROVED yang terpetakan pasti ke pelanggan "
            "aplikasi. Seed tidak membuat pelanggan maupun skor kosong."
        )

    manifest, records = _build_artifact(golden_ids, when)
    candidate = validate_prediction_import(manifest, records)
    correlation_id = f"seed-cr-demo-01-{uuid.uuid4().hex[:12]}"
    run, created = persist_prediction_import(
        session,
        candidate,
        manifest,
        actor_id=analyst.id,
        correlation_id=correlation_id,
        request_id=uuid.uuid4().hex,
        audit_details={"cr_reference": "CR-DEMO-01", "seed": True},
    )
    session.flush()

    if run.review_status == "pending_review":
        if run.submitted_by == admin.id:
            raise SeedRefused("Peninjau tidak boleh pengaju run (SoD).")
        run.review_status = "reviewed"
        run.reviewed_by = admin.id
        run.reviewed_at = when
        run.review_note = REVIEW_NOTE
        record_audit_event(
            session,
            request_id=uuid.uuid4().hex,
            correlation_id=correlation_id,
            event_type="model.prediction_run.reviewed",
            actor_id=admin.id,
            entity_type="model_prediction_run",
            entity_id=run.id,
            details={
                "cr_reference": "CR-DEMO-01",
                "submitted_by": run.submitted_by,
                "review_status": run.review_status,
                "serving_ready": False,
            },
        )

    usage_state = "ALREADY_APPROVED"
    if run.usage_approved is not True:
        if run.review_status != "reviewed" or run.reviewed_by in (
            run.submitted_by,
            analyst.id,
        ):
            raise SeedRefused("Izin pakai ditolak: review independen belum sah (SoD).")
        if session.get(User, analyst.id) is None:
            raise SeedRefused("Akun pembuat model tidak ditemukan.")
        run.model_author = analyst.id
        run.usage_approved = True
        run.usage_decided_by = admin.id
        run.usage_decided_at = when
        run.usage_note = USAGE_NOTE
        record_audit_event(
            session,
            request_id=uuid.uuid4().hex,
            correlation_id=correlation_id,
            event_type="model.prediction_run.usage_approved",
            actor_id=admin.id,
            entity_type="model_prediction_run",
            entity_id=run.id,
            details={
                "cr_reference": "CR-DEMO-01",
                "approved": True,
                "model_author": run.model_author,
                "review_status": run.review_status,
                "readiness_scope": "NOT_EVALUATED_PER_CUSTOMER",
            },
        )
        usage_state = "APPROVED_NOW"

    return {
        "run_id": run.id,
        "import_state": "CREATED" if created else "EXISTING_RUN",
        "usage_state": usage_state,
        "review_status": run.review_status,
        "usage_approved": run.usage_approved,
        "submitted_by": run.submitted_by,
        "reviewed_by": run.reviewed_by,
        "model_author": run.model_author,
        "golden_customers": golden_ids,
        "golden_identities_approved": promoted,
        "records": len(records),
        "created_users": created_users,
        "contract_status_stored": "SCHEMA_PARTIAL",
        "cr_reference": "CR-DEMO-01",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, default=3, help="Jumlah Golden customer")
    args = parser.parse_args(argv)
    try:
        from api.database import SessionLocal

        with SessionLocal.begin() as session:
            summary = seed(session, limit=args.limit, env=os.environ)
    except SeedRefused as error:
        print(f"DITOLAK: {error}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
