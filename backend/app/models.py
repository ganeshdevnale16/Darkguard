"""SQLAlchemy models.

Conventions: UUID primary keys, UTC timestamps, `org_id` on every tenant-owned
table (protected by row-level security policies created in migrations),
append-only history/audit/evidence tables.
"""
import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


def now() -> datetime:
    return datetime.now(UTC)


def uid() -> uuid.UUID:
    return uuid.uuid4()


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now, nullable=False)


def pk():
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)


def org_fk():
    return mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True)


# ---------------------------------------------------------------- identity
class User(TimestampMixin, Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = pk()
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    email_verify_token_hash: Mapped[str | None] = mapped_column(String(64))
    password_reset_token_hash: Mapped[str | None] = mapped_column(String(64))
    password_reset_expires: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mfa_secret_enc: Mapped[str | None] = mapped_column(Text)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | locked | deactivated
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthSession(TimestampMixin, Base):
    """A login session. Holds the hash of the current refresh token; rotation
    replaces it, and presenting an old token revokes the whole family."""

    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64), index=True)
    previous_hashes: Mapped[list] = mapped_column(JSONB, default=list)
    mfa_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(400))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthEvent(Base):
    __tablename__ = "authentication_events"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    email: Mapped[str | None] = mapped_column(String(320))
    event: Mapped[str] = mapped_column(String(50))
    success: Mapped[bool] = mapped_column(Boolean)
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(400))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


# ---------------------------------------------------------------- tenancy & RBAC
class Organization(TimestampMixin, Base):
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200))
    legal_name: Mapped[str] = mapped_column(String(300))
    org_type: Mapped[str] = mapped_column(String(40))
    industry: Mapped[str | None] = mapped_column(String(100))
    country: Mapped[str] = mapped_column(String(2), default="IN")
    address: Mapped[str | None] = mapped_column(Text)
    gstin: Mapped[str | None] = mapped_column(String(15))
    primary_contact: Mapped[str | None] = mapped_column(String(200))
    compliance_contact: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(30))
    plan: Mapped[str] = mapped_column(String(20), default="trial")
    status: Mapped[str] = mapped_column(String(20), default="active")
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")
    risk_weights: Mapped[dict | None] = mapped_column(JSONB)
    retention_months: Mapped[int] = mapped_column(Integer, default=24)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Menu items hidden for everyone in this organization (paths such as "/quick-check"); set in Organization settings.
    hidden_nav: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Role(TimestampMixin, Base):
    __tablename__ = "roles"
    id: Mapped[uuid.UUID] = pk()
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    scope: Mapped[str] = mapped_column(String(10), default="org")  # org | platform
    permissions: Mapped[list] = mapped_column(JSONB, default=list)


class Membership(TimestampMixin, Base):
    __tablename__ = "organization_members"
    __table_args__ = (UniqueConstraint("org_id", "user_id"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    role_codes: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="active")  # invited | active | revoked
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assigned_asset_ids: Mapped[list | None] = mapped_column(JSONB)  # for assigned-only roles
    user: Mapped[User] = relationship(lazy="joined")


class Invitation(TimestampMixin, Base):
    __tablename__ = "invitations"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    email: Mapped[str] = mapped_column(String(320))
    role_codes: Mapped[list] = mapped_column(JSONB)
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invited_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))


# ---------------------------------------------------------------- assets
class DigitalAsset(TimestampMixin, Base):
    __tablename__ = "digital_assets"
    __table_args__ = (UniqueConstraint("org_id", "asset_type", "identifier"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    name: Mapped[str] = mapped_column(String(200))
    asset_type: Mapped[str] = mapped_column(String(40))
    identifier: Mapped[str] = mapped_column(String(500))  # normalised domain or app id
    base_url: Mapped[str | None] = mapped_column(String(1000))
    business_owner: Mapped[str | None] = mapped_column(String(200))
    technical_owner: Mapped[str | None] = mapped_column(String(200))
    country: Mapped[str] = mapped_column(String(2), default="IN")
    primary_market: Mapped[str | None] = mapped_column(String(100))
    language: Mapped[str] = mapped_column(String(10), default="en")
    industry: Mapped[str | None] = mapped_column(String(100))
    environment: Mapped[str] = mapped_column(String(20), default="production")
    brand: Mapped[str | None] = mapped_column(String(100))
    business_unit: Mapped[str | None] = mapped_column(String(100))
    scan_frequency: Mapped[str] = mapped_column(String(20), default="manual")  # manual|daily|weekly|monthly
    allowed_third_party_domains: Mapped[list] = mapped_column(JSONB, default=list)
    authorization_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|verified|expired
    verification_token: Mapped[str] = mapped_column(String(80))
    verification_method: Mapped[str | None] = mapped_column(String(20))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    authorization_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    test_credentials_enc: Mapped[str | None] = mapped_column(Text)
    marketplace_connection_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(20), default="active")
    last_scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AssetAuthorization(TimestampMixin, Base):
    __tablename__ = "asset_authorizations"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("digital_assets.id"), index=True)
    method: Mapped[str] = mapped_column(String(30))  # dns_txt | meta_tag | well_known_file | authorization_letter
    result: Mapped[str] = mapped_column(String(20))
    detail: Mapped[str | None] = mapped_column(Text)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------- scans
