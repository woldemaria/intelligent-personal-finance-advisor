from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.models.database import get_db
from app.models.entities import (
    User, UserSession, Conversation, PersistentMemory, SavingsGoal, DebtRecord, RecordOrigin, PostingState
)
from app.core.security import (
    generate_id, hash_password, verify_password, utc_now, expiry_from_now, contains_sensitive_secret
)
from app.services.audit import record_audit
from app.services.finance_service import (
    upsert_financial_profile, add_financial_record,
    create_or_revise_budget, get_financial_summary, _d
)
from app.ai.orchestrator import process_chat_turn
from app.ai.academic_engines import (
    PEAS_SPECIFICATION, solve_budget_allocation_search, forecast_monthly_spending
)
from app.adapters.banking_payments import (
    register_provider, link_bank_account, revoke_bank_account,
    stage_payment_for_review, confirm_and_submit_payment, process_provider_webhook
)
from app.core.config import settings

router = APIRouter()

def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> tuple[User, UserSession]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required (FR-IAM-002).")
    token = authorization.split(" ", 1)[1].strip()
    sess = db.query(UserSession).filter(UserSession.token == token, UserSession.revoked == False).first()
    if not sess:
        raise HTTPException(status_code=401, detail="Invalid or revoked session.")
    exp = sess.expires_at
    if exp.tzinfo is None:
        from datetime import timezone
        exp = exp.replace(tzinfo=timezone.utc)
    if utc_now() > exp:
        raise HTTPException(status_code=401, detail="Session expired.")
    user = db.query(User).filter(User.id == sess.user_id, User.is_active == True).first()
    if not user:
        raise HTTPException(status_code=401, detail="User inactive or not found.")
    return user, sess

class RegisterReq(BaseModel):
    email: str
    password: str = Field(min_length=8)
    preferred_language: str = "am"

class LoginReq(BaseModel):
    email: str
    password: str

@router.post("/iam/register")
def register(req: RegisterReq, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == req.email.lower()).first():
        raise HTTPException(status_code=400, detail="Email already registered.")
    user = User(
        id=generate_id("usr"),
        email=req.email.lower(),
        password_hash=hash_password(req.password),
        preferred_language=req.preferred_language,
    )
    db.add(user)
    db.commit()
    record_audit(db, user.id, "user_registered", "user", user.id, "success")
    return {"user_id": user.id, "email": user.email, "preferred_language": user.preferred_language}

@router.post("/iam/login")
def login(req: LoginReq, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email.lower()).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials.")
    sess = UserSession(
        token=generate_id("ses"),
        user_id=user.id,
        expires_at=expiry_from_now(minutes=120),
    )
    db.add(sess)
    db.commit()
    record_audit(db, user.id, "user_login", "session", sess.token[:12], "success")
    return {"access_token": sess.token, "token_type": "bearer", "user_id": user.id}

