from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.database import Base

user_roles = Table(
    "user_roles",
    Base.metadata,
    Column(
        "user_id", ForeignKey("core.users.id", ondelete="CASCADE"), primary_key=True
    ),
    Column(
        "role_id", ForeignKey("core.roles.id", ondelete="CASCADE"), primary_key=True
    ),
    schema="core",
)


class Role(Base):
    __tablename__ = "roles"
    __table_args__ = {"schema": "core"}

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    users: Mapped[list["User"]] = relationship(
        secondary=user_roles, back_populates="roles"
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        {"schema": "core"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    roles: Mapped[list[Role]] = relationship(
        secondary=user_roles, back_populates="users"
    )


class AuditEvent(Base):
    __tablename__ = "audit_event"
    __table_args__ = {"schema": "gov"}

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    correlation_id: Mapped[str] = mapped_column(String(128), index=True)
    actor_id: Mapped[int | None]
    event_type: Mapped[str] = mapped_column(String(64), default="http.request")
    entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(512))
    status_code: Mapped[int]
    client_ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(512))
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class BatchJob(Base):
    __tablename__ = "batch_jobs"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_batch_jobs_idempotency"),
        {"schema": "act"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)

    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )
    claim_token: Mapped[str | None] = mapped_column(
        String(36),
        nullable=True,
    )

    created_by: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("golden_customer_id", name="uq_customer_golden_id"),
        {"schema": "core"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(128))
    email: Mapped[str] = mapped_column(String(320))
    segment: Mapped[str] = mapped_column(String(64), index=True)
    ltv: Mapped[float | None] = mapped_column(nullable=True)
    churn_risk: Mapped[str | None] = mapped_column(
        String(16), nullable=True
    )  # Low, Medium, High
    next_best_action: Mapped[str | None] = mapped_column(String(256), nullable=True)
    source_type: Mapped[str] = mapped_column(
        String(24), default="unknown", nullable=False
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    golden_customer_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("identity.golden_customers.golden_customer_id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class Campaign(Base):
    __tablename__ = "campaigns"
    __table_args__ = (
        UniqueConstraint("nba_decision_id", name="uq_campaign_nba_decision"),
        {"schema": "act"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    target_segment: Mapped[str] = mapped_column(String(64))
    channel: Mapped[str] = mapped_column(String(32))  # email_sim, sms_sim, push_sim
    ab_test_ratio: Mapped[int] = mapped_column(Integer, default=50)
    status: Mapped[str] = mapped_column(
        String(32), default="Draft"
    )  # Draft, Active, Completed, Paused
    message_draft: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    correlation_id: Mapped[str | None] = mapped_column(
        String(128), nullable=True, index=True
    )
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    execution_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("act.batch_jobs.id", ondelete="RESTRICT"), nullable=True
    )
    nba_decision_id: Mapped[int | None] = mapped_column(
        ForeignKey("dec.nba_decisions.id", ondelete="RESTRICT"), nullable=True
    )
    target_customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("core.customers.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class CampaignMessageVersion(Base):
    """Campaign message version history (FR-NDG-003). Body and provenance are
    immutable; only the review status may move, and only from GENERATED_DRAFT."""

    __tablename__ = "campaign_message_versions"
    __table_args__ = (
        UniqueConstraint(
            "campaign_id", "version_no", name="uq_campaign_message_version"
        ),
        {"schema": "act"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(
        ForeignKey("act.campaigns.id", ondelete="RESTRICT"), index=True
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(16))  # TEMPLATE | MANUAL
    action_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    channel: Mapped[str] = mapped_column(String(32))  # email_sim, push_sim, sms_sim
    target_customer_ref: Mapped[str | None] = mapped_column(String(36), nullable=True)
    body: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(
        String(24), default="GENERATED_DRAFT", index=True
    )  # GENERATED_DRAFT, APPROVED, REJECTED
    variables_used: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    review_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)


class IdentityReview(Base):
    __tablename__ = "identity_reviews"
    __table_args__ = {"schema": "core"}

    id: Mapped[int] = mapped_column(primary_key=True)
    correlation_id: Mapped[str | None] = mapped_column(
        String(128), nullable=True, index=True
    )
    customer_code: Mapped[str] = mapped_column(String(64))
    full_name: Mapped[str] = mapped_column(String(128))
    flagged_reason: Mapped[str] = mapped_column(String(256))
    match_confidence: Mapped[float] = mapped_column()
    subject_reference: Mapped[str] = mapped_column(String(128), index=True)
    candidate_references: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column()
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    decision: Mapped[str | None] = mapped_column(String(24), nullable=True)
    reviewer_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class CustomerFeature(Base):
    __tablename__ = "customer_features"
    __table_args__ = {"schema": "feat"}

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(Integer, index=True)
    feature_name: Mapped[str] = mapped_column(String(100))
    feature_value: Mapped[dict] = mapped_column(JSON, default=dict)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class ModelDriftMetric(Base):
    __tablename__ = "model_drift_metrics"
    __table_args__ = {"schema": "ml"}

    id: Mapped[int] = mapped_column(primary_key=True)
    model_name: Mapped[str] = mapped_column(String(64), index=True)
    metric_name: Mapped[str] = mapped_column(String(100))
    metric_value: Mapped[float] = mapped_column()
    threshold: Mapped[float] = mapped_column()
    status: Mapped[str] = mapped_column(String(16), default="healthy", index=True)
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class ModelPredictionRun(Base):
    __tablename__ = "prediction_review_runs"
    __table_args__ = {"schema": "ml"}

    id: Mapped[int] = mapped_column(primary_key=True)
    model_version: Mapped[str] = mapped_column(String(128), index=True)
    feature_set_version: Mapped[str] = mapped_column(String(128))
    label_version: Mapped[str] = mapped_column(String(128))
    prediction_type: Mapped[str] = mapped_column(String(64))
    producer_version: Mapped[str] = mapped_column(String(64))
    manifest_hash: Mapped[str] = mapped_column(String(64))
    record_count: Mapped[int] = mapped_column(Integer)
    review_status: Mapped[str] = mapped_column(
        String(24), default="pending_review", index=True
    )
    manifest: Mapped[dict] = mapped_column(JSON)
    submitted_by: Mapped[int] = mapped_column(Integer)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    reviewed_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    usage_approved: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    usage_decided_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    usage_decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    usage_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_author: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ModelPredictionRecord(Base):
    __tablename__ = "prediction_review_records"
    __table_args__ = (
        UniqueConstraint(
            "run_id", "customer_id", "cutoff_at", name="uq_ml_prediction_review_key"
        ),
        {"schema": "ml"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("ml.prediction_review_runs.id", ondelete="RESTRICT"), index=True
    )
    customer_id: Mapped[str] = mapped_column(String(64), index=True)
    cutoff_at: Mapped[str] = mapped_column(String(64))
    prediction_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    band: Mapped[str | None] = mapped_column(String(32), nullable=True)
    contract_status: Mapped[str] = mapped_column(String(32))
    reason_codes: Mapped[list] = mapped_column(JSON)
    record_fingerprint: Mapped[str] = mapped_column(String(64))
    source_record: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class NBADecision(Base):
    __tablename__ = "nba_decisions"
    __table_args__ = {"schema": "dec"}

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(Integer, index=True)
    correlation_id: Mapped[str | None] = mapped_column(
        String(128), nullable=True, index=True
    )
    recommended_action: Mapped[str] = mapped_column(String(256))
    rationale: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="proposed", index=True)
    selected_action: Mapped[str | None] = mapped_column(String(256), nullable=True)
    overridden_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    override_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class HumanOverride(Base):
    __tablename__ = "human_overrides"
    __table_args__ = {"schema": "dec"}

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(Integer, index=True)
    original_nba: Mapped[str] = mapped_column(String(256))
    override_nba: Mapped[str] = mapped_column(String(256))
    reason: Mapped[str] = mapped_column(String(512))
    overridden_by: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class DecisionTrace(Base):
    __tablename__ = "decision_traces"
    __table_args__ = {"schema": "gov"}

    id: Mapped[int] = mapped_column(primary_key=True)
    correlation_id: Mapped[str] = mapped_column(String(128), index=True)
    customer_code: Mapped[str] = mapped_column(String(64), index=True)
    trigger_event: Mapped[str] = mapped_column(String(128))
    decision_output: Mapped[str] = mapped_column(String(256))
    step_logs: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class CampaignMeasurement(Base):
    __tablename__ = "campaign_measurements"
    __table_args__ = {"schema": "msr"}

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(Integer, index=True)
    execution_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("act.batch_jobs.id", ondelete="RESTRICT"), nullable=True
    )
    metric_name: Mapped[str] = mapped_column(String(100))
    observed_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    incremental_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    measurement_status: Mapped[str] = mapped_column(
        String(32), default="LEGACY_RECORDED", nullable=False
    )
    source_mode: Mapped[str] = mapped_column(
        String(24), default="unclassified", nullable=False
    )
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class CampaignContactHistory(Base):
    __tablename__ = "campaign_contact_history"
    __table_args__ = (
        UniqueConstraint(
            "execution_job_id", "customer_id", name="uq_campaign_contact_job_customer"
        ),
        {"schema": "act"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    execution_job_id: Mapped[int] = mapped_column(
        ForeignKey("act.batch_jobs.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    campaign_id: Mapped[int] = mapped_column(
        ForeignKey("act.campaigns.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("core.customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    customer_ref: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    action_id: Mapped[str] = mapped_column(String(128), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_commercial: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    __table_args__ = {"schema": "stg"}

    id: Mapped[int] = mapped_column(primary_key=True)
    source_name: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    records_seen: Mapped[int] = mapped_column(Integer, default=0)
    error_summary: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"
    __table_args__ = {"schema": "stg"}

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="running", index=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    step_results: Mapped[dict] = mapped_column(JSON, default=dict)
    error_summary: Mapped[str | None] = mapped_column(String(1000), nullable=True)


class IngestionBatch(Base):
    __tablename__ = "ingestion_batches"
    __table_args__ = {"schema": "stg"}

    batch_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    schema_version: Mapped[str] = mapped_column(String(32), default="2.0.0")
    seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    as_of_date: Mapped[Date] = mapped_column(Date)
    manifest_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    table_checksums: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="STAGED", index=True)
    rejection_reasons: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    row_counts: Mapped[dict] = mapped_column(JSON, default=dict)
    loaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class IngestionRawRow(Base):
    __tablename__ = "ingestion_raw_rows"
    __table_args__ = {"schema": "stg"}

    batch_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("stg.ingestion_batches.batch_id", ondelete="CASCADE"),
        primary_key=True,
    )
    table_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class RegistryVersion(Base):
    __tablename__ = "registry_versions"
    __table_args__ = {"schema": "identity"}

    version_tag: Mapped[str] = mapped_column(String(64), primary_key=True)
    algorithm: Mapped[str] = mapped_column(String(64))
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class GoldenCustomer(Base):
    __tablename__ = "golden_customers"
    __table_args__ = {"schema": "identity"}

    golden_customer_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    first_source_batch_id: Mapped[str] = mapped_column(String(64))
    anchor_source_id: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24), default="PROVISIONAL", index=True)
    merged_into_golden_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class SourceIdentityMapping(Base):
    __tablename__ = "source_identity_mapping"
    __table_args__ = {"schema": "identity"}

    source_customer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    golden_customer_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("identity.golden_customers.golden_customer_id"),
        index=True,
    )
    registry_version: Mapped[str] = mapped_column(
        String(64), ForeignKey("identity.registry_versions.version_tag")
    )
    source_batch_id: Mapped[str] = mapped_column(String(64))
    assignment_type: Mapped[str] = mapped_column(String(24))
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class IdentityMappingHistory(Base):
    """Append-only history of source-to-Golden identity assignments."""

    __tablename__ = "identity_mapping_history"
    __table_args__ = (
        Index(
            "ix_identity_mapping_history_asof",
            "source_customer_id",
            "effective_at",
            "recorded_at",
        ),
        Index(
            "uq_identity_mapping_history_batch_assignment",
            "source_customer_id",
            "source_batch_id",
            "registry_version",
            "golden_customer_id",
            unique=True,
            postgresql_where=text("event_type = 'BATCH_ASSIGNMENT'"),
            sqlite_where=text("event_type = 'BATCH_ASSIGNMENT'"),
        ),
        {"schema": "identity"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    source_customer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    golden_customer_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("identity.golden_customers.golden_customer_id"),
        nullable=False,
    )
    registry_version: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("identity.registry_versions.version_tag"),
        nullable=False,
    )
    source_batch_id: Mapped[str] = mapped_column(String(64), nullable=False)
    assignment_type: Mapped[str] = mapped_column(String(24), nullable=False)
    event_type: Mapped[str] = mapped_column(String(24), nullable=False)
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    reviewer_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("core.users.id"), nullable=True
    )
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    change_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class IdentityHistoryCoverage(Base):
    """Independent marker for the earliest complete identity-history coverage."""

    __tablename__ = "identity_history_coverage"
    __table_args__ = (
        CheckConstraint(
            "singleton_id = 1", name="ck_identity_history_coverage_singleton"
        ),
        {"schema": "identity"},
    )

    singleton_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    coverage_started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class MatchDecision(Base):
    __tablename__ = "match_decisions"
    __table_args__ = (
        UniqueConstraint(
            "source_batch_id",
            "left_source_id",
            "right_source_id",
            name="uq_ident_match_decision_pair",
        ),
        {"schema": "identity"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    source_batch_id: Mapped[str] = mapped_column(String(64))
    registry_version: Mapped[str] = mapped_column(
        String(64), ForeignKey("identity.registry_versions.version_tag")
    )
    left_source_id: Mapped[str] = mapped_column(String(64))
    right_source_id: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(24))
    heuristic_score: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class ReviewQueueItem(Base):
    __tablename__ = "review_queue"
    __table_args__ = (
        UniqueConstraint(
            "registry_version",
            "left_source_id",
            "right_source_id",
            name="uq_ident_review_queue_pair",
        ),
        {"schema": "identity"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    source_batch_id: Mapped[str] = mapped_column(String(64))
    registry_version: Mapped[str] = mapped_column(
        String(64), ForeignKey("identity.registry_versions.version_tag")
    )
    left_source_id: Mapped[str] = mapped_column(String(64))
    right_source_id: Mapped[str] = mapped_column(String(64))
    left_golden_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("identity.golden_customers.golden_customer_id"),
        nullable=True,
    )
    right_golden_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("identity.golden_customers.golden_customer_id"),
        nullable=True,
    )
    heuristic_score: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(24), default="PENDING", index=True)
    reviewer_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("core.users.id"), nullable=True
    )
    reviewer_note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class ReviewAuditLog(Base):
    __tablename__ = "review_audit_log"
    __table_args__ = {"schema": "identity"}

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    review_queue_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("identity.review_queue.id"),
        index=True,
    )
    actor_id: Mapped[int] = mapped_column(Integer, ForeignKey("core.users.id"))
    action: Mapped[str] = mapped_column(String(32))
    previous_golden_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    new_golden_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    rationale: Mapped[str] = mapped_column(String(1000))
    correlation_id: Mapped[str] = mapped_column(String(128), index=True)
    performed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class IdentityReviewDecisionHistory(Base):
    """Append-only bitemporal journal for identity review decisions."""

    __tablename__ = "review_decision_history"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_review_decision_idempotency"),
        Index(
            "ix_review_decision_history_asof",
            "review_queue_id",
            "occurred_at",
            "available_at",
            "recorded_at",
        ),
        CheckConstraint(
            "event_type IN ('DECISION', 'CORRECTION', 'REVOCATION')",
            name="ck_review_decision_history_event_type",
        ),
        CheckConstraint(
            "(event_type = 'REVOCATION' AND action IS NULL) OR "
            "(event_type IN ('DECISION', 'CORRECTION') AND action IN "
            "('APPROVE_MERGE', 'REJECT_KEEP_SEPARATE'))",
            name="ck_review_decision_history_action",
        ),
        {"schema": "identity"},
    )

    event_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    review_queue_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("identity.review_queue.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(16), nullable=False)
    action: Mapped[str | None] = mapped_column(String(32), nullable=True)
    supersedes_event_id: Mapped[int | None] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("identity.review_decision_history.event_id", ondelete="RESTRICT"),
        nullable=True,
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    source_batch_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(256), nullable=False)
    reviewer_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("core.users.id"), nullable=False
    )
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    rationale: Mapped[str] = mapped_column(String(1000), nullable=False)


