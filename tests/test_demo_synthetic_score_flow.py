"""The Jalan B demo script runs end to end against the real API (SYNTHETIC data)."""

import os

os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough-for-hmac"
os.environ["DATABASE_URL"] = "sqlite://"

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import (
    Customer,
    GoldenCustomer,
    RegistryVersion,
    Role,
    SourceIdentityMapping,
    User,
)
from api.security import hash_password
from scripts.demo_synthetic_score_flow import LABEL, run_demo


@pytest.fixture
def demo_env():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    customers = {}
    with factory.begin() as db:
        admin, analyst = Role(name="admin"), Role(name="analyst")
        db.add_all([admin, analyst])
        for name, role in (
            ("author", admin),
            ("reviewer", analyst),
            ("decider", admin),
        ):
            db.add(
                User(
                    email=f"{name}@example.com",
                    password_hash=hash_password("correct-horse-battery"),
                    roles=[role],
                )
            )
        db.add(RegistryVersion(version_tag="synthetic-v1", algorithm="exact"))
        for key in "ABC":
            golden = str(uuid4())
            code = f"SINTETIS-{key}"
            db.add(
                GoldenCustomer(
                    golden_customer_id=golden,
                    first_source_batch_id="synthetic-batch",
                    anchor_source_id=code,
                    status="APPROVED",
                )
            )
            db.flush()
            customer = Customer(
                customer_code=code,
                full_name=f"Pelanggan {code}",
                email=f"{code.lower()}@example.com",
                segment="test",
                is_demo=False,
                golden_customer_id=golden,
            )
            db.add(customer)
            db.add(
                SourceIdentityMapping(
                    source_customer_id=code,
                    golden_customer_id=golden,
                    registry_version="synthetic-v1",
                    source_batch_id="synthetic-batch",
                    assignment_type="EXACT",
                )
            )
            db.flush()
            customers[key] = {"golden_id": golden, "customer_id": customer.id}

    def override_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.state.audit_session_factory = factory
    try:
        with TestClient(app) as client:
            tokens = {}
            for name in ("author", "reviewer", "decider"):
                login = client.post(
                    "/auth/login",
                    json={
                        "email": f"{name}@example.com",
                        "password": "correct-horse-battery",
                    },
                )
                assert login.status_code == 200, login.text
                tokens[name] = login.json()["access_token"]

            def call(method, path, body, token):
                response = client.request(
                    method,
                    path,
                    json=body,
                    headers={"Authorization": f"Bearer {token}"},
                )
                return response.status_code, response.json()

            yield call, tokens, customers
    finally:
        app.dependency_overrides.clear()
        del app.state.audit_session_factory
        engine.dispose()


def test_demo_shows_three_score_states_and_revocation(demo_env):
    call, tokens, customers = demo_env
    log = run_demo(call, tokens, customers)
    by_step = {item["step"]: item for item in log}

    assert all(item["label"] == LABEL for item in log)
    assert by_step["1 impor (author)"]["http"] == 201
    assert by_step["3 review (reviewer independen)"]["http"] == 200
    assert by_step["4 izin pakai (admin)"]["http"] == 200
    assert by_step["6 cabut izin (admin)"]["http"] == 200

    def state(step):
        item = by_step[step]
        assert item["http"] == 201, item["response"]
        return item["response"]["score_state"]

    assert state("2 evaluasi A sebelum review") == "SCORE_PRESENT_NOT_APPROVED"
    assert state("5 evaluasi A setelah izin") == "SCORE_READY"
    assert state("5 evaluasi B setelah izin") == "SCORE_PRESENT_NOT_APPROVED"
    assert state("5 evaluasi C setelah izin") == "SCORE_MISSING"
    assert state("7 evaluasi A setelah dicabut") == "SCORE_PRESENT_NOT_APPROVED"
    # Consent/complaints/eligibility are not wired: no fabricated action value.
    assert by_step["5 evaluasi A setelah izin"]["response"]["expected_value"] is None
