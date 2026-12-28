"""Item #5: kasus REVIEW identitas diturunkan dari generator, bukan buatan tangan."""

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base
from api.models import ReviewQueueItem
from scripts.identity_review_cases import (
    generate_and_resolve,
    materialize_review_cases,
    select_review_cases,
)

SEED = 20260906
CUSTOMERS = 100


@pytest.fixture(scope="module")
def resolution(tmp_path_factory):
    return generate_and_resolve(
        tmp_path_factory.mktemp("review") / "run", seed=SEED, customers=CUSTOMERS
    )


def test_review_cases_come_from_resolver_on_generator_output(resolution):
    cases = select_review_cases(resolution)
    assert cases, "generator sample with seed 20260906 must yield REVIEW pairs"
    mapped = {row["source_customer_id"] for row in resolution["mapping"]}
    for case in cases:
        assert case["decision"] == "REVIEW"
        assert case["left_source_id"] in mapped and case["right_source_id"] in mapped


def test_generation_is_reproducible(resolution, tmp_path):
    again = generate_and_resolve(tmp_path / "again", seed=SEED, customers=CUSTOMERS)
    assert select_review_cases(again) == select_review_cases(resolution)


def test_work_dir_must_be_new(tmp_path):
    (tmp_path / "used").mkdir()
    (tmp_path / "used" / "old.txt").write_text("x")
    with pytest.raises(ValueError):
        generate_and_resolve(tmp_path / "used", seed=SEED, customers=5)


def test_select_ignores_pairs_without_golden_mapping():
    fake = {
        "mapping": [{"source_customer_id": "A", "golden_customer_id": "G1"}],
        "decisions": [
            {
                "left_source_id": "A",
                "right_source_id": "B",
                "decision": "REVIEW",
                "heuristic_score": 0.6,
                "reason": "x",
            },
            {
                "left_source_id": "A",
                "right_source_id": "A",
                "decision": "AUTO_MATCH",
                "heuristic_score": 1.0,
                "reason": "y",
            },
        ],
    }
    assert select_review_cases(fake) == []


def test_materialize_is_idempotent_and_persists_queue(resolution):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        first = materialize_review_cases(
            session,
            batch_id="gen-review-1",
            version_tag="identity-v1.1",
            resolution=resolution,
        )
        session.commit()
    with factory() as session:
        second = materialize_review_cases(
            session,
            batch_id="gen-review-1",
            version_tag="identity-v1.1",
            resolution=resolution,
        )
        session.commit()
        rows = session.scalars(select(ReviewQueueItem)).all()
    assert first["review_candidates"] == second["review_candidates"] >= 1
    assert (
        first["queue_rows"]
        == second["queue_rows"]
        == len(rows)
        == first["review_candidates"]
    )
    assert all(row.status == "PENDING" for row in rows)
    engine.dispose()
