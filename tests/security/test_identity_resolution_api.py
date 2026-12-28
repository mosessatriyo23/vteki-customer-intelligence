"""Item #5 lewat API: antrean review dan approval Golden (RBAC, SoD, audit)."""

import pytest
from services.data.identity.review_cases import (
    generate_and_resolve,
    materialize_review_cases,
)
from sqlalchemy import select

from api.models import AuditEvent, GoldenCustomer, ReviewQueueItem
from tests.security.test_golden_page import page_client  # noqa: F401  (fixture reuse)


@pytest.fixture
def queue(page_client, tmp_path):  # noqa: F811
    client, factory, _ = page_client
    resolution = generate_and_resolve(tmp_path / "run", seed=20260906, customers=100)
    with factory() as session:
        summary = materialize_review_cases(
            session,
            batch_id="gen-api-1",
            version_tag="identity-v1.1",
            resolution=resolution,
        )
        session.commit()
    assert summary["queue_rows"] >= 1
    return client, factory


def _auth(client, role):
    login = client.post(
        "/auth/login",
        json={"email": f"{role}@example.com", "password": "correct-horse-battery"},
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_queue_lists_pending_items_for_operator_only(queue):
    client, _ = queue
    assert (
        client.get(
            "/identity/review-queue", headers=_auth(client, "campaign_manager")
        ).status_code
        == 403
    )
    items = client.get(
        "/identity/review-queue", headers=_auth(client, "operator")
    ).json()
    assert items and all(item["status"] == "PENDING" for item in items)


def test_decision_is_recorded_once_and_audited(queue):
    client, factory = queue
    operator = _auth(client, "operator")
    item = client.get("/identity/review-queue", headers=operator).json()[0]
    decided = client.post(
        f"/identity/review-queue/{item['id']}/decision",
        headers=operator,
        json={
            "action": "REJECT_KEEP_SEPARATE",
            "rationale": "Dua orang berbeda, verifikasi manual.",
        },
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "REJECTED_KEEP_SEPARATE"
    again = client.post(
        f"/identity/review-queue/{item['id']}/decision",
        headers=operator,
        json={
            "action": "REJECT_KEEP_SEPARATE",
            "rationale": "Dicoba lagi tanpa alasan baru.",
        },
    )
    assert again.status_code == 409
    assert (
        client.post(
            "/identity/review-queue/999999/decision",
            headers=operator,
            json={"action": "REJECT_KEEP_SEPARATE", "rationale": "Tidak ada item ini."},
        ).status_code
        == 404
    )
    with factory() as db:
        events = db.scalars(
            select(AuditEvent.event_type).where(
                AuditEvent.event_type == "identity.review_decided"
            )
        ).all()
    assert events == ["identity.review_decided"]


def test_golden_approval_waits_for_pending_reviews_then_is_audited(queue):
    client, factory = queue
    operator = _auth(client, "operator")
    pending = client.get("/identity/review-queue", headers=operator).json()
    golden_id = pending[0]["left_golden_id"]
    assert golden_id, "review items must reference published Golden IDs"
    blocked = client.post(
        f"/identity/golden/{golden_id}/approve",
        headers=operator,
        json={"rationale": "Approval sebelum review selesai."},
    )
    assert blocked.status_code == 409
    with factory() as db:
        related = db.scalars(
            select(ReviewQueueItem).where(
                (ReviewQueueItem.left_golden_id == golden_id)
                | (ReviewQueueItem.right_golden_id == golden_id)
            )
        ).all()
    for item in related:
        client.post(
            f"/identity/review-queue/{item.id}/decision",
            headers=operator,
            json={
                "action": "REJECT_KEEP_SEPARATE",
                "rationale": "Diputuskan manual pada tes.",
            },
        )
    approved = client.post(
        f"/identity/golden/{golden_id}/approve",
        headers=operator,
        json={"rationale": "Semua kasus review sudah diputuskan."},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    assert (
        client.post(
            f"/identity/golden/{golden_id}/approve",
            headers=operator,
            json={"rationale": "Approval kedua harus ditolak."},
        ).status_code
        == 409
    )
    with factory() as db:
        assert db.get(GoldenCustomer, golden_id).status == "APPROVED"
        events = db.scalars(
            select(AuditEvent.event_type).where(
                AuditEvent.event_type == "identity.golden_approved"
            )
        ).all()
    assert events == ["identity.golden_approved"]


def test_invalid_decision_action_is_rejected(queue):
    client, _ = queue
    operator = _auth(client, "operator")
    item = client.get("/identity/review-queue", headers=operator).json()[0]
    response = client.post(
        f"/identity/review-queue/{item['id']}/decision",
        headers=operator,
        json={"action": "AUTO_MERGE_ALL", "rationale": "Tidak valid."},
    )
    assert response.status_code == 422
