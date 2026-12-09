"""Materialisasi kasus review identitas dari generator ke identity.review_queue.

Contoh (DATABASE_URL di lingkungan; direktori kerja harus baru):
    python -m scripts.materialize_review_cases --work-dir /tmp/review-run-1 \
        --customers 300 --seed 20260906 --batch-id gen-review-1 --version identity-v1.1
Output: JSON berisi jumlah kandidat REVIEW dan baris antrean.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from api.database import SessionLocal
from services.data.identity.review_cases import (
    generate_and_resolve,
    materialize_review_cases,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--customers", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20260906)
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--version", default="identity-v1.1")
    args = parser.parse_args()
    if args.customers < 1:
        parser.error("--customers must be positive")
    resolution = generate_and_resolve(
        args.work_dir, seed=args.seed, customers=args.customers
    )
    with SessionLocal() as session:
        summary = materialize_review_cases(
            session,
            batch_id=args.batch_id,
            version_tag=args.version,
            resolution=resolution,
        )
        session.commit()
    print(json.dumps({"batch_id": args.batch_id, **summary}, sort_keys=True))


if __name__ == "__main__":
    main()