class ProfileSnapshot(Base):
    __tablename__ = "profile_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "golden_customer_id",
            "cutoff_at",
            "identity_registry_version",
            "rule_version",
            name="uq_c360_profile_snapshot",
        ),
        {"schema": "customer360"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    golden_customer_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("identity.golden_customers.golden_customer_id"),
        index=True,
    )
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    identity_registry_version: Mapped[str] = mapped_column(
        String(64), ForeignKey("identity.registry_versions.version_tag")
    )
    source_batch_id: Mapped[str] = mapped_column(String(64))
    rule_version: Mapped[str] = mapped_column(
        String(64), nullable=False, default="c360-development-v1"
    )
    identity_status: Mapped[str] = mapped_column(String(24))
    source_identity_count: Mapped[int] = mapped_column(Integer)
    first_join_date: Mapped[date] = mapped_column(Date)
    transaction_count: Mapped[int] = mapped_column(Integer, default=0)
    retained_revenue: Mapped[int] = mapped_column(BigInteger, default=0)
    last_transaction_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    visit_count: Mapped[int] = mapped_column(Integer, default=0)
    renewal_count: Mapped[int] = mapped_column(Integer, default=0)


class RFMLifecycleSnapshot(Base):
    __tablename__ = "rfm_lifecycle_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "golden_customer_id",
            "cutoff_at",
            "identity_registry_version",
            "rule_version",
            name="uq_segmentation_rfm_snapshot",
        ),
        {"schema": "segmentation"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    golden_customer_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("identity.golden_customers.golden_customer_id"),
        index=True,
    )
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    identity_registry_version: Mapped[str] = mapped_column(
        String(64), ForeignKey("identity.registry_versions.version_tag")
    )
    rule_version: Mapped[str] = mapped_column(String(64))
    source_batch_id: Mapped[str] = mapped_column(String(64))
    identity_status: Mapped[str] = mapped_column(String(24))
    recency_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    frequency: Mapped[int] = mapped_column(Integer)
    monetary: Mapped[int] = mapped_column(BigInteger)
    rfm_window_days: Mapped[int] = mapped_column(Integer, default=365)
    r_score: Mapped[int] = mapped_column(SmallInteger)
    f_score: Mapped[int] = mapped_column(SmallInteger)
    m_score: Mapped[int] = mapped_column(SmallInteger)
    rfm_code: Mapped[str] = mapped_column(String(3))
    tenure_days: Mapped[int] = mapped_column(Integer)
    transactions_60d: Mapped[int] = mapped_column(Integer)
    transactions_90d: Mapped[int] = mapped_column(Integer)
    revenue_90d: Mapped[int] = mapped_column(BigInteger)
    lifecycle: Mapped[str] = mapped_column(String(32), index=True)


