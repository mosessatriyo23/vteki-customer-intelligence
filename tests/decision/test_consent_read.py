"""Pembacaan consent Customer 360 (fungsi murni, fail-closed)."""

from datetime import datetime, timedelta, timezone

from services.decision.policy.consent_read import evaluate_consent, unavailable_view

NOW = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)


def row(
    state,
    *,
    captured=NOW - timedelta(days=5),
    expires=NOW + timedelta(days=90),
    purpose="MARKETING",
    channel="EMAIL",
    key="c1",
):
    return {
        "source_consent_id": key,
        "purpose": purpose,
        "channel_code": channel,
        "state": state,
        "captured_at": captured,
        "expires_at": expires,
    }


def _effective(view, channel, purpose="MARKETING"):
    for item in view["channels"]:
        if item["purpose"] == purpose and item["channel_code"] == channel:
            return item
    raise AssertionError(f"missing {purpose}/{channel}")


def test_no_rows_is_no_record_everywhere_and_grants_nothing():
    view = evaluate_consent([], NOW)
    assert view["status"] == "NO_CONSENT_RECORD"
    assert all(
        c["effective_state"] == "NO_RECORD" and not c["allows_commercial_contact"]
        for c in view["channels"]
    )


def test_valid_opt_in_allows_only_its_channel():
    view = evaluate_consent([row("OPT_IN")], NOW)
    assert _effective(view, "EMAIL")["effective_state"] == "OPT_IN"
    assert _effective(view, "EMAIL")["allows_commercial_contact"] is True
    assert _effective(view, "PUSH")["effective_state"] == "NO_RECORD"


def test_expired_opt_in_blocks():
    view = evaluate_consent([row("OPT_IN", expires=NOW - timedelta(days=1))], NOW)
    assert _effective(view, "EMAIL")["effective_state"] == "EXPIRED"
    assert _effective(view, "EMAIL")["allows_commercial_contact"] is False


def test_opt_out_wins_even_when_expired_and_unknown_blocks():
    assert (
        _effective(
            evaluate_consent([row("OPT_OUT", expires=NOW - timedelta(days=9))], NOW),
            "EMAIL",
        )["effective_state"]
        == "OPT_OUT"
    )
    assert (
        _effective(evaluate_consent([row("UNKNOWN")], NOW), "EMAIL")["effective_state"]
        == "UNKNOWN"
    )


def test_latest_record_wins_and_future_records_are_ignored():
    rows = [
        row("OPT_OUT", captured=NOW - timedelta(days=10), key="old"),
        row("OPT_IN", captured=NOW - timedelta(days=1), key="new"),
        row("OPT_OUT", captured=NOW + timedelta(days=3), key="future"),
    ]
    view = evaluate_consent(rows, NOW)
    assert _effective(view, "EMAIL")["effective_state"] == "OPT_IN"
    assert view["ignored_future_records"] == 1


def test_unavailable_source_grants_nothing():
    view = unavailable_view(NOW)
    assert view["status"] == "UNAVAILABLE" and view["channels"] == []
