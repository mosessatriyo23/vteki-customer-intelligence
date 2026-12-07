"""Widen core.customers.customer_code from VARCHAR(32) to VARCHAR(64).

Widening is metadata-only on PostgreSQL and keeps the unique constraint and
index. The downgrade refuses to shrink the column while longer values exist,
so no data is truncated.
"""

import sqlalchemy as sa
from alembic import op

revision = "0028_expand_customer_code"
down_revision = "0027_prediction_usage_authorization"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        raise RuntimeError("Migration 0028 requires PostgreSQL.")
    op.alter_column(
        "customers",
        "customer_code",
        existing_type=sa.String(length=32),
        type_=sa.String(length=64),
        existing_nullable=False,
        schema="core",
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        raise RuntimeError("Migration 0028 requires PostgreSQL.")
    longest = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT COALESCE(MAX(length(customer_code)), 0) FROM core.customers"
            )
        )
        .scalar()
    )
    if longest and longest > 32:
        raise RuntimeError(
            "Cannot shrink core.customers.customer_code: values longer than 32 exist."
        )
    op.alter_column(
        "customers",
        "customer_code",
        existing_type=sa.String(length=64),
        type_=sa.String(length=32),
        existing_nullable=False,
        schema="core",
    )
