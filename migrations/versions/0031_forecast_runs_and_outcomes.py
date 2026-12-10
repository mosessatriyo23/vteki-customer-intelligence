"""Forecast runs (append-only) dan outcome kampanye nyata (FR-FCT-001, FR-ATR-001).

- msr.forecast_runs: setiap forecast yang dihasilkan disimpan utuh beserta input-nya.
- msr.campaign_outcomes: konversi nyata pasca-peluncuran, dicatat sekali per outcome_id.
Tidak ada UPDATE/DELETE yang diberikan ke peran runtime API.
"""

import sqlalchemy as sa
from alembic import op

revision = "0031_forecast_runs_and_outcomes"
down_revision = "0030_campaign_message_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Migration 0031 requires PostgreSQL.")
    op.create_table(
        "forecast_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("forecast_id", sa.String(64), nullable=False),
        sa.Column("source_batch_id", sa.String(64), nullable=False),
        sa.Column("horizon_months", sa.Integer(), nullable=False),
        sa.Column("method_version", sa.String(64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        schema="msr",
    )
    op.create_index(
        "ix_msr_forecast_runs_forecast_id",
        "forecast_runs",
        ["forecast_id"],
        schema="msr",
    )
    op.create_index(
        "ix_msr_forecast_runs_source_batch_id",
        "forecast_runs",
        ["source_batch_id"],
        schema="msr",
    )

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
    op.drop_table("campaign_outcomes", schema="msr")
    op.drop_table("forecast_runs", schema="msr")