@router.post("/iam/step-up")
def step_up_auth(password: str, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, sess = auth
    if not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Step-up verification failed.")
    sess.step_up_verified_until = expiry_from_now(minutes=10)
    db.commit()
    record_audit(db, user.id, "step_up_verified", "session", sess.token[:12], "success")
    return {"step_up_verified": True, "valid_until": sess.step_up_verified_until.isoformat()}

class CreateConvReq(BaseModel):
    title: str = "New Conversation"
    domain_tag: str = "general"

class ChatTurnReq(BaseModel):
    message: str

class MemoryCreateReq(BaseModel):
    content: str
    purpose: str = "User preference"

@router.post("/conversations")
def create_conversation(req: CreateConvReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    conv = Conversation(id=generate_id("cnv"), user_id=user.id, title=req.title, domain_tag=req.domain_tag)
    db.add(conv)
    db.commit()
    return {"conversation_id": conv.id, "title": conv.title}

@router.post("/conversations/{conversation_id}/messages")
def send_message(conversation_id: str, req: ChatTurnReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    try:
        return process_chat_turn(db, user, conversation_id, req.message)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

@router.post("/memory/toggle")
def toggle_memory(enabled: bool, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    user.memory_enabled = enabled
    db.commit()
    record_audit(db, user.id, "memory_toggled", "user", user.id, "success", {"enabled": enabled})
    return {"memory_enabled": user.memory_enabled}

@router.post("/memory")
def save_memory(req: MemoryCreateReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    if not user.memory_enabled:
        raise HTTPException(status_code=403, detail="Persistent memory is disabled (FR-MEM-005).")
    if contains_sensitive_secret(req.content):
        raise HTTPException(status_code=400, detail="Credentials/PINs/OTPs/secrets cannot be stored in memory (RULE-10).")
    mem = PersistentMemory(
        id=generate_id("mem"),
        user_id=user.id,
        content=req.content,
        purpose=req.purpose,
        source_provenance="explicit_user_entry",
    )
    db.add(mem)
    db.commit()
    return {"memory_id": mem.id, "content": mem.content, "purpose": mem.purpose}

@router.get("/memory")
def list_memories(auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    rows = db.query(PersistentMemory).filter(
        PersistentMemory.user_id == user.id, PersistentMemory.deleted == False
    ).all()
    return [{"id": m.id, "content": m.content, "purpose": m.purpose, "source": m.source_provenance} for m in rows]

@router.delete("/memory/{memory_id}")
def delete_memory(memory_id: str, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    m = db.query(PersistentMemory).filter(
        PersistentMemory.id == memory_id, PersistentMemory.user_id == user.id
    ).first()
    if not m:
        raise HTTPException(status_code=404, detail="Memory not found.")
    m.deleted = True
    db.commit()
    return {"deleted": True, "memory_id": memory_id}

class ProfileReq(BaseModel):
    monthly_income: str
    currency: str = "ETB"
    risk_tolerance: str = "moderate"

class TxCreateReq(BaseModel):
    record_type: str
    category: str
    amount: str
    currency: str = "ETB"
    origin: str = RecordOrigin.MANUAL.value
    posting_state: str = PostingState.POSTED.value
    description: str = ""

class BudgetReq(BaseModel):
    period: str
    category: str
    planned_amount: str
    is_mandatory: bool = False
    is_deficit_approved: bool = False
    reason: str = "User budget allocation"

class GoalReq(BaseModel):
    name: str
    target_amount: str
    current_amount: str = "0"
    target_date: str

class DebtReq(BaseModel):
    creditor: str
    principal: str
    annual_interest_rate: str = "0"
    minimum_payment: str
    due_date: str

@router.post("/finance/activate")
def activate_finance(enabled: bool = True, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    user.finance_enabled = enabled
    db.commit()
    record_audit(db, user.id, "finance_toggled", "user", user.id, "success", {"enabled": enabled})
    return {"finance_enabled": user.finance_enabled}

@router.put("/finance/profile")
def update_profile(req: ProfileReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    if not user.finance_enabled:
        raise HTTPException(status_code=403, detail="Activate finance module first (FR-FIN-001).")
    prof = upsert_financial_profile(db, user.id, req.monthly_income, req.currency, req.risk_tolerance)
    return {"user_id": user.id, "monthly_income": str(prof.monthly_income), "currency": prof.currency}

@router.post("/finance/records")
def create_record(req: TxCreateReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    if not user.finance_enabled:
        raise HTTPException(status_code=403, detail="Activate finance module first.")
    rec, is_dup = add_financial_record(
        db, user.id, req.record_type, req.category, req.amount, req.currency,
        req.origin, req.posting_state, req.description
    )
    return {"record_id": rec.id, "duplicate_detected": is_dup, "amount": str(rec.amount), "state": rec.posting_state}

@router.post("/finance/budgets")
def set_budget(req: BudgetReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    if not user.finance_enabled:
        raise HTTPException(status_code=403, detail="Activate finance module first.")
    try:
        plan = create_or_revise_budget(
            db, user.id, req.period, req.category, req.planned_amount,
            req.is_mandatory, req.is_deficit_approved, req.reason
        )
        return {"budget_id": plan.id, "category": plan.category, "planned_amount": str(plan.planned_amount), "revision": plan.revision}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/finance/goals")
def add_goal(req: GoalReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    g = SavingsGoal(
        id=generate_id("gol"), user_id=user.id, name=req.name,
        target_amount=_d(req.target_amount), current_amount=_d(req.current_amount),
        target_date=req.target_date,
    )
    db.add(g)
    db.commit()
    return {"goal_id": g.id, "name": g.name, "target_amount": str(g.target_amount)}

@router.post("/finance/debts")
def add_debt(req: DebtReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    d = DebtRecord(
        id=generate_id("dbt"), user_id=user.id, creditor=req.creditor,
        principal=_d(req.principal), annual_interest_rate=req.annual_interest_rate,
        minimum_payment=_d(req.minimum_payment), due_date=req.due_date,
    )
    db.add(d)
    db.commit()
    return {"debt_id": d.id, "creditor": d.creditor, "principal": str(d.principal)}

@router.get("/finance/summary")
def finance_summary(auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    if not user.finance_enabled:
        raise HTTPException(status_code=403, detail="Activate finance module first.")
    return get_financial_summary(db, user.id)

@router.get("/intelligence/peas")
def get_peas_spec():
    return PEAS_SPECIFICATION

class SearchOptReq(BaseModel):
    available_budget: str
    categories: list[dict]
    step_size: str = "500.00"
    algorithm: str = "astar"

@router.post("/intelligence/optimize-budget")
def run_budget_search(req: SearchOptReq, auth=Depends(get_current_user)):
    return solve_budget_allocation_search(
        _d(req.available_budget), req.categories, _d(req.step_size), req.algorithm
    )

class ForecastReq(BaseModel):
    monthly_series: list[float]
    model_type: str = "ridge"
    horizon_months: int = 1

@router.post("/intelligence/forecast")
def run_forecast(req: ForecastReq, auth=Depends(get_current_user)):
    return forecast_monthly_spending(req.monthly_series, req.model_type, req.horizon_months)

class ProviderRegReq(BaseModel):
    provider_id: str
    legal_entity: str
    category: str
    agreement_ref: str
    permitted_scopes: list[str]
    api_version: str
    environment: str = "sandbox"
    base_url: str
    credential_custodian: str
    max_tx_amount: str = "100000.00"

class LinkBankReq(BaseModel):
    provider_id: str
    account_ref: str
    requested_scopes: list[str]
    provider_access_token: str

class StagePayReq(BaseModel):
    provider_id: str
    idempotency_key: str
    payee: str
    amount: str
    currency: str = "ETB"
    fee: str = "0.00"

class ConfirmPayReq(BaseModel):
    confirmation_token: str

@router.post("/providers/register")
def api_register_provider(req: ProviderRegReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    prov = register_provider(
        db, user.id, req.provider_id, req.legal_entity, req.category, req.agreement_ref,
        req.permitted_scopes, req.api_version, req.environment, req.base_url,
        req.credential_custodian, ["ETB"], req.max_tx_amount
    )
    return {"provider_id": prov.provider_id, "environment": prov.environment}

@router.post("/banking/link")
def api_link_bank(req: LinkBankReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    try:
        acc = link_bank_account(db, user.id, req.provider_id, req.account_ref, req.requested_scopes, req.provider_access_token)
        return {"account_id": acc.id, "provider_id": acc.provider_id, "revoked": acc.revoked}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/banking/{account_id}/revoke")
def api_revoke_bank(account_id: str, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    try:
        acc = revoke_bank_account(db, user.id, account_id)
        return {"account_id": acc.id, "revoked": acc.revoked}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

@router.post("/payments/stage")
def api_stage_payment(req: StagePayReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    try:
        tx = stage_payment_for_review(
            db, user.id, req.provider_id, req.idempotency_key, req.payee, req.amount, req.currency, req.fee
        )
        return {
            "transaction_id": tx.id,
            "state": tx.state,
            "review": {
                "payee": tx.payee,
                "amount": str(tx.amount),
                "fee": str(tx.fee),
                "currency": tx.currency,
            },
            "confirmation_token": tx.confirmation_token,
            "expires_at": tx.confirmation_expires_at.isoformat(),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/payments/{transaction_id}/confirm")
def api_confirm_payment(transaction_id: str, req: ConfirmPayReq, auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, sess = auth
    from datetime import timezone
    step_up_ok = False
    if sess.step_up_verified_until:
        su = sess.step_up_verified_until
        if su.tzinfo is None:
            su = su.replace(tzinfo=timezone.utc)
        step_up_ok = utc_now() <= su
    try:
        tx = confirm_and_submit_payment(db, user.id, transaction_id, req.confirmation_token, step_up_ok)
        return {
            "transaction_id": tx.id,
            "state": tx.state,
            "provider_reference": tx.provider_reference,
            "settled": tx.state == "succeeded",
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/payments/webhook")
def api_payment_webhook(
    payload: dict,
    x_provider_signature: str = Header(...),
    db: Session = Depends(get_db),
):
    import json
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    try:
        tx = process_provider_webhook(db, settings.secret_key, raw, x_provider_signature)
        return {"transaction_id": tx.id, "reconciled_state": tx.state}
    except PermissionError as e:
        raise HTTPException(status_code=401, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
