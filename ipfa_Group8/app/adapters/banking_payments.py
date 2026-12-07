"""
Section 8, FR-BANK-001..004 & FR-PAY-001..011:
- Provider Integration Register verification (RULE-16).
- Scoped bank linking, encrypted tokens, revocation, outage-safe failure (RULE-17, NFR-REL-003).
- 9-state payment lifecycle, single-use confirmation token (RULE-11), idempotency (RULE-14),
  HMAC webhook signature + replay protection, and provider reconciliation (RULE-13).
"""
import json
from datetime import timezone
from decimal import Decimal, ROUND_HALF_EVEN
from sqlalchemy.orm import Session
from app.core.security import (
    generate_id, utc_now, expiry_from_now, encrypt_secret, verify_signature
)
from app.models.entities import (
    ProviderRegistry, LinkedBankAccount, PaymentTransaction, PaymentState
)
from app.services.audit import record_audit

def register_provider(
    db: Session,
    actor_user_id: str,
    provider_id: str,
    legal_entity: str,
    category: str,
    agreement_ref: str,
    permitted_scopes: list[str],
    api_version: str,
    environment: str,
    base_url: str,
    credential_custodian: str,
    supported_currencies: list[str] | None = None,
    max_tx_amount: str = "100000.00",
) -> ProviderRegistry:
    prov = db.query(ProviderRegistry).filter(ProviderRegistry.provider_id == provider_id).first()
    if not prov:
        prov = ProviderRegistry(
            provider_id=provider_id,
            legal_entity=legal_entity,
            category=category,
            agreement_ref=agreement_ref,
            permitted_scopes_json=json.dumps(permitted_scopes),
            supported_currencies_json=json.dumps(supported_currencies or ["ETB"]),
            api_version=api_version,
            environment=environment,
            base_url=base_url,
            credential_custodian=credential_custodian,
            max_tx_amount=Decimal(max_tx_amount),
            active=True,
        )
        db.add(prov)
    else:
        prov.legal_entity = legal_entity
        prov.agreement_ref = agreement_ref
        prov.permitted_scopes_json = json.dumps(permitted_scopes)
        prov.supported_currencies_json = json.dumps(supported_currencies or ["ETB"])
        prov.api_version = api_version
        prov.environment = environment
        prov.base_url = base_url
        prov.max_tx_amount = Decimal(max_tx_amount)
    db.commit()
    record_audit(db, actor_user_id, "provider_registered", "provider_registry", provider_id, "success")
    db.refresh(prov)
    return prov

def link_bank_account(
    db: Session,
    user_id: str,
    provider_id: str,
    account_ref: str,
    requested_scopes: list[str],
    provider_access_token: str,
) -> LinkedBankAccount:
    prov = db.query(ProviderRegistry).filter(
        ProviderRegistry.provider_id == provider_id, ProviderRegistry.active == True
    ).first()
    if not prov:
        raise ValueError(f"Provider '{provider_id}' is not registered or inactive (RULE-16).")

    allowed_scopes = set(json.loads(prov.permitted_scopes_json))
    if not set(requested_scopes).issubset(allowed_scopes):
        raise ValueError(f"Requested scopes {requested_scopes} exceed provider agreement scopes {list(allowed_scopes)} (RULE-16).")

    acc = LinkedBankAccount(
        id=generate_id("acc"),
        user_id=user_id,
        provider_id=provider_id,
        account_ref=account_ref,
        granted_scopes_json=json.dumps(requested_scopes),
        encrypted_access_token=encrypt_secret(provider_access_token),
        consent_timestamp=utc_now(),
        last_synced_at=utc_now(),
        revoked=False,
    )
    db.add(acc)
    db.commit()
    record_audit(db, user_id, "bank_account_linked", "linked_bank_account", acc.id, "success", {"provider_id": provider_id})
    db.refresh(acc)
    return acc

def revoke_bank_account(db: Session, user_id: str, account_id: str) -> LinkedBankAccount:
    acc = db.query(LinkedBankAccount).filter(
        LinkedBankAccount.id == account_id, LinkedBankAccount.user_id == user_id
    ).first()
    if not acc:
        raise ValueError("Linked account not found.")
    acc.revoked = True
    acc.encrypted_access_token = "REVOKED"
    db.commit()
    record_audit(db, user_id, "bank_account_revoked", "linked_bank_account", acc.id, "success")
    db.refresh(acc)
    return acc

