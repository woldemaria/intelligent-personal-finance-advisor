import enum
from sqlalchemy import (
    Column, String, Integer, Boolean, DateTime, Text, ForeignKey, Numeric, UniqueConstraint
)
from app.models.database import Base
from app.core.security import utc_now

class UserRole(str, enum.Enum):
    REGISTERED_USER = "registered_user"
    FINANCE_ENABLED = "finance_enabled_user"
    SUPPORT_AGENT = "support_agent"
    OPS_ADMIN = "operations_admin"
    AI_OPERATOR = "ai_operator"

class RecordOrigin(str, enum.Enum):
    MANUAL = "manual"
    IMPORTED = "imported"
    PROVIDER = "provider"
    SYNTHETIC_TEST = "synthetic_test"

class PostingState(str, enum.Enum):
    PENDING = "pending"
    POSTED = "posted"

class PaymentState(str, enum.Enum):
    DRAFT = "draft"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    SUBMITTED = "submitted"
    PENDING = "pending"
    UNKNOWN = "unknown"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REVERSED = "reversed"
    DISPUTED = "disputed"

class User(Base):
    __tablename__ = "users"
    id = Column(String(40), primary_key=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(40), default=UserRole.REGISTERED_USER.value, nullable=False)
    preferred_language = Column(String(10), default="am", nullable=False)
    locale = Column(String(20), default="am-ET", nullable=False)
    timezone = Column(String(64), default="Africa/Addis_Ababa", nullable=False)
    default_currency = Column(String(10), default="ETB", nullable=False)
    finance_enabled = Column(Boolean, default=False, nullable=False)
    memory_enabled = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

class UserSession(Base):
    __tablename__ = "user_sessions"
    token = Column(String(80), primary_key=True)
    user_id = Column(String(40), ForeignKey("users.id"), nullable=False, index=True)
    step_up_verified_until = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