class ScanJob(TimestampMixin, Base):
    __tablename__ = "scan_jobs"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("digital_assets.id"), index=True)
    scan_type: Mapped[str] = mapped_column(String(40))
    config: Mapped[dict] = mapped_column(JSONB)
    framework: Mapped[str] = mapped_column(String(40))
    framework_version: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_code: Mapped[str | None] = mapped_column(String(60))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    pages_captured: Mapped[int] = mapped_column(Integer, default=0)
    findings_count: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[list] = mapped_column(JSONB, default=list)  # e.g. INSUFFICIENT_EVIDENCE notes
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    retest_of_finding_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    previous_scan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    diff: Mapped[dict | None] = mapped_column(JSONB)


class ScanLog(Base):
    __tablename__ = "scan_execution_logs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    org_id: Mapped[uuid.UUID] = org_fk()
    scan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scan_jobs.id"), index=True)
    level: Mapped[str] = mapped_column(String(10))
    message: Mapped[str] = mapped_column(Text)
    data: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PageCapture(Base):
    """Structured extraction of one page/step (stage A output); detectors are pure functions of these."""

    __tablename__ = "scan_results"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    scan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scan_jobs.id"), index=True)
    step_index: Mapped[int] = mapped_column(Integer)
    step_label: Mapped[str | None] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(2000))
    data: Mapped[dict] = mapped_column(JSONB)
    screenshot_evidence_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    dom_evidence_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Evidence(Base):
    __tablename__ = "evidence"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    scan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    evidence_type: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(40))  # scanner | manual_upload | marketplace_api | report
    url: Mapped[str | None] = mapped_column(String(2000))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    content_type: Mapped[str] = mapped_column(String(100))
    storage_key: Mapped[str] = mapped_column(String(500))
    masked: Mapped[bool] = mapped_column(Boolean, default=True)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    captured_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvidenceAccess(Base):
    __tablename__ = "evidence_access_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    org_id: Mapped[uuid.UUID] = org_fk()
    evidence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evidence.id"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(20))
    integrity_ok: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


# ---------------------------------------------------------------- findings
class Finding(TimestampMixin, Base):
    __tablename__ = "findings"
    __table_args__ = (
        Index("ix_findings_org_status", "org_id", "status"),
        Index("ix_findings_fingerprint", "org_id", "asset_id", "category_code", "fingerprint"),
    )
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("digital_assets.id"), index=True)
    scan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scan_jobs.id"))
    marketplace: Mapped[str | None] = mapped_column(String(60))
    controlled_by: Mapped[str | None] = mapped_column(String(40))
    url: Mapped[str] = mapped_column(String(2000))
    framework: Mapped[str] = mapped_column(String(40))
    framework_version: Mapped[str] = mapped_column(String(20))
    category_code: Mapped[str] = mapped_column(String(40), index=True)
    category_name: Mapped[str] = mapped_column(String(100))
    regulatory_reference: Mapped[dict] = mapped_column(JSONB)
    fingerprint: Mapped[str] = mapped_column(String(64))
    observation: Mapped[str] = mapped_column(Text)
    reasoning: Mapped[str] = mapped_column(Text)
    potential_consumer_impact: Mapped[str] = mapped_column(Text)
    recommended_remediation: Mapped[str] = mapped_column(Text)
    limitations: Mapped[str] = mapped_column(Text, default="")
    detection_method: Mapped[list] = mapped_column(JSONB)
    signals: Mapped[dict] = mapped_column(JSONB, default=dict)
    confidence: Mapped[float] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(20))
    risk_score: Mapped[float] = mapped_column(Float)
    risk_breakdown: Mapped[dict] = mapped_column(JSONB)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=True)
    legal_review_required: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(40), default="pending_review")
    verified_fact: Mapped[str | None] = mapped_column(Text)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    legal_assessment: Mapped[str | None] = mapped_column(Text)
    legal_assessed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    occurrences: Mapped[int] = mapped_column(Integer, default=1)
    last_seen_scan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ai_explanation_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FindingEvidence(Base):
    __tablename__ = "finding_evidence"
    finding_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("findings.id"), primary_key=True)
    evidence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evidence.id"), primary_key=True)
    org_id: Mapped[uuid.UUID] = org_fk()
    role: Mapped[str] = mapped_column(String(40), default="supporting")


