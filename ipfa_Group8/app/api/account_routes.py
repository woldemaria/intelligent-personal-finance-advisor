from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.routes import get_current_user
from app.models.database import get_db
from app.models.entities import FinancialProfile
from app.services.audit import record_audit

router = APIRouter(tags=["account and onboarding"])


@router.get("/finance/profile")
def get_financial_profile(auth=Depends(get_current_user), db: Session = Depends(get_db)):
    """Return the signed-in user's finance setup state and profile, if configured."""
    user, _ = auth
    profile = db.query(FinancialProfile).filter(
        FinancialProfile.user_id == user.id
    ).first()
    return {
        "finance_enabled": user.finance_enabled,
        "profile_configured": profile is not None,
        "profile": (
            {
                "monthly_income": str(profile.monthly_income),
                "currency": profile.currency,
                "risk_tolerance": profile.risk_tolerance,
            }
            if profile
            else None
        ),
    }


@router.post("/iam/logout")
def logout(auth=Depends(get_current_user), db: Session = Depends(get_db)):
    """Revoke the current bearer session so it can no longer authenticate requests."""
    user, session = auth
    session.revoked = True
    db.commit()
    record_audit(
        db,
        user.id,
        "user_logout",
        "session",
        session.token[:12],
        "success",
    )
    return {"logged_out": True}
