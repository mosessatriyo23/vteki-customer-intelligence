"""Immutable campaign message versions (FR-NDG-003, Campaign approval of content).

Creates act.campaign_message_versions. A version's content (body, channel, action,
scope, provenance) can never change after insert; its review status may move only
from GENERATED_DRAFT to APPROVED or REJECTED. On PostgreSQL a trigger enforces this
and blocks DELETE, so the API role cannot rewrite approved text.
"""

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

revision = "0030_campaign_message_versions"
down_revision = "0029_expand_trace_customer_code"
branch_labels = None
depends_on = None

GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION act.guard_campaign_message_versions()
RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'act.campaign_message_versions is append-only';
    END IF;
    IF NEW.campaign_id IS DISTINCT FROM OLD.campaign_id
        OR NEW.version_no IS DISTINCT FROM OLD.version_no
        OR NEW.source IS DISTINCT FROM OLD.source
        OR NEW.action_id IS DISTINCT FROM OLD.action_id
        OR NEW.channel IS DISTINCT FROM OLD.channel
        OR NEW.target_customer_ref IS DISTINCT FROM OLD.target_customer_ref
        OR NEW.body IS DISTINCT FROM OLD.body
        OR NEW.variables_used IS DISTINCT FROM OLD.variables_used
        OR NEW.created_by IS DISTINCT FROM OLD.created_by
        OR NEW.created_at IS DISTINCT FROM OLD.created_at
        OR NEW.correlation_id IS DISTINCT FROM OLD.correlation_id THEN
        RAISE EXCEPTION 'campaign message version content is immutable';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status THEN
        IF OLD.status <> 'GENERATED_DRAFT'
            OR NEW.status NOT IN ('APPROVED', 'REJECTED') THEN
            RAISE EXCEPTION 'illegal review transition % -> %', OLD.status, NEW.status;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""


def _execute_raw(statement: str) -> None:
    """Run DDL verbatim.

    The plpgsql body contains `%` (RAISE format placeholders). psycopg treats
    `%` as a bind placeholder whenever parameters are passed, so online runs
    use no_parameters=True. Offline (`alembic upgrade --sql`) renders the text.
    """
    if context.is_offline_mode():
        op.execute(statement)
        return
    op.get_bind().execution_options(no_parameters=True).exec_driver_sql(statement)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Migration 0030 requires PostgreSQL.")
    op.create_table(
        "campaign_message_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "campaign_id",
            sa.Integer(),
            sa.ForeignKey("act.campaigns.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("action_id", sa.String(length=64), nullable=True),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("target_customer_ref", sa.String(length=36), nullable=True),
        sa.Column("body", sa.String(length=1000), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="GENERATED_DRAFT",
        ),
        sa.Column(
            "variables_used",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_reason", sa.String(length=1000), nullable=True),
        sa.UniqueConstraint(
            "campaign_id", "version_no", name="uq_campaign_message_version"
        ),
        schema="act",
    )
    op.create_index(
        "ix_act_campaign_message_versions_campaign_id",
        "campaign_message_versions",
        ["campaign_id"],
        schema="act",
    )
    op.create_index(
        "ix_act_campaign_message_versions_status",
        "campaign_message_versions",
        ["status"],
        schema="act",
    )
    _execute_raw(GUARD_FUNCTION)
    _execute_raw(
        "CREATE TRIGGER trg_campaign_message_versions_guard "
        "BEFORE UPDATE OR DELETE ON act.campaign_message_versions "
        "FOR EACH ROW EXECUTE FUNCTION act.guard_campaign_message_versions()"
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Migration 0030 requires PostgreSQL.")
    remaining = bind.execute(
        sa.text("SELECT COUNT(*) FROM act.campaign_message_versions")
    ).scalar()
    if remaining:
        raise RuntimeError(
            "Cannot drop act.campaign_message_versions: approved/reviewed text exists."
        )
    bind.exec_driver_sql(
        "DROP TRIGGER IF EXISTS trg_campaign_message_versions_guard "
        "ON act.campaign_message_versions"
    )
    bind.exec_driver_sql(
        "DROP FUNCTION IF EXISTS act.guard_campaign_message_versions()"
    )
    op.drop_table("campaign_message_versions", schema="act")
