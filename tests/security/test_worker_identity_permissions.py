"""Guard the worker's narrow identity lookup grants without connecting to a database."""

import re
from pathlib import Path


def test_worker_identity_lookup_grants_are_read_only_and_table_scoped():
    sql = (Path(__file__).resolve().parents[2] / "scripts/runtime_roles.sql").read_text(
        encoding="utf-8"
    )
    statements = [
        re.sub(r"\s+", " ", re.sub(r"--[^\n]*", "", statement)).strip()
        for statement in sql.split(";")
    ]
    worker_identity = [
        statement
        for statement in statements
        if "vteki_worker_runtime" in statement and "identity" in statement
    ]
    assert set(worker_identity) == {
        "GRANT USAGE ON SCHEMA identity TO vteki_worker_runtime",
        "GRANT SELECT ON identity.golden_customers, identity.source_identity_mapping TO vteki_worker_runtime",
    }