class FindingStatusHistory(Base):
    __tablename__ = "finding_status_history"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    org_id: Mapped[uuid.UUID] = org_fk()
    finding_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("findings.id"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(40))
    to_status: Mapped[str] = mapped_column(String(40))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class FindingComment(TimestampMixin, Base):
    __tablename__ = "finding_comments"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    finding_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("findings.id"), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    body: Mapped[str] = mapped_column(Text)
    internal: Mapped[bool] = mapped_column(Boolean, default=False)


class RemediationTask(TimestampMixin, Base):
    __tablename__ = "remediation_tasks"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    finding_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("findings.id"), index=True)
    recommended_fix: Mapped[str] = mapped_column(Text)
    department: Mapped[str | None] = mapped_column(String(100))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(30), default="open")  # open|in_progress|submitted|approved|rejected
    notes: Mapped[str | None] = mapped_column(Text)
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retest_scan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    retest_result: Mapped[str | None] = mapped_column(String(20))  # passed | failed
    evidence_ids: Mapped[list] = mapped_column(JSONB, default=list)


class RemediationApproval(Base):
    __tablename__ = "remediation_approvals"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("remediation_tasks.id"), index=True)
    approver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    decision: Mapped[str] = mapped_column(String(20))
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ComplianceReport(TimestampMixin, Base):
    __tablename__ = "compliance_reports"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    report_type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    scope: Mapped[dict] = mapped_column(JSONB)
    file_format: Mapped[str] = mapped_column(String(10))
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(20), default="ready")
    generated_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("org_id", "user_id", "dedup_key"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    kind: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String(500))
    dedup_key: Mapped[str] = mapped_column(String(200))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuditLog(Base):
    """Append-only, hash-chained per organisation (chain key 'platform' when org_id is null)."""

    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = pk()
    seq: Mapped[int] = mapped_column(BigInteger)
    chain_key: Mapped[str] = mapped_column(String(40), index=True)
    org_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    actor_type: Mapped[str] = mapped_column(String(20))
    actor_id: Mapped[str | None] = mapped_column(String(64))
    session_id: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(400))
    action: Mapped[str] = mapped_column(String(80), index=True)
    resource_type: Mapped[str | None] = mapped_column(String(60))
    resource_id: Mapped[str | None] = mapped_column(String(64))
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict | None] = mapped_column(JSONB)
    result: Mapped[str] = mapped_column(String(20))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("chain_key", "seq"),)


class ApiKey(TimestampMixin, Base):
    __tablename__ = "api_keys"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    name: Mapped[str] = mapped_column(String(100))
    prefix: Mapped[str] = mapped_column(String(12))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------- AI providers
class AIProviderConfig(TimestampMixin, Base):
    __tablename__ = "ai_provider_configs"
    __table_args__ = (UniqueConstraint("org_id", "name"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    name: Mapped[str] = mapped_column(String(100))
    provider: Mapped[str] = mapped_column(String(40))  # openai|anthropic|gemini|azure_openai|foundry_claude|foundry_models
    model: Mapped[str] = mapped_column(String(200))
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)  # non-secret: endpoint, api_version, deployment, resource
    credentials_enc: Mapped[str | None] = mapped_column(Text)
    purposes: Mapped[list] = mapped_column(JSONB, default=list)  # classification | explanation
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean)
    last_test_message: Mapped[str | None] = mapped_column(Text)


class AIRun(Base):
    __tablename__ = "ai_runs"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str] = mapped_column(String(40))
    prompt_id: Mapped[str] = mapped_column(String(80))
    prompt_version: Mapped[str] = mapped_column(String(20))
    input_hash: Mapped[str] = mapped_column(String(64))
    output: Mapped[dict | None] = mapped_column(JSONB)
    valid: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    scan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    review_outcome: Mapped[str | None] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


