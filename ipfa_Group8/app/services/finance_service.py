"""
Section 5.5, 5.6, 7.1 & 9.2:
Deterministic Decimal-Safe Financial Profile, Transactions, Budgets, Goals, Debts & Analytics.
"""
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_HALF_EVEN
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.security import generate_id, utc_now
from app.models.entities import (
    FinancialProfile, FinancialRecord, BudgetPlan, SavingsGoal, DebtRecord,
    LinkedBankAccount, RecordOrigin, PostingState
)
from app.services.audit import record_audit

def _d(val: str | int | float | Decimal) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)

def upsert_financial_profile(
    db: Session,
    user_id: str,
    monthly_income: str,
    currency: str = "ETB",
    risk_tolerance: str = "moderate",
) -> FinancialProfile:
    prof = db.query(FinancialProfile).filter(FinancialProfile.user_id == user_id).first()
    if not prof:
        prof = FinancialProfile(
            user_id=user_id,
            monthly_income=_d(monthly_income),
            currency=currency.upper(),
            risk_tolerance=risk_tolerance,
            updated_at=utc_now(),
        )
        db.add(prof)
    else:
        prior = str(prof.monthly_income)
        prof.monthly_income = _d(monthly_income)
        prof.currency = currency.upper()
        prof.risk_tolerance = risk_tolerance
        prof.updated_at = utc_now()
        record_audit(
            db, user_id, "profile_update", "financial_profile", user_id, "success",
            {"prior_income": prior, "updated_income": str(prof.monthly_income)},
        )
    db.commit()
    db.refresh(prof)
    return prof

