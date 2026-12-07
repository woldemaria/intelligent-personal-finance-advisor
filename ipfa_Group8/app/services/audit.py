import hashlib
import json
from sqlalchemy.orm import Session
from sqlalchemy import desc
from app.models.entities import AuditLog
from app.core.security import generate_id, utc_now, redact_secrets

def record_audit(
    db: Session,
    actor_user_id: str | None,
    action: str,
    resource_type: str,
    resource_id: str,
    outcome: str,
    details: dict | None = None,
) -> AuditLog:
    last = db.query(AuditLog).order_by(desc(AuditLog.created_at), desc(AuditLog.id)).first()
    prev_hash = last.entry_hash if last else "0" * 64
    safe_details = redact_secrets(json.dumps(details or {}, sort_keys=True, default=str))
    ts = utc_now()
    payload = f"{prev_hash}|{actor_user_id}|{action}|{resource_type}|{resource_id}|{outcome}|{safe_details}|{ts.isoformat()}"
    entry_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    entry = AuditLog(
        id=generate_id("aud"),
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        details_json=safe_details,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
        created_at=ts,
    )
    db.add(entry)
    db.commit()
    return entry
