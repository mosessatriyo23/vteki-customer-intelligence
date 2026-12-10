"""Append-only forecast runs (FR-FCT-001).

Creates msr.forecast_runs: every generated revenue forecast is stored whole,
together with its inputs. The API runtime role gets SELECT/INSERT only (see
scripts/runtime_roles.sql); no UPDATE or DELETE.
"""

import sqlalchemy as sa
from alembic import op

revision = "0031_forecast_runs"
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
        sa.Column("forecast_id", sa.String(length=64), nullable=False),
        sa.Column("source_batch_id", sa.String(length=64), nullable=False),
        sa.Column("horizon_months", sa.Integer(), nullable=False),
        sa.Column("method_version", sa.String(length=64), nullable=False),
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


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Migration 0031 requires PostgreSQL.")
    op.drop_table("forecast_runs", schema="msr")
