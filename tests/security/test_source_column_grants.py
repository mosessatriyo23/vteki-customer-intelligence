"""runtime_roles.sql grants the API and worker only the source columns the loaders read."""

import re
from pathlib import Path

from api.decision_inputs import SOURCE_COLUMNS_READ
from api.golden_consent import CONSENT_C360_COLUMNS
from services.data.ingestion.source_tables import SOURCE_TABLES

SQL_PATH = Path(__file__).resolve().parents[2] / "scripts/runtime_roles.sql"
SQL = SQL_PATH.read_text(encoding="utf-8")
GRANT = re.compile(
    r"GRANT SELECT \(([^)]+)\)\s+ON source\.(\w+) TO vteki_(api|worker)_runtime;"
)
# Contact data and free-text capture metadata must never reach the runtime role.
FORBIDDEN = {
    ("crm_customers", "phone_raw"),
    ("crm_customers", "email_raw"),
    ("crm_customers", "birth_month"),
    ("crm_customers", "gender"),
    ("crm_customers", "city"),
    ("crm_customers", "member_code"),
    ("consent_events", "capture_source"),
    ("membership_events", "member_code"),
}


def _granted(role: str = "api") -> dict[str, set[str]]:
    granted: dict[str, set[str]] = {}
    for columns, table, grantee in GRANT.findall(SQL):
        if grantee != role:
            continue
        granted.setdefault(table, set()).update(columns.replace(",", " ").split())
    return granted


def test_grants_cover_every_column_the_loaders_read():
    granted = _granted()
    for table, columns in SOURCE_COLUMNS_READ.items():
        assert set(columns) <= granted.get(table, set()), table
        assert set(columns) <= set(SOURCE_TABLES[table].c.keys()), table


def test_worker_reads_exactly_the_loader_columns():
    assert _granted("worker") == {
        table: set(columns) for table, columns in SOURCE_COLUMNS_READ.items()
    }


def test_no_table_wide_or_pii_source_grants():
    assert not re.search(
        r"ON (ALL TABLES IN SCHEMA )?source\b[^;]*;", _strip_column_grants()
    )
    granted = _granted()
    for table, column in FORBIDDEN:
        assert column not in granted.get(table, set()), (table, column)
    for table, column in FORBIDDEN:
        assert column not in SOURCE_COLUMNS_READ.get(table, ())


def test_ci_privilege_check_mirrors_loader_columns():
    ci = (SQL_PATH.parents[1] / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    block = ci.split("nba_columns = {", 1)[1].split("\n              }\n", 1)[0]
    for table, columns in SOURCE_COLUMNS_READ.items():
        entry = re.search(r'"' + table + r'": \(([^)]*)\)', block)
        assert entry, table
        assert set(re.findall(r'"(\w+)"', entry[1])) == set(columns), table


def test_c360_consent_columns_are_granted_and_non_pii():
    granted = _granted().get("consent_events", set())
    assert set(CONSENT_C360_COLUMNS) <= granted
    assert set(CONSENT_C360_COLUMNS) <= set(SOURCE_TABLES["consent_events"].c.keys())
    assert ("consent_events", "capture_source") in FORBIDDEN
    assert "capture_source" not in CONSENT_C360_COLUMNS
    ci = (SQL_PATH.parents[1] / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    block = ci.split("# Customer 360 consent", 1)[1].split("):", 1)[0]
    assert set(re.findall(r'"(\w+)"', block)) == set(CONSENT_C360_COLUMNS)


def _strip_column_grants() -> str:
    sql = GRANT.sub("", SQL)
    return re.sub(
        r"GRANT USAGE ON SCHEMA source TO vteki_(api|worker)_runtime;", "", sql
    )
