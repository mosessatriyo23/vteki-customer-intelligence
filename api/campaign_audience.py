"""Pratinjau audiens campaign dari segmen + skor yang sudah disetujui (FRD FR-CMP-002).

Read-only. Tidak menulis snapshot, tidak mengirim apa pun. Setiap Golden customer
dievaluasi dengan urutan pemeriksaan TETAP; pelanggan dikeluarkan pada pemeriksaan
pertama yang gagal, sehingga:

    raw_count - sum(removed_counts_by_reason) == final_count

Skor hanya dibaca lewat `api.customer_prediction.latest_prediction`, sehingga aturan
"run reviewed + usage_approved + tidak kedaluwarsa" tetap satu-satunya sumber kebenaran.
Consent dan kelayakan per pelanggan diterapkan pada saat keputusan (NBA), bukan di
pratinjau ini; hal itu dinyatakan di respons.
"""

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.customer_prediction import MODEL_READ_ROLES, latest_prediction
from api.database import get_db
from api.models import GoldenCustomer, RFMLifecycleSnapshot, User
from api.security import require_roles

router = APIRouter(prefix="/campaigns", tags=["campaign audience"])

# Nilai yang dikeluarkan oleh services/data/segmentation/snapshot.py::lifecycle().
LIFECYCLE_CODES = frozenset(
    {
        "ACTIVE",
        "AT_RISK",
        "CHURNED",
        "DORMANT",
        "LOYAL",
        "NEVER_TRANSACTED",
        "NEW",
        "OCCASIONAL",
        "REACTIVATED",
        "UNCLASSIFIED",
    }
)
BAND_CODES = frozenset({"LOW", "MEDIUM", "HIGH", "VERY_HIGH"})

# Urutan pemeriksaan tetap (satu alasan per pelanggan yang dikeluarkan).
R_IDENTITY = "IDENTITY_NOT_APPROVED"
R_LIFECYCLE = "LIFECYCLE_NOT_SELECTED"
R_NO_SCORE = "NO_APPROVED_SCORE"
R_EXPIRED = "SCORE_EXPIRED"
R_BAND = "BAND_NOT_SELECTED"

ROW_LIMIT = 200


def latest_segments(db: Session) -> dict[str, RFMLifecycleSnapshot]:
    """Satu snapshot segmen terbaru per Golden customer."""
    latest: dict[str, RFMLifecycleSnapshot] = {}
    rows = (
        db.query(RFMLifecycleSnapshot)
        .order_by(
            RFMLifecycleSnapshot.golden_customer_id,
            RFMLifecycleSnapshot.cutoff_at.desc(),
            RFMLifecycleSnapshot.generated_at.desc(),
            RFMLifecycleSnapshot.id.desc(),
        )
        .all()
    )
    for row in rows:
        latest.setdefault(row.golden_customer_id, row)
    return latest


def build_audience_preview(
    db: Session,
    *,
    lifecycles: set[str],
    bands: set[str],
    limit: int,
    now: datetime | None = None,
) -> dict[str, Any]:
    moment = now or datetime.now(timezone.utc)
    segments = latest_segments(db)
    identity: dict[str, str] = {}
    if segments:
        identity = {
            row.golden_customer_id: row.status
            for row in db.query(GoldenCustomer).filter(
                GoldenCustomer.golden_customer_id.in_(list(segments))
            )
        }

    removed: dict[str, int] = {}
    included: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    raw_count = len(segments)

    for golden_id in sorted(segments):
        segment = segments[golden_id]
        reason = None
        if identity.get(golden_id) != "APPROVED":
            reason = R_IDENTITY
        elif lifecycles and segment.lifecycle not in lifecycles:
            reason = R_LIFECYCLE

        prediction: dict[str, Any] | None = None
        if reason is None:
            prediction = latest_prediction(db, golden_id, now=moment)
            status = prediction["status"]
            if status == "NOT_SCORED" and prediction.get("reason") == "EXPIRED":
                reason = R_EXPIRED
            elif status != "SCORED":
                reason = R_NO_SCORE
            elif bands and prediction.get("churn_band") not in bands:
                reason = R_BAND

        if reason is not None:
            removed[reason] = removed.get(reason, 0) + 1
            excluded.append(
                {
                    "golden_customer_id": golden_id,
                    "lifecycle": segment.lifecycle,
                    "exclusion_reason": reason,
                }
            )
            continue

        assert prediction is not None
        included.append(
            {
                "golden_customer_id": golden_id,
                "lifecycle": segment.lifecycle,
                "rfm_code": segment.rfm_code,
                "churn_band": prediction.get("churn_band"),
                "churn_score": prediction.get("churn_score"),
                "reason_codes": prediction.get("reason_codes", []),
                "reason_texts": prediction.get("reason_texts", []),
                "model_version": prediction.get("model_version"),
            }
        )

    final_count = len(included)
    assert raw_count - sum(removed.values()) == final_count

    return {
        "label": "PREVIEW_ONLY",
        "filters": {"lifecycle": sorted(lifecycles), "band": sorted(bands)},
        "raw_count": raw_count,
        "removed_counts_by_reason": dict(sorted(removed.items())),
        "final_count": final_count,
        "included": included[:limit],
        "included_truncated": final_count > limit,
        "excluded": excluded[:limit],
        "excluded_truncated": len(excluded) > limit,
        "score_policy": (
            "Hanya skor run CHURN yang sudah ditinjau dan diberi izin pakai; "
            "skor kedaluwarsa dan identitas belum disetujui dikeluarkan."
        ),
        "consent_and_eligibility": (
            "Consent, kelayakan, dan batas frekuensi diterapkan saat keputusan NBA, "
            "bukan di pratinjau ini."
        ),
    }


@router.get("/audience-preview")
def audience_preview(
    lifecycle: list[str] = Query(default=[], max_length=10),
    band: list[str] = Query(default=[], max_length=4),
    limit: int = Query(default=50, ge=1, le=ROW_LIMIT),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "analyst", "campaign_manager")),
) -> dict[str, Any]:
    # Skor per pelanggan hanya untuk peran pembaca model (sejalan dengan
    # api/customer_prediction.py). Keputusan ini dicatat di laporan sebagai butir tim.
    if not {role.name for role in actor.roles} & MODEL_READ_ROLES:
        raise HTTPException(
            status_code=403,
            detail="Pratinjau audiens berbasis skor hanya untuk peran pembaca model",
        )
    lifecycles = {value.strip().upper() for value in lifecycle if value.strip()}
    bands = {value.strip().upper() for value in band if value.strip()}
    if not lifecycles <= LIFECYCLE_CODES:
        raise HTTPException(status_code=422, detail="Nilai lifecycle tidak dikenal")
    if not bands <= BAND_CODES:
        raise HTTPException(status_code=422, detail="Nilai band tidak dikenal")
    return build_audience_preview(db, lifecycles=lifecycles, bands=bands, limit=limit)