# ---------------------------------------------------------------- marketplaces
class MarketplaceConnection(TimestampMixin, Base):
    __tablename__ = "marketplace_connections"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    marketplace: Mapped[str] = mapped_column(String(40))  # amazon_in|flipkart|shopify|woocommerce|myntra|meesho
    display_name: Mapped[str] = mapped_column(String(200))
    integration_method: Mapped[str] = mapped_column(String(40))  # official_api|manual_evidence|authorised_public_inspection
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)
    credentials_enc: Mapped[str | None] = mapped_column(Text)
    permission_scopes: Mapped[list] = mapped_column(JSONB, default=list)
    authorization_status: Mapped[str] = mapped_column(String(20), default="pending")
    health: Mapped[str] = mapped_column(String(20), default="unknown")  # ok|error|unknown
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    api_calls: Mapped[int] = mapped_column(Integer, default=0)
    retention_days: Mapped[int] = mapped_column(Integer, default=365)


class MarketplaceListing(TimestampMixin, Base):
    __tablename__ = "marketplace_listings"
    __table_args__ = (UniqueConstraint("connection_id", "external_id"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    connection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("marketplace_connections.id"), index=True)
    external_id: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    price: Mapped[float | None] = mapped_column(Float)
    mrp: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    url: Mapped[str | None] = mapped_column(String(2000))
    controlled_by: Mapped[str] = mapped_column(String(40), default="seller")
    raw: Mapped[dict] = mapped_column(JSONB, default=dict)


# ---------------------------------------------------------------- billing
class Subscription(TimestampMixin, Base):
    __tablename__ = "subscriptions"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    plan: Mapped[str] = mapped_column(String(20))
    billing_cycle: Mapped[str] = mapped_column(String(10), default="monthly")
    status: Mapped[str] = mapped_column(String(20), default="trialing")
    provider: Mapped[str] = mapped_column(String(20), default="razorpay")
    provider_subscription_id: Mapped[str | None] = mapped_column(String(100))
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invoice(TimestampMixin, Base):
    __tablename__ = "invoices"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    provider_invoice_id: Mapped[str] = mapped_column(String(100), unique=True)
    amount_paise: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


TENANT_TABLES = [
    "organization_members", "invitations", "digital_assets", "asset_authorizations", "scan_jobs",
    "scan_execution_logs", "scan_results", "evidence", "evidence_access_log", "findings",
    "finding_evidence", "finding_status_history", "finding_comments", "remediation_tasks",
    "remediation_approvals", "compliance_reports", "notifications", "api_keys", "ai_provider_configs",
    "ai_runs", "marketplace_connections", "marketplace_listings", "subscriptions", "invoices",
]


# ---------------------------------------------------------------- compliance checklists
class ComplianceReview(TimestampMixin, Base):
    """A document-based compliance review of one product (or product line) against checklist packs."""

    __tablename__ = "compliance_reviews"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    name: Mapped[str] = mapped_column(String(200))
    pack: Mapped[str] = mapped_column(String(60))
    pack_version: Mapped[str] = mapped_column(String(30))
    product_name: Mapped[str | None] = mapped_column(String(300))
    brand: Mapped[str | None] = mapped_column(String(200))
    sku: Mapped[str | None] = mapped_column(String(120))
    product_types: Mapped[list] = mapped_column(JSONB)
    frameworks: Mapped[list | None] = mapped_column(JSONB)
    asset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    product_url: Mapped[str | None] = mapped_column(String(2000))
    listing_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | completed
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_auto_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signed_off_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    signed_off_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChecklistItem(TimestampMixin, Base):
    __tablename__ = "checklist_items"
    __table_args__ = (UniqueConstraint("review_id", "checkpoint_id"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    review_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("compliance_reviews.id"), index=True)
    checkpoint_id: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="not_started")  # not_started|in_review|compliant|gap|not_applicable
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    evidence_ids: Mapped[list] = mapped_column(JSONB, default=list)
    auto_result: Mapped[dict | None] = mapped_column(JSONB)
    auto_summary: Mapped[str | None] = mapped_column(String(20))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Copy of the checkpoint (requirement, details, references...) when the item was added. Older items have
    # none and fall back to the built-in pack.
    checkpoint: Mapped[dict | None] = mapped_column(JSONB)


class ChecklistCheckpoint(TimestampMixin, Base):
    """An organization's checkpoint library. Seeded from the built-in pack (source=system); the organization
    edits, switches off or adds its own (source=custom). New reviews are built from the active ones."""

    __tablename__ = "checklist_checkpoints"
    __table_args__ = (UniqueConstraint("org_id", "code"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    code: Mapped[str] = mapped_column(String(20))
    data: Mapped[dict] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(10), default="custom")  # system | custom
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=1000)


CHECKLIST_TABLES = ["compliance_reviews", "checklist_items"]
LIBRARY_TABLES = ["checklist_checkpoints"]