def add_financial_record(
    db: Session,
    user_id: str,
    record_type: str,
    category: str,
    amount: str,
    currency: str = "ETB",
    origin: str = RecordOrigin.MANUAL.value,
    posting_state: str = PostingState.POSTED.value,
    description: str = "",
    occurred_at: datetime | None = None,
    provider_name: str | None = None,
    external_source_id: str | None = None,
) -> tuple[FinancialRecord, bool]:
    occ = occurred_at or utc_now()
    amt = _d(amount)

    if external_source_id and provider_name:
        existing = db.query(FinancialRecord).filter(
            FinancialRecord.user_id == user_id,
            FinancialRecord.provider_name == provider_name,
            FinancialRecord.external_source_id == external_source_id,
        ).first()
        if existing:
            return existing, True

    if origin == RecordOrigin.IMPORTED.value:
        day_start = occ.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        dup = db.query(FinancialRecord).filter(
            FinancialRecord.user_id == user_id,
            FinancialRecord.amount == amt,
            FinancialRecord.category == category,
            FinancialRecord.occurred_at >= day_start,
            FinancialRecord.occurred_at < day_end,
        ).first()
        if dup:
            return dup, True

    rec = FinancialRecord(
        id=generate_id("tx"),
        user_id=user_id,
        external_source_id=external_source_id,
        provider_name=provider_name,
        record_type=record_type,
        category=category,
        amount=amt,
        currency=currency.upper(),
        origin=origin,
        posting_state=posting_state,
        description=description,
        occurred_at=occ,
        retrieved_at=utc_now(),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec, False

def correct_record_category(db: Session, user_id: str, record_id: str, new_category: str) -> FinancialRecord:
    rec = db.query(FinancialRecord).filter(
        FinancialRecord.id == record_id, FinancialRecord.user_id == user_id
    ).first()
    if not rec:
        raise ValueError("Financial record not found.")
    prior = rec.category
    rec.category = new_category
    db.commit()
    record_audit(
        db, user_id, "record_category_correction", "financial_record", rec.id, "success",
        {"prior_category": prior, "updated_category": new_category},
    )
    db.refresh(rec)
    return rec

def create_or_revise_budget(
    db: Session,
    user_id: str,
    period: str,
    category: str,
    planned_amount: str,
    is_mandatory: bool = False,
    is_deficit_approved: bool = False,
    reason: str = "User budget allocation",
) -> BudgetPlan:
    prof = db.query(FinancialProfile).filter(FinancialProfile.user_id == user_id).first()
    available_income = Decimal(str(prof.monthly_income)) if prof else Decimal("0.00")
    new_amt = _d(planned_amount)

    existing_items = db.query(BudgetPlan).filter(
        BudgetPlan.user_id == user_id,
        BudgetPlan.period == period,
        BudgetPlan.category != category,
    ).all()
    other_total = sum((Decimal(str(b.planned_amount)) for b in existing_items), Decimal("0.00"))
    proposed_total = other_total + new_amt

    if proposed_total > available_income and not is_deficit_approved:
        raise ValueError(
            f"RULE-05 Violation: Proposed budget total ({proposed_total} ETB) exceeds available monthly income "
            f"({available_income} ETB). Reduce allocation or explicitly set is_deficit_approved=True."
        )

    plan = db.query(BudgetPlan).filter(
        BudgetPlan.user_id == user_id,
        BudgetPlan.period == period,
        BudgetPlan.category == category,
    ).first()

    if not plan:
        plan = BudgetPlan(
            id=generate_id("bud"),
            user_id=user_id,
            period=period,
            category=category,
            planned_amount=new_amt,
            is_mandatory=is_mandatory,
            is_deficit_approved=is_deficit_approved,
            currency=prof.currency if prof else "ETB",
            revision=1,
            revision_reason=reason,
            updated_at=utc_now(),
        )
        db.add(plan)
    else:
        prior = str(plan.planned_amount)
        plan.planned_amount = new_amt
        plan.is_mandatory = is_mandatory
        plan.is_deficit_approved = is_deficit_approved
        plan.revision += 1
        plan.revision_reason = reason
        plan.updated_at = utc_now()
        record_audit(
            db, user_id, "budget_revision", "budget_plan", plan.id, "success",
            {"prior_amount": prior, "updated_amount": str(new_amt), "revision": plan.revision, "reason": reason},
        )
    db.commit()
    db.refresh(plan)
    return plan

def get_financial_summary(db: Session, user_id: str) -> dict:
    prof = db.query(FinancialProfile).filter(FinancialProfile.user_id == user_id).first()
    records = db.query(FinancialRecord).filter(FinancialRecord.user_id == user_id).all()
    goals = db.query(SavingsGoal).filter(SavingsGoal.user_id == user_id).all()
    debts = db.query(DebtRecord).filter(DebtRecord.user_id == user_id).all()
    accounts = db.query(LinkedBankAccount).filter(
        LinkedBankAccount.user_id == user_id, LinkedBankAccount.revoked == False
    ).all()

    posted_income = sum(
        (Decimal(str(r.amount)) for r in records if r.record_type == "income" and r.posting_state == PostingState.POSTED.value),
        Decimal("0.00"),
    )
    if prof and posted_income == Decimal("0.00"):
        posted_income = Decimal(str(prof.monthly_income))

    posted_expenses = sum(
        (Decimal(str(r.amount)) for r in records if r.record_type == "expense" and r.posting_state == PostingState.POSTED.value),
        Decimal("0.00"),
    )
    pending_expenses = sum(
        (Decimal(str(r.amount)) for r in records if r.record_type == "expense" and r.posting_state == PostingState.PENDING.value),
        Decimal("0.00"),
    )

    by_category: dict[str, Decimal] = {}
    monthly_buckets: dict[str, Decimal] = {}
    for r in records:
        if r.record_type == "expense" and r.posting_state == PostingState.POSTED.value:
            by_category[r.category] = by_category.get(r.category, Decimal("0.00")) + Decimal(str(r.amount))
            ym = r.occurred_at.strftime("%Y-%m")
            monthly_buckets[ym] = monthly_buckets.get(ym, Decimal("0.00")) + Decimal(str(r.amount))

    now = utc_now()
    stale_cutoff = now - timedelta(minutes=settings.bank_stale_minutes)
    has_stale = False
    for acc in accounts:
        if acc.last_synced_at is None:
            has_stale = True
        else:
            synced = acc.last_synced_at if acc.last_synced_at.tzinfo else acc.last_synced_at.replace(tzinfo=timezone.utc)
            if synced < stale_cutoff:
                has_stale = True

    savings_total = sum((Decimal(str(g.current_amount)) for g in goals), Decimal("0.00"))
    debt_principal_total = sum((Decimal(str(d.principal)) for d in debts), Decimal("0.00"))
    debt_min_total = sum((Decimal(str(d.minimum_payment)) for d in debts), Decimal("0.00"))

    ordered_months = [float(monthly_buckets[k]) for k in sorted(monthly_buckets.keys())]

    return {
        "currency": prof.currency if prof else "ETB",
        "posted_income_etb": str(posted_income.quantize(Decimal("0.01"))),
        "posted_expenses_etb": str(posted_expenses.quantize(Decimal("0.01"))),
        "pending_expenses_etb": str(pending_expenses.quantize(Decimal("0.01"))),
        "net_posted_cashflow_etb": str((posted_income - posted_expenses).quantize(Decimal("0.01"))),
        "category_spending_etb": {k: str(v.quantize(Decimal("0.01"))) for k, v in by_category.items()},
        "savings_total_etb": str(savings_total.quantize(Decimal("0.01"))),
        "debt_principal_total_etb": str(debt_principal_total.quantize(Decimal("0.01"))),
        "monthly_debt_minimum_etb": str(debt_min_total.quantize(Decimal("0.01"))),
        "linked_accounts_count": len(accounts),
        "has_stale_provider_data": has_stale,
        "monthly_expense_history": ordered_months,
        "computed_at_utc": now.isoformat(),
    }
