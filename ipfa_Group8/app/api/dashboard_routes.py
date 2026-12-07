from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.routes import get_current_user
from app.models.database import get_db
from app.models.entities import (
    BudgetPlan, DebtRecord, FinancialRecord, LinkedBankAccount,
    PaymentTransaction, SavingsGoal,
)
from app.services.finance_service import correct_record_category

router = APIRouter(tags=["finance dashboard"])


@router.get("/finance/records")
def list_financial_records(auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    rows = (db.query(FinancialRecord).filter(FinancialRecord.user_id == user.id)
            .order_by(FinancialRecord.occurred_at.desc()).limit(250).all())
    return [{"id": r.id, "record_type": r.record_type, "category": r.category,
             "amount": str(r.amount), "currency": r.currency, "state": r.posting_state,
             "description": r.description, "occurred_at": r.occurred_at.isoformat()}
            for r in rows]


class CategoryUpdate(BaseModel):
    category: str = Field(min_length=1, max_length=60)


@router.patch("/finance/records/{record_id}")
def update_record_category(record_id: str, req: CategoryUpdate,
                           auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    try:
        row = correct_record_category(db, user.id, record_id, req.category.strip())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"id": row.id, "category": row.category}


@router.get("/finance/budgets")
def list_budgets(auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    rows = (db.query(BudgetPlan).filter(BudgetPlan.user_id == user.id)
            .order_by(BudgetPlan.period.desc(), BudgetPlan.category.asc()).all())
    return [{"id": r.id, "period": r.period, "category": r.category,
             "planned_amount": str(r.planned_amount), "currency": r.currency,
             "mandatory": r.is_mandatory, "revision": r.revision} for r in rows]


@router.get("/finance/goals")
def list_goals(auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    rows = db.query(SavingsGoal).filter(SavingsGoal.user_id == user.id).order_by(SavingsGoal.created_at.desc()).all()
    return [{"id": r.id, "name": r.name, "target_amount": str(r.target_amount),
             "current_amount": str(r.current_amount), "currency": r.currency,
             "target_date": r.target_date} for r in rows]


@router.get("/finance/debts")
def list_debts(auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    rows = db.query(DebtRecord).filter(DebtRecord.user_id == user.id).all()
    return [{"id": r.id, "creditor": r.creditor, "principal": str(r.principal),
             "annual_interest_rate": str(r.annual_interest_rate),
             "minimum_payment": str(r.minimum_payment), "currency": r.currency,
             "due_date": r.due_date} for r in rows]


@router.get("/banking/accounts")
def list_linked_accounts(auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    rows = db.query(LinkedBankAccount).filter(LinkedBankAccount.user_id == user.id).all()
    return [{"id": r.id, "provider_id": r.provider_id,
             "account_ref": "••••" + r.account_ref[-4:], "revoked": r.revoked,
             "last_synced_at": r.last_synced_at.isoformat() if r.last_synced_at else None}
            for r in rows]


@router.get("/payments")
def list_payments(auth=Depends(get_current_user), db: Session = Depends(get_db)):
    user, _ = auth
    rows = (db.query(PaymentTransaction).filter(PaymentTransaction.user_id == user.id)
            .order_by(PaymentTransaction.created_at.desc()).limit(100).all())
    return [{"id": r.id, "provider_id": r.provider_id, "payee": r.payee,
             "amount": str(r.amount), "fee": str(r.fee), "currency": r.currency,
             "state": r.state, "provider_reference": r.provider_reference,
             "created_at": r.created_at.isoformat()} for r in rows]
