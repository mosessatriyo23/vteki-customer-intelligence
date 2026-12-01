"""Concurrent imports of one manifest must serialize before the duplicate check."""

from types import SimpleNamespace
from unittest.mock import MagicMock

from api.model_predictions import persist_prediction_import


def _db(dialect: str):
    db = MagicMock()
    db.get_bind.return_value = SimpleNamespace(dialect=SimpleNamespace(name=dialect))
    existing = SimpleNamespace(id=7)
    db.query.return_value.filter.return_value.first.return_value = existing
    return db, existing


def _candidate():
    return SimpleNamespace(manifest_hash="a" * 64, records=[])


def test_postgres_takes_advisory_lock_before_duplicate_lookup():
    db, existing = _db("postgresql")
    order = []
    db.execute.side_effect = lambda *a, **k: order.append("lock")
    db.query.side_effect = lambda *a, **k: (order.append("query"), MagicMock())[1]

    try:
        persist_prediction_import(db, _candidate(), {}, actor_id=1, correlation_id="c")
    except Exception:
        pass

    assert order[:2] == ["lock", "query"]
    statement, params = db.execute.call_args.args
    assert "pg_advisory_xact_lock" in str(statement)
    assert params == {"key": "a" * 64}


def test_other_dialects_skip_the_lock_and_still_report_duplicates():
    db, existing = _db("sqlite")

    run, created = persist_prediction_import(
        db, _candidate(), {}, actor_id=1, correlation_id="c"
    )

    assert (run, created) == (existing, False)
    db.execute.assert_not_called()
