"""Offline adapters: real CSV samples, no latent/ground-truth identity data."""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from jsonschema import Draft7Validator, FormatChecker

from services.data.safety_adapters import consent_to_k10, service_cases_to_tickets
from services.decision.policy.suppression import ComplaintStatus, CustomerConsent

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 10, 1, tzinfo=timezone.utc)


def samples(name):
    with (ROOT / "fixtures/intg_v1" / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def consent(rows, mapping=None, **kwargs):
    return consent_to_k10(
        rows,
        customer_id="golden",
        verified_source_to_golden=mapping or {"source": "golden"},
        cutoff=NOW,
        global_status="OPT_IN",
        **kwargs,
    )


def event(**changes):
    return {
        **samples("consent_events.csv")[0],
        "source_customer_ref": "source",
        **changes,
    }


def test_actual_consent_sample_validates_and_roundtrips():
    rows = samples("consent_events.csv")[:8]
    mapping = {
        rows[0]["source_customer_ref"]: "golden",
        rows[4]["source_customer_ref"]: "other",
    }
    doc = consent(rows, mapping)
    schema = json.loads((ROOT / "contracts/K-10_consent_contract.json").read_text())
    Draft7Validator(schema, format_checker=FormatChecker()).validate(doc)
    result = CustomerConsent.from_k10(doc, now=NOW)
    assert result.customer_id == "golden"
    assert result.email_opt_in
    assert not result.push_opt_in
    assert not result.sms_opt_in and not result.phone_opt_in


def test_missing_and_confirmed_empty_are_distinct():
    assert consent(None) is None
    result = CustomerConsent.from_k10(consent([]), now=NOW)
    assert not result.email_opt_in and not result.push_opt_in
    assert (
        service_cases_to_tickets(
            None,
            customer_id="golden",
            verified_source_to_golden={"source": "golden"},
            cutoff=NOW,
            classification={},
        )
        is None
    )
    assert (
        service_cases_to_tickets(
            [],
            customer_id="golden",
            verified_source_to_golden={"source": "golden"},
            cutoff=NOW,
            classification={},
        )
        == []
    )


@pytest.mark.parametrize(
    "change",
    [
        {"state": "UNKNOWN"},
        {"state": "OPT_OUT"},
        {"expires_at": NOW.isoformat()},
        {"captured_at": "2026-11-01T00:00:00Z"},
    ],
)
def test_blocked_expired_or_future_consent_never_allows(change):
    assert not CustomerConsent.from_k10(
        consent([event(**change)]), now=NOW
    ).email_opt_in


def test_revocation_tie_and_reoptin_do_not_erase_denial():
    denied = event(state="OPT_OUT", source_consent_id="denied")
    for captured in [denied["captured_at"], "2026-09-01T00:00:00Z"]:
        allowed = event(source_consent_id="allowed", captured_at=captured)
        for rows in [[denied, allowed], [allowed, denied]]:
            assert not CustomerConsent.from_k10(consent(rows), now=NOW).email_opt_in


@pytest.mark.parametrize(
    "change",
    [
        {"state": "yes"},
        {"channel_code": "email"},
        {"captured_at": "2026-01-01"},
        {"expires_at": "bad"},
        {"source_customer_ref": "SOURCE"},
        {"purpose": "OTHER"},
    ],
)
def test_invalid_consent_rejected(change):
    with pytest.raises(ValueError):
        consent([event(**change)])


def test_global_unknown_and_optout_block():
    for status in ["UNKNOWN", "OPT_OUT"]:
        doc = consent_to_k10(
            [event()],
            customer_id="golden",
            verified_source_to_golden={"source": "golden"},
            cutoff=NOW,
            global_status=status,
        )
        result = CustomerConsent.from_k10(doc, now=NOW)
        assert result.global_opt_out == (status == "OPT_OUT")
        assert result.email_opt_in == (
            status == "OPT_OUT"
        )  # UNKNOWN blocks channels; OPT_OUT is the global flag


def tickets(rows, classification):
    return service_cases_to_tickets(
        rows,
        customer_id="golden",
        verified_source_to_golden={"source": "golden", "other": "other"},
        cutoff=NOW,
        classification=classification,
    )


def case(**changes):
    return {
        **samples("service_cases.csv")[0],
        "source_customer_ref": "source",
        **changes,
    }


def test_actual_case_sample_explicit_classification_and_isolation():
    row = case()
    other = case(source_customer_ref="other", source_case_id="other")
    result = tickets(
        [row, other], {("LOW", "RESOLVED"): (ComplaintStatus.RESOLVED, "LOW")}
    )
    assert len(result) == 1
    assert result[0].customer_id == "golden"
    assert result[0].status is ComplaintStatus.RESOLVED
    assert result[0].resolved_at < NOW


def test_caller_mapped_open_severe_case_suppresses_via_existing_policy():
    from services.decision.policy.suppression import check_suppression

    row = case(severity="SEVERE", status="OPEN", closed_at="", resolution_code="")
    result = tickets(
        [row], {("SEVERE", "OPEN"): (ComplaintStatus.OPEN_SEVERE, "SEVERE")}
    )
    check = check_suppression("golden", CustomerConsent("golden"), result)
    assert check.is_suppressed
    assert check.reason_code == "EXCL_OPEN_SEVERE_COMPLAINT"


def test_duplicate_case_ids_do_not_emit_conflicting_tickets():
    row = case()
    with pytest.raises(ValueError):
        tickets([row, row], {("LOW", "RESOLVED"): (ComplaintStatus.RESOLVED, "LOW")})


def test_duplicate_consent_ids_rejected():
    with pytest.raises(ValueError):
        consent([event(), event()])


def test_no_invented_severity_mapping():
    with pytest.raises(ValueError):
        tickets([case(severity="HIGH")], {})


@pytest.mark.parametrize(
    "change",
    [
        {"closed_at": "2026-11-01T00:00:00Z"},
        {"closed_at": ""},
        {"status": "OPEN"},
        {"opened_at": "2026-01-01"},
    ],
)
def test_invalid_or_historical_case_snapshot_rejected(change):
    with pytest.raises(ValueError):
        tickets(
            [case(**change)], {("LOW", "RESOLVED"): (ComplaintStatus.RESOLVED, "LOW")}
        )


def test_naive_cutoff_and_absent_target_rejected():
    for cutoff, mapping in [
        (datetime(2026, 10, 1), {"source": "golden"}),
        (NOW, {"source": "other"}),
    ]:
        with pytest.raises(ValueError):
            consent_to_k10(
                [],
                customer_id="golden",
                verified_source_to_golden=mapping,
                cutoff=cutoff,
                global_status="OPT_IN",
            )


@pytest.mark.parametrize(
    "change",
    [
        {"expires_at": "2025-01-01T00:00:00Z"},
        {"source_consent_id": ""},
        {"state": None},
    ],
)
def test_invalid_consent_chronology_and_identifiers(change):
    with pytest.raises(ValueError):
        consent([event(**change)])


@pytest.mark.parametrize(
    "classification",
    [
        {("LOW", "RESOLVED"): (ComplaintStatus.RESOLVED, "MEDIUM")},
        {("LOW", "RESOLVED"): (ComplaintStatus.OPEN_SEVERE, "SEVERE")},
    ],
)
def test_invalid_policy_classification_rejected(classification):
    with pytest.raises(ValueError):
        tickets([case()], classification)


def test_missing_case_or_source_ids_rejected():
    with pytest.raises(ValueError):
        tickets(
            [case(source_case_id="")],
            {("LOW", "RESOLVED"): (ComplaintStatus.RESOLVED, "LOW")},
        )
    with pytest.raises(ValueError):
        consent([event(source_customer_ref=None)], {"None": "golden"})


def test_case_closed_before_opening_rejected():
    with pytest.raises(ValueError):
        tickets(
            [case(closed_at="2025-01-01T00:00:00Z")],
            {("LOW", "RESOLVED"): (ComplaintStatus.RESOLVED, "LOW")},
        )


def test_identity_mapping_requires_nonempty_exact_strings():
    for mapping in [
        {"source": "golden", "": "other"},
        {"source": "golden", "other": None},
        {"source": " golden "},
    ]:
        with pytest.raises(ValueError):
            consent([], mapping)


def test_case_opened_after_cutoff_is_not_known_at_cutoff():
    row = case(opened_at="2026-11-01T00:00:00Z", closed_at="", status="OPEN")
    assert tickets([row], {}) == []
