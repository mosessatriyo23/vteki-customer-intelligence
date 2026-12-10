"""Item #3 lewat API: consent Golden fail-closed, dibatasi ke batch pemetaan."""

# ruff: noqa: F811 -- the shared `page_client` pytest fixture is injected by name.

from datetime import timedelta

from sqlalchemy import insert

from api.models import SourceIdentityMapping
from services.data.ingestion.source_tables import SOURCE_TABLES
from tests.security.test_golden_page import (
    add_identity,
    headers,
    page_client,  # noqa: F401
)

GOLDEN = "consent-golden-1"
SOURCE = "crm-consent-1"


def _seed_consent(factory, *, state="OPT_IN", expires_days=90, captured_days=5):
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    with factory.begin() as db:
        add_identity(db, GOLDEN, status="APPROVED")
        db.add(
            SourceIdentityMapping(
                source_customer_id=SOURCE,
                golden_customer_id=GOLDEN,
                registry_version="reg-1",
                source_batch_id="batch-a",
                assignment_type="NEW",
                assigned_at=now,
            )
        )
        db.execute(
            insert(SOURCE_TABLES["consent_events"]),
            [
                {
                    "source_consent_id": "consent-1",
                    "source_customer_ref": SOURCE,
                    "purpose": "MARKETING",
                    "channel_code": "EMAIL",
                    "state": state,
                    "captured_at": now - timedelta(days=captured_days),
                    "expires_at": now + timedelta(days=expires_days),
                    "capture_source": "APP",
                    "source_batch_id": "batch-a",
                    "created_at": now,
                }
            ],
        )


def test_consent_endpoint_reads_source_fail_closed_and_ignores_demo_gate(
    page_client, monkeypatch
):
    client, factory, _ = page_client
    monkeypatch.setenv("VTEKI_DEMO_SYNTHETIC_FEED", "false")  # gate closed on purpose
    _seed_consent(factory)
    body = client.get(
        f"/customers/golden/{GOLDEN}/consent", headers=headers(client)
    ).json()
    assert body["status"] == "AVAILABLE"
    assert body["fail_closed"] is True and body["read_mode"] == "source.consent_events"
    email = next(c for c in body["channels"] if c["channel_code"] == "EMAIL")
    assert email["effective_state"] == "OPT_IN"


def test_consent_endpoint_expired_opt_in_is_not_granted(page_client):
    client, factory, _ = page_client
    _seed_consent(factory, expires_days=-1)
    body = client.get(
        f"/customers/golden/{GOLDEN}/consent", headers=headers(client)
    ).json()
    email = next(c for c in body["channels"] if c["channel_code"] == "EMAIL")
    assert email["effective_state"] == "EXPIRED"


def test_consent_endpoint_without_mapping_is_no_record(page_client):
    client, factory, _ = page_client
    with factory.begin() as db:
        add_identity(db, "unmapped-golden", status="PROVISIONAL")
    body = client.get(
        "/customers/golden/unmapped-golden/consent", headers=headers(client)
    ).json()
    assert body["status"] == "NO_CONSENT_RECORD"
    assert all(c["effective_state"] == "NO_RECORD" for c in body["channels"])


def test_consent_endpoint_unknown_golden_is_404_and_role_checked(
    page_client,
):
    client, _, _ = page_client
    assert (
        client.get(
            "/customers/golden/missing/consent", headers=headers(client)
        ).status_code
        == 404
    )
    assert client.get(f"/customers/golden/{GOLDEN}/consent").status_code == 401


def test_consent_from_another_batch_is_not_shown(page_client):
    """Consent is scoped to the batch in which the source ID was mapped."""
    from datetime import datetime, timezone

    client, factory, _ = page_client
    _seed_consent(factory, state="OPT_OUT")
    now = datetime.now(timezone.utc)
    with factory.begin() as db:
        # A newer OPT_IN for the same source ref, but from an unrelated batch.
        db.execute(
            insert(SOURCE_TABLES["consent_events"]),
            [
                {
                    "source_consent_id": "consent-other-batch",
                    "source_customer_ref": SOURCE,
                    "purpose": "MARKETING",
                    "channel_code": "EMAIL",
                    "state": "OPT_IN",
                    "captured_at": now - timedelta(days=1),
                    "expires_at": now + timedelta(days=90),
                    "capture_source": "APP",
                    "source_batch_id": "batch-b",
                    "created_at": now,
                }
            ],
        )
    body = client.get(
        f"/customers/golden/{GOLDEN}/consent", headers=headers(client)
    ).json()
    email = next(c for c in body["channels"] if c["channel_code"] == "EMAIL")
    assert email["effective_state"] == "OPT_OUT"
