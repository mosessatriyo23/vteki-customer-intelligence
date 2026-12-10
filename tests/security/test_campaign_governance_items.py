"""Item #1 lewat API: whitelist channel simulator dan pemisahan tugas (SoD)."""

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
from api.models import Campaign, Role, User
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


def _pending_campaign(client, headers):
    campaign_id = client.post(
        "/campaigns",
        headers=headers,
        json={
            "name": "Governance test",
            "target_segment": "Segmen Uji",
            "channel": "email_sim",
            "message_draft": "Penawaran khusus untuk Anda minggu ini.",
        },
    ).json()["id"]
    assert (
        client.post(
            f"/campaigns/{campaign_id}/request-approval", headers=headers
        ).status_code
        == 200
    )
    return campaign_id


def test_creator_cannot_approve_own_campaign_on_either_path(gov):
    client, tokens = gov
    cm = tokens["campaign_manager"]
    campaign_id = _pending_campaign(client, cm)
    assert (
        client.post(f"/campaigns/{campaign_id}/approve", headers=cm).status_code == 409
    )
    governance = client.post(
        f"/governance/campaigns/{campaign_id}/approval",
        headers=cm,
        json={"approved": True},
    )
    assert governance.status_code == 409
    approved = client.post(f"/campaigns/{campaign_id}/approve", headers=tokens["admin"])
    assert approved.status_code == 200 and approved.json()["status"] == "Approved"


def test_creator_may_reject_own_pending_campaign(gov):
    client, tokens = gov
    cm = tokens["campaign_manager"]
    campaign_id = _pending_campaign(client, cm)
    rejected = client.post(
        f"/governance/campaigns/{campaign_id}/approval",
        headers=cm,
        json={"approved": False},
    )
    assert rejected.status_code == 200 and rejected.json()["status"] == "Rejected"


@pytest.mark.parametrize("path", ["direct", "governance"])
def test_campaign_without_recorded_creator_cannot_be_approved(gov, path):
    client, tokens = gov
    campaign_id = _pending_campaign(client, tokens["campaign_manager"])
    with app.state.audit_session_factory.begin() as db:
        db.get(Campaign, campaign_id).created_by = None
    if path == "direct":
        response = client.post(
            f"/campaigns/{campaign_id}/approve", headers=tokens["admin"]
        )
    else:
        response = client.post(
            f"/governance/campaigns/{campaign_id}/approval",
            headers=tokens["admin"],
            json={"approved": True},
        )
    assert response.status_code == 409
    assert "tidak tercatat" in response.json()["detail"]