class TransactionEventHistory(Base):
    __tablename__ = "transaction_event_history"
    __table_args__ = (
        UniqueConstraint(
            "idempotency_key",
            name="uq_transaction_event_idempotency",
        ),
        Index(
            "ix_transaction_event_asof",
            "source_transaction_id",
            "occurred_at",
            "recorded_at",
        ),
        Index("ix_transaction_event_available", "available_at"),
        Index(
            "ix_transaction_event_source_version",
            "source_event_id",
            "source_version",
        ),
        {"schema": "source"},
    )

    event_id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    source_transaction_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(
            "source.transactions.source_transaction_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )
    source_batch_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("stg.ingestion_batches.batch_id"),
        nullable=False,
    )
    source_transaction_batch_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("stg.ingestion_batches.batch_id"),
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(String(256), nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    corrects_event_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "source.transaction_event_history.event_id",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    actor_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_version: Mapped[str | None] = mapped_column(String(64), nullable=True)


class BusinessEventHistory(Base):
    __tablename__ = "business_event_history"
    __table_args__ = (
        UniqueConstraint(
            "idempotency_key",
            name="uq_business_event_history_idempotency",
        ),
        Index(
            "ix_business_event_history_asof",
            "source_customer_ref",
            "occurred_at",
            "available_at",
        ),
        {"schema": "source"},
    )

    event_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    source_customer_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )
    source_batch_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("stg.ingestion_batches.batch_id"),
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(String(256), nullable=False)
    lineage_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)