class Conversation(Base):
    __tablename__ = "conversations"
    id = Column(String(40), primary_key=True)
    user_id = Column(String(40), ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    domain_tag = Column(String(30), default="general", nullable=False)
    deleted = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

class Message(Base):
    __tablename__ = "messages"
    id = Column(String(40), primary_key=True)
    conversation_id = Column(String(40), ForeignKey("conversations.id"), nullable=False, index=True)
    user_id = Column(String(40), ForeignKey("users.id"), nullable=False, index=True)
    role = Column(String(20), nullable=False)
    content = Column(Text, nullable=False)
    route_taken = Column(String(40), nullable=True)
    model_version = Column(String(100), nullable=True)
    citations_json = Column(Text, default="[]", nullable=False)
    tool_provenance_json = Column(Text, default="[]", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

class PersistentMemory(Base):
    __tablename__ = "persistent_memories"
    id = Column(String(40), primary_key=True)
    user_id = Column(String(40), ForeignKey("users.id"), nullable=False, index=True)
    content = Column(Text, nullable=False)
    purpose = Column(String(120), nullable=False)
    source_provenance = Column(String(120), nullable=False)
    deleted = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

class FinancialProfile(Base):
    __tablename__ = "financial_profiles"
    user_id = Column(String(40), ForeignKey("users.id"), primary_key=True)
    monthly_income = Column(Numeric(18, 2), default=0, nullable=False)
    currency = Column(String(10), default="ETB", nullable=False)
    risk_tolerance = Column(String(20), default="moderate", nullable=False)
    priorities_json = Column(Text, default='{"essentials": 0.5, "debt": 0.3, "savings": 0.2}', nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

class FinancialRecord(Base):
    __tablename__ = "financial_records"
    id = Column(String(40), primary_key=True)
    user_id = Column(String(40), ForeignKey("users.id"), nullable=False, index=True)
    external_source_id = Column(String(120), nullable=True)
    provider_name = Column(String(80), nullable=True)
    record_type = Column(String(20), nullable=False)
    category = Column(String(60), nullable=False)
    amount = Column(Numeric(18, 2), nullable=False)
    currency = Column(String(10), default="ETB", nullable=False)
    origin = Column(String(30), default=RecordOrigin.MANUAL.value, nullable=False)
    posting_state = Column(String(20), default=PostingState.POSTED.value, nullable=False)
    description = Column(Text, default="", nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    retrieved_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("user_id", "provider_name", "external_source_id", name="uq_provider_tx"),
    )

class BudgetPlan(Base):
    __tablename__ = "budget_plans"
    id = Column(String(40), primary_key=True)
    user_id = Column(String(40), ForeignKey("users.id"), nullable=False, index=True)
    period = Column(String(20), nullable=False)
    category = Column(String(60), nullable=False)
    planned_amount = Column(Numeric(18, 2), nullable=False)
    is_mandatory = Column(Boolean, default=False, nullable=False)
    is_deficit_approved = Column(Boolean, default=False, nullable=False)
    currency = Column(String(10), default="ETB", nullable=False)
    revision = Column(Integer, default=1, nullable=False)
    revision_reason = Column(Text, default="Initial plan", nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

class SavingsGoal(Base):
    __tablename__ = "savings_goals"
    id = Column(String(40), primary_key=True)
    user_id = Column(String(40), ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    target_amount = Column(Numeric(18, 2), nullable=False)
    current_amount = Column(Numeric(18, 2), default=0, nullable=False)
    currency = Column(String(10), default="ETB", nullable=False)
    target_date = Column(String(20), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

class DebtRecord(Base):
    __tablename__ = "debt_records"
    id = Column(String(40), primary_key=True)
    user_id = Column(String(40), ForeignKey("users.id"), nullable=False, index=True)
    creditor = Column(String(120), nullable=False)
    principal = Column(Numeric(18, 2), nullable=False)
    annual_interest_rate = Column(Numeric(8, 4), default=0, nullable=False)
    minimum_payment = Column(Numeric(18, 2), nullable=False)
    currency = Column(String(10), default="ETB", nullable=False)
    due_date = Column(String(20), nullable=False)

class ProviderRegistry(Base):
    """Appendix B & Section 8.1: Controlled Provider Integration Evidence Register."""
    __tablename__ = "provider_registry"
    provider_id = Column(String(60), primary_key=True)
    legal_entity = Column(String(160), nullable=False)
    category = Column(String(40), nullable=False)
    agreement_ref = Column(String(120), nullable=False)
    permitted_scopes_json = Column(Text, nullable=False)
    supported_currencies_json = Column(Text, default='["ETB"]', nullable=False)
    api_version = Column(String(40), nullable=False)
    environment = Column(String(20), default="sandbox", nullable=False)
    base_url = Column(String(255), nullable=False)
    credential_custodian = Column(String(120), nullable=False)
    max_tx_amount = Column(Numeric(18, 2), default=100000, nullable=False)
    active = Column(Boolean, default=True, nullable=False)

class LinkedBankAccount(Base):
    __tablename__ = "linked_bank_accounts"
    id = Column(String(40), primary_key=True)
    user_id = Column(String(40), ForeignKey("users.id"), nullable=False, index=True)
    provider_id = Column(String(60), ForeignKey("provider_registry.provider_id"), nullable=False)
    account_ref = Column(String(120), nullable=False)
    granted_scopes_json = Column(Text, nullable=False)
    encrypted_access_token = Column(Text, nullable=False)
    consent_timestamp = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    last_synced_at = Column(DateTime(timezone=True), nullable=True)
    revoked = Column(Boolean, default=False, nullable=False)

class PaymentTransaction(Base):
    __tablename__ = "payment_transactions"
    id = Column(String(40), primary_key=True)
    user_id = Column(String(40), ForeignKey("users.id"), nullable=False, index=True)
    provider_id = Column(String(60), ForeignKey("provider_registry.provider_id"), nullable=False)
    idempotency_key = Column(String(80), unique=True, nullable=False)
    payee = Column(String(160), nullable=False)
    amount = Column(Numeric(18, 2), nullable=False)
    fee = Column(Numeric(18, 2), default=0, nullable=False)
    currency = Column(String(10), default="ETB", nullable=False)
    state = Column(String(30), default=PaymentState.DRAFT.value, nullable=False)
    confirmation_token = Column(String(80), nullable=True)
    confirmation_expires_at = Column(DateTime(timezone=True), nullable=True)
    confirmation_used = Column(Boolean, default=False, nullable=False)
    provider_reference = Column(String(120), nullable=True)
    failure_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

class AuditLog(Base):
    """NFR-SEC-006 & Section 6.4: Tamper-evident audit trail."""
    __tablename__ = "audit_logs"
    id = Column(String(40), primary_key=True)
    actor_user_id = Column(String(40), nullable=True, index=True)
    action = Column(String(80), nullable=False)
    resource_type = Column(String(60), nullable=False)
    resource_id = Column(String(80), nullable=False)
    outcome = Column(String(30), nullable=False)
    details_json = Column(Text, default="{}", nullable=False)
    prev_hash = Column(String(64), nullable=False)
    entry_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
