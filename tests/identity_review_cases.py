"""Kasus review identitas yang sah, diturunkan dari output generator (Item #5).

Tidak ada pasangan buatan tangan: kasus REVIEW berasal dari `generator.generate.run`
lalu resolver baseline (`resolve_csv`), kemudian ditulis ke `identity.review_queue`
lewat `PersistentIdentityRegistry.apply_resolution_batch` (jalur produksi yang sama).
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import Any

from generator.generate import run as generate_run
from services.data.identity.resolver import resolve_csv

REVIEW = "REVIEW"


def generate_and_resolve(
    work_dir: Path, *, seed: int, customers: int
) -> dict[str, Any]:
    """Generate sumber sintetis deterministik lalu resolve CRM-nya. `work_dir` harus baru."""
    if work_dir.exists() and any(work_dir.iterdir()):
        raise ValueError("work_dir must be a new empty directory")
    inbound = work_dir / "inbound"
    generate_run(
        argparse.Namespace(
            seed=seed,
            customers=customers,
            as_of_date=date(2026, 9, 6),
            output_dir=inbound,
            ground_truth_dir=work_dir / "ground_truth",
        )
    )
    return resolve_csv(inbound / "crm_customers.csv")


def select_review_cases(resolution: dict[str, Any]) -> list[dict[str, Any]]:
    """Pasangan REVIEW yang kedua sisinya punya pemetaan Golden dari resolver."""
    mapped = {row["source_customer_id"] for row in resolution["mapping"]}
    cases = []
    for decision in resolution["decisions"]:
        if decision["decision"] != REVIEW:
            continue
        if (
            decision["left_source_id"] not in mapped
            or decision["right_source_id"] not in mapped
        ):
            continue
        cases.append(dict(decision))
    return cases


def materialize_review_cases(
    session,
    *,
    batch_id: str,
    version_tag: str,
    resolution: dict[str, Any],
) -> dict[str, int]:
    """Terapkan resolusi ke registry; baris REVIEW menjadi antrean review (idempoten)."""
    from api.models import ReviewQueueItem
    from services.data.identity.registry import PersistentIdentityRegistry

    cases = select_review_cases(resolution)
    PersistentIdentityRegistry(session).apply_resolution_batch(
        batch_id=batch_id, version_tag=version_tag, resolution_result=resolution
    )
    queued = (
        session.query(ReviewQueueItem)
        .filter(
            ReviewQueueItem.source_batch_id == batch_id,
            ReviewQueueItem.registry_version == version_tag,
        )
        .count()
    )
    return {"review_candidates": len(cases), "queue_rows": queued}
