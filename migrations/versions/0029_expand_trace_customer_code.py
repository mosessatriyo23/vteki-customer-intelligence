"""Widen customer_code copies to VARCHAR(64), matching core.customers (0028).

gov.decision_traces and core.identity_reviews still stored customer_code as
VARCHAR(32), so NBA evaluation failed with a truncation error for customers
whose code is a 36-character CRM UUID. Widening is metadata-only on
PostgreSQL; the downgrade refuses to shrink while longer values exist.
"""

import sqlalchemy as sa
from alembic import op

revision = "0029_expand_trace_customer_code"
down_revision = "0028_expand_customer_code"
branch_labels = None
depends_on = None

COLUMNS = (("gov", "decision_traces"), ("core", "identity_reviews"))


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        raise RuntimeError("Migration 0029 requires PostgreSQL.")
    for schema, table in COLUMNS:
        op.alter_column(
            table,
            "customer_code",
            existing_type=sa.String(length=32),
            type_=sa.String(length=64),
            existing_nullable=False,
            schema=schema,
        )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        raise RuntimeError("Migration 0029 requires PostgreSQL.")
    for schema, table in COLUMNS:
        longest = (
            op.get_bind()
            .execute(
                sa.text(
                    f"SELECT COALESCE(MAX(length(customer_code)), 0) FROM {schema}.{table}"
                )
            )
            .scalar()
        )
        if longest and longest > 32:
            raise RuntimeError(
                f"Cannot shrink {schema}.{table}.customer_code: values longer than 32 exist."
            )
        op.alter_column(
            table,
            "customer_code",
            existing_type=sa.String(length=64),
            type_=sa.String(length=32),
            existing_nullable=False,
            schema=schema,
        )