class ForecastRun(Base):
    """Forecast revenue yang disimpan utuh (append-only, FR-FCT-001)."""

    __tablename__ = "forecast_runs"
    __table_args__ = {"schema": "msr"}

    id: Mapped[int] = mapped_column(primary_key=True)
    forecast_id: Mapped[str] = mapped_column(String(64), index=True)
    source_batch_id: Mapped[str] = mapped_column(String(64), index=True)
    horizon_months: Mapped[int] = mapped_column(Integer)
    method_version: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class CampaignOutcome(Base):
    """Konversi nyata pasca-peluncuran kampanye (FR-ATR-001). Dicatat sekali per outcome_id."""

    __tablename__ = "campaign_outcomes"
    __table_args__ = (
        UniqueConstraint("outcome_id", name="uq_campaign_outcome_id"),
        {"schema": "msr"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    outcome_id: Mapped[str] = mapped_column(String(128))
    campaign_id: Mapped[int] = mapped_column(
        ForeignKey("act.campaigns.id", ondelete="RESTRICT"), index=True
    )
    customer_ref: Mapped[str] = mapped_column(String(36), index=True)
    conversion_type: Mapped[str] = mapped_column(String(32))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    gross_revenue: Mapped[float] = mapped_column(Float)
    refund_amount: Mapped[float] = mapped_column(Float, default=0.0)
    recorded_by: Mapped[int] = mapped_column(Integer)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


# Register the source tables before callers build Base.metadata (including the
# SQLite API fixtures) so foreign keys declared above resolve consistently.
from services.data.ingestion import source_tables as _source_tables  # noqa: E402,F401
