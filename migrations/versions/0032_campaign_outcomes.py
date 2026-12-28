"""Recorded campaign outcomes (FR-ATR-001).

Creates msr.campaign_outcomes: real conversions observed after a launch, stored
once per outcome_id. The API runtime role gets SELECT/INSERT only (see
scripts/runtime_roles.sql); no UPDATE or DELETE.
"""

import sqlalchemy as sa
from alembic import op

revision = "0032_campaign_outcomes"
down_revision = "0031_forecast_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Migration 0032 requires PostgreSQL.")
    op.create_table(
        "campaign_outcomes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("outcome_id", sa.String(128), nullable=False),
        sa.Column(
            "campaign_id",
            sa.Integer(),
            sa.ForeignKey("act.campaigns.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("customer_ref", sa.String(36), nullable=False),
        sa.Column("conversion_type", sa.String(32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("gross_revenue", sa.Float(), nullable=False),
        sa.Column("refund_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("outcome_id", name="uq_campaign_outcome_id"),
        schema="msr",
    )
    op.create_index(
        "ix_msr_campaign_outcomes_campaign_id",
        "campaign_outcomes",
        ["campaign_id"],
        schema="msr",
    )
    op.create_index(
        "ix_msr_campaign_outcomes_customer_ref",
        "campaign_outcomes",
        ["customer_ref"],
        schema="msr",
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Migration 0032 requires PostgreSQL.")
    op.drop_table("campaign_outcomes", schema="msr")