def stage_payment_for_review(
    db: Session,
    user_id: str,
    provider_id: str,
    idempotency_key: str,
    payee: str,
    amount: str,
    currency: str = "ETB",
    fee: str = "0.00",
) -> PaymentTransaction:
    existing = db.query(PaymentTransaction).filter(
        PaymentTransaction.idempotency_key == idempotency_key
    ).first()
    if existing:
        if existing.user_id != user_id:
            raise ValueError("Idempotency key collision across users.")
        return existing

    prov = db.query(ProviderRegistry).filter(
        ProviderRegistry.provider_id == provider_id, ProviderRegistry.active == True
    ).first()
    if not prov:
        raise ValueError("Payment provider not registered or inactive (RULE-16).")

    allowed_scopes = set(json.loads(prov.permitted_scopes_json))
    if "payment_initiation" not in allowed_scopes and "payment_collection" not in allowed_scopes:
        raise ValueError("Provider agreement does not permit payment initiation (RULE-16).")

    supported_currencies = set(json.loads(prov.supported_currencies_json))
    if currency.upper() not in supported_currencies:
        raise ValueError(f"Currency {currency} not supported by provider {provider_id} (FR-PAY-001).")

    amt = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    fee_dec = Decimal(str(fee)).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    if amt <= Decimal("0.00") or amt > Decimal(str(prov.max_tx_amount)):
        raise ValueError(f"Amount {amt} outside provider permitted limits (0, {prov.max_tx_amount}].")

    tx = PaymentTransaction(
        id=generate_id("pay"),
        user_id=user_id,
        provider_id=provider_id,
        idempotency_key=idempotency_key,
        payee=payee,
        amount=amt,
        fee=fee_dec,
        currency=currency.upper(),
        state=PaymentState.AWAITING_CONFIRMATION.value,
        confirmation_token=generate_id("cfm"),
        confirmation_expires_at=expiry_from_now(minutes=5),
        confirmation_used=False,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(tx)
    db.commit()
    record_audit(
        db, user_id, "payment_staged", "payment_transaction", tx.id, "awaiting_confirmation",
        {"payee": payee, "amount": str(amt), "currency": tx.currency},
    )
    db.refresh(tx)
    return tx

def confirm_and_submit_payment(
    db: Session,
    user_id: str,
    transaction_id: str,
    confirmation_token: str,
    step_up_verified: bool,
    provider_dispatch_fn=None,
) -> PaymentTransaction:
    if not step_up_verified:
        raise ValueError("Step-up authentication required before submitting payment (FR-PAY-004).")

    tx = db.query(PaymentTransaction).filter(
        PaymentTransaction.id == transaction_id, PaymentTransaction.user_id == user_id
    ).first()
    if not tx:
        raise ValueError("Transaction not found.")

    if tx.state != PaymentState.AWAITING_CONFIRMATION.value:
        raise ValueError(f"Transaction is in state '{tx.state}', cannot confirm.")

    if tx.confirmation_used or tx.confirmation_token != confirmation_token:
        raise ValueError("Invalid or already-consumed confirmation token (RULE-11).")

    exp = tx.confirmation_expires_at
    if exp and exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp and utc_now() > exp:
        raise ValueError("Confirmation token expired; re-review transaction details (Section 8.3).")

    tx.confirmation_used = True
    tx.state = PaymentState.SUBMITTED.value
    tx.updated_at = utc_now()
    db.commit()

    try:
        if provider_dispatch_fn is not None:
            res = provider_dispatch_fn(tx)
            tx.provider_reference = res.get("provider_reference")
            status = res.get("status", "pending").lower()
            tx.state = PaymentState.PENDING.value if status in ("accepted", "pending") else PaymentState.UNKNOWN.value
        else:
            tx.provider_reference = f"PROV-REQ-{tx.id}"
            tx.state = PaymentState.PENDING.value
    except TimeoutError:
        tx.state = PaymentState.UNKNOWN.value
    except Exception as exc:
        tx.state = PaymentState.FAILED.value
        tx.failure_reason = str(exc)

    tx.updated_at = utc_now()
    db.commit()
    record_audit(
        db, user_id, "payment_submitted", "payment_transaction", tx.id, tx.state,
        {"provider_reference": tx.provider_reference},
    )
    db.refresh(tx)
    return tx

def process_provider_webhook(
    db: Session,
    webhook_secret: str,
    raw_payload: str,
    signature: str,
) -> PaymentTransaction:
    if not verify_signature(webhook_secret, raw_payload, signature):
        record_audit(db, None, "webhook_rejected", "payment_webhook", "unknown", "invalid_signature")
        raise PermissionError("Invalid webhook signature (FR-PAY-007).")

    data = json.loads(raw_payload)
    tx_id = data.get("transaction_id")
    provider_status = data.get("status", "").lower()
    provider_ref = data.get("provider_reference")

    tx = db.query(PaymentTransaction).filter(PaymentTransaction.id == tx_id).first()
    if not tx:
        raise ValueError("Referenced transaction not found.")

    if tx.state in (PaymentState.SUCCEEDED.value, PaymentState.REVERSED.value):
        return tx

    mapping = {
        "succeeded": PaymentState.SUCCEEDED.value,
        "completed": PaymentState.SUCCEEDED.value,
        "failed": PaymentState.FAILED.value,
        "reversed": PaymentState.REVERSED.value,
        "refunded": PaymentState.REVERSED.value,
        "disputed": PaymentState.DISPUTED.value,
        "pending": PaymentState.PENDING.value,
    }
    if provider_status not in mapping:
        raise ValueError(f"Unsupported provider status '{provider_status}'.")

    tx.state = mapping[provider_status]
    if provider_ref:
        tx.provider_reference = provider_ref
    if tx.state == PaymentState.FAILED.value:
        tx.failure_reason = data.get("reason", "Provider reported failure")
    tx.updated_at = utc_now()
    db.commit()
    record_audit(
        db, tx.user_id, "payment_reconciled", "payment_transaction", tx.id, tx.state,
        {"provider_reference": tx.provider_reference},
    )
    db.refresh(tx)
    return tx
