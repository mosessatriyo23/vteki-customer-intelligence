"""Item #1, #2, #4 lewat API: whitelist channel, SoD, dan siklus versi pesan."""

import os

os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough-for-hmac"
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import Campaign, CampaignMessageVersion, Role, User
from api.security import hash_password

PASSWORD = "correct-horse-battery"


@pytest.fixture
def gov(monkeypatch):
    monkeypatch.delenv("VTEKI_DEMO_SYNTHETIC_FEED", raising=False)
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory.begin() as db:
        for name in ("admin", "campaign_manager", "analyst"):
            db.add(
                User(
                    email=f"{name}@example.com",
                    password_hash=hash_password(PASSWORD),
                    roles=[Role(name=name)],
                )
            )

    def override_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.state.audit_session_factory = factory
    try:
        with TestClient(app) as client:
            tokens = {}
            for name in ("admin", "campaign_manager", "analyst"):
                login = client.post(
                    "/auth/login",
                    json={"email": f"{name}@example.com", "password": PASSWORD},
                )
                tokens[name] = {
                    "Authorization": f"Bearer {login.json()['access_token']}"
                }
            yield client, tokens
    finally:
        app.dependency_overrides.clear()
        del app.state.audit_session_factory
        engine.dispose()


def _campaign(client, headers, channel="email_sim"):
    response = client.post(
        "/campaigns",
        headers=headers,
        json={
            "name": "Governance test",
            "target_segment": "Segmen Uji",
            "channel": channel,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _version(
    client, headers, campaign_id, body="Penawaran khusus untuk Anda minggu ini."
):
    return client.post(
        f"/campaigns/{campaign_id}/message-versions",
        headers=headers,
        json={"body": body},
    )


@pytest.mark.parametrize("channel", ["email", "whatsapp_sim", "Email", "push"])
def test_channel_must_be_simulator_whitelist(gov, channel):
    client, tokens = gov
    response = client.post(
        "/campaigns",
        headers=tokens["campaign_manager"],
        json={
            "name": "Bad channel",
            "target_segment": "Segmen Uji",
            "channel": channel,
        },
    )
    assert response.status_code == 422


@pytest.mark.parametrize("channel", ["email_sim", "push_sim", "sms_sim"])
def test_simulator_channels_are_accepted(gov, channel):
    client, tokens = gov
    _campaign(client, tokens["campaign_manager"], channel=channel)


def test_free_text_message_draft_is_refused_at_creation(gov):
    client, tokens = gov
    response = client.post(
        "/campaigns",
        headers=tokens["campaign_manager"],
        json={
            "name": "Free text",
            "target_segment": "Segmen Uji",
            "channel": "email_sim",
            "message_draft": "Tulis bebas",
        },
    )
    assert response.status_code == 422


def test_creator_cannot_approve_own_campaign_or_its_version(gov):
    client, tokens = gov
    cm = tokens["campaign_manager"]
    campaign_id = _campaign(client, cm)
    version_id = _version(client, cm, campaign_id).json()["id"]
    assert (
        client.post(
            f"/campaigns/{campaign_id}/message-versions/{version_id}/approve",
            headers=cm,
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/campaigns/{campaign_id}/message-versions/{version_id}/approve",
            headers=tokens["admin"],
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/campaigns/{campaign_id}/request-approval", headers=cm
        ).status_code
        == 200
    )
    # Item #1, both approval paths: creator cannot approve.
    assert (
        client.post(f"/campaigns/{campaign_id}/approve", headers=cm).status_code == 409
    )
    governance = client.post(
        f"/governance/campaigns/{campaign_id}/approval",
        headers=cm,
        json={"approved": True},
    )
    assert governance.status_code == 409
    # A different approver can.
    approved = client.post(f"/campaigns/{campaign_id}/approve", headers=tokens["admin"])
    assert approved.status_code == 200 and approved.json()["status"] == "Approved"


def test_creator_may_reject_own_pending_campaign(gov):
    client, tokens = gov
    cm = tokens["campaign_manager"]
    campaign_id = _campaign(client, cm)
    version_id = _version(client, cm, campaign_id).json()["id"]
    client.post(
        f"/campaigns/{campaign_id}/message-versions/{version_id}/approve",
        headers=tokens["admin"],
    )
    client.post(f"/campaigns/{campaign_id}/request-approval", headers=cm)
    rejected = client.post(
        f"/governance/campaigns/{campaign_id}/approval",
        headers=cm,
        json={"approved": False},
    )
    assert rejected.status_code == 200 and rejected.json()["status"] == "Rejected"


def test_version_review_rules(gov):
    client, tokens = gov
    cm, admin = tokens["campaign_manager"], tokens["admin"]
    campaign_id = _campaign(client, cm)
    first = _version(client, cm, campaign_id).json()
    assert first["status"] == "GENERATED_DRAFT" and first["version_no"] == 1
    # Forbidden content and placeholders never create a row.
    claim = _version(
        client,
        cm,
        campaign_id,
        body="Produk ini terbukti secara klinis dapat menyembuhkan semua penyakit.",
    )
    assert claim.status_code == 422
    assert claim.json()["detail"]["reason"] == "MESSAGE_BLOCKED_BY_GUARDRAIL"
    braces = _version(
        client, cm, campaign_id, body="Halo {first_name}, selamat datang kembali."
    )
    assert braces.status_code == 422
    # Reject needs a reason; edit creates version n+1 and keeps n intact.
    assert (
        client.post(
            f"/campaigns/{campaign_id}/message-versions/{first['id']}/reject",
            headers=admin,
            json={"reason": "x"},
        ).status_code
        == 422
    )
    rejected = client.post(
        f"/campaigns/{campaign_id}/message-versions/{first['id']}/reject",
        headers=admin,
        json={"reason": "Perlu bahasa yang lebih ramah."},
    )
    assert rejected.status_code == 200 and rejected.json()["status"] == "REJECTED"
    edited = client.post(
        f"/campaigns/{campaign_id}/message-versions/{first['id']}/edit",
        headers=cm,
        json={"body": "Penawaran yang lebih ramah untuk Anda."},
    )
    assert edited.status_code == 201
    assert (
        edited.json()["version_no"] == 2
        and edited.json()["status"] == "GENERATED_DRAFT"
    )
    listing = client.get(
        f"/campaigns/{campaign_id}/message-versions", headers=admin
    ).json()
    assert [v["version_no"] for v in listing] == [2, 1]
    assert listing[1]["status"] == "REJECTED"  # old version untouched
    # Only the newest version can be approved.
    assert (
        client.post(
            f"/campaigns/{campaign_id}/message-versions/{first['id']}/approve",
            headers=admin,
        ).status_code
        == 409
    )


def test_editing_pending_campaign_is_blocked_and_launch_needs_approved_version(gov):
    client, tokens = gov
    cm, admin = tokens["campaign_manager"], tokens["admin"]
    campaign_id = _campaign(client, cm)
    version_id = _version(client, cm, campaign_id).json()["id"]
    assert (
        client.post(f"/campaigns/{campaign_id}/launch", headers=admin).status_code
        == 409
    )
    client.post(
        f"/campaigns/{campaign_id}/message-versions/{version_id}/approve", headers=admin
    )
    client.post(f"/campaigns/{campaign_id}/request-approval", headers=cm)
    blocked_edit = client.post(
        f"/campaigns/{campaign_id}/message-versions/{version_id}/edit",
        headers=cm,
        json={"body": "Perubahan setelah diajukan."},
    )
    assert blocked_edit.status_code == 409
    client.post(f"/campaigns/{campaign_id}/approve", headers=admin)
    launched = client.post(f"/campaigns/{campaign_id}/launch", headers=cm)
    assert launched.status_code == 200 and launched.json()["status"] == "Active"


def test_launch_refused_when_latest_version_not_approved(gov):
    client, tokens = gov
    cm, admin = tokens["campaign_manager"], tokens["admin"]
    campaign_id = _campaign(client, cm)
    approved_v1 = _version(client, cm, campaign_id).json()["id"]
    client.post(
        f"/campaigns/{campaign_id}/message-versions/{approved_v1}/approve",
        headers=admin,
    )
    _version(client, cm, campaign_id, body="Versi kedua belum disetujui.")
    assert (
        client.post(
            f"/campaigns/{campaign_id}/request-approval", headers=cm
        ).status_code
        == 409
    )


@pytest.mark.parametrize("path", ["direct", "governance"])
def test_campaign_without_recorded_creator_cannot_be_approved(gov, path):
    """SoD is fail-closed: an unknown creator cannot be proven to differ from the approver."""
    client, tokens = gov
    cm, admin = tokens["campaign_manager"], tokens["admin"]
    campaign_id = _campaign(client, cm)
    version_id = _version(client, cm, campaign_id).json()["id"]
    client.post(
        f"/campaigns/{campaign_id}/message-versions/{version_id}/approve", headers=admin
    )
    assert (
        client.post(
            f"/campaigns/{campaign_id}/request-approval", headers=cm
        ).status_code
        == 200
    )
    with app.state.audit_session_factory.begin() as db:
        db.get(Campaign, campaign_id).created_by = None
    if path == "direct":
        response = client.post(f"/campaigns/{campaign_id}/approve", headers=admin)
    else:
        response = client.post(
            f"/governance/campaigns/{campaign_id}/approval",
            headers=admin,
            json={"approved": True},
        )
    assert response.status_code == 409
    assert "tidak tercatat" in response.json()["detail"]


def test_message_version_without_recorded_creator_cannot_be_approved(gov):
    client, tokens = gov
    cm, admin = tokens["campaign_manager"], tokens["admin"]
    campaign_id = _campaign(client, cm)
    version_id = _version(client, cm, campaign_id).json()["id"]
    with app.state.audit_session_factory.begin() as db:
        db.get(CampaignMessageVersion, version_id).created_by = None
    response = client.post(
        f"/campaigns/{campaign_id}/message-versions/{version_id}/approve", headers=admin
    )
    assert response.status_code == 409
    assert "tidak tercatat" in response.json()["detail"]
