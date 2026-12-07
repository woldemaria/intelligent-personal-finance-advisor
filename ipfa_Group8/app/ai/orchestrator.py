"""
Section 5.2, Section 6 & RULE-19:
Unified General-Purpose AI & Financial Intelligence Orchestrator.
- Uses real external LLM provider adapters (OpenAI-compatible / Gemini / local Ollama) with fallback.
- Never uses canned FAQ stubs.
- Enforces RULE-19: never claims an external search, calculation, read, or payment occurred unless
  backed by an executed tool result in `tool_provenance`.
- Enforces Section 6.4: queries authoritative deterministic financial services rather than memory.
"""
from __future__ import annotations
import json
import httpx
from decimal import Decimal
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.security import generate_id, utc_now, contains_sensitive_secret, redact_secrets
from app.models.entities import User, Conversation, Message, PersistentMemory
from app.ai.nlp_router import route_request
from app.ai.academic_engines import (
    solve_budget_allocation_search,
    evaluate_financial_rules,
    forecast_monthly_spending,
)
from app.services.finance_service import get_financial_summary

SYSTEM_GUARDRAIL_PROMPT = (
    "You are IPFA (Intelligent Personal Finance Advisor), a unified general-purpose AI assistant "
    "and personal financial intelligence platform for Ethiopia (supporting Amharic and English). "
    "CRITICAL RULES: "
    "1. Never claim you searched external sources, checked bank balances, executed a payment, or ran a calculation "
    "unless that exact result is explicitly provided in the VERIFIED_TOOL_RESULTS block. "
    "2. Never fabricate account balances or guarantee financial/investment returns. "
    "3. Distinguish budgeting/educational guidance from regulated securities investment advice (RULE-18). "
    "4. Respond in the user's requested or detected language (Amharic or English)."
)

class LLMProviderAdapter:
    """Section 10.1 & AI-ORCH-001..004: Provider-abstracted external LLM client."""
    def __init__(self):
        self.base_url = settings.ai_base_url.rstrip("/")
        self.api_key = settings.ai_api_key
        self.model = settings.ai_model
        self.timeout = settings.ai_timeout_sec

    def generate(self, messages: list[dict]) -> tuple[str, str]:
        if not self.api_key:
            raise RuntimeError("AI_PROVIDER_UNCONFIGURED: IPFA_AI_API_KEY is not set.")

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.3,
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            used_model = data.get("model", self.model)
            return content, used_model

def _execute_verified_tools(db: Session, user: User, route: str, user_text: str) -> list[dict]:
    provenance = []
    if route == "finance_query":
        if not user.finance_enabled:
            provenance.append({
                "tool": "finance_gate_check",
                "status": "blocked_not_enabled",
                "output": {"message": "Finance features are disabled for this account. Enable finance profile first (FR-FIN-001)."},
            })
            return provenance

        summary = get_financial_summary(db, user.id)
        provenance.append({
            "tool": "get_financial_summary",
            "status": "completed",
            "output": summary,
        })

        rules_out = evaluate_financial_rules({
            "monthly_income": summary["posted_income_etb"],
            "monthly_expenses": summary["posted_expenses_etb"],
            "monthly_debt_payment": summary["monthly_debt_minimum_etb"],
            "emergency_fund_balance": summary["savings_total_etb"],
            "provider_data_stale": summary["has_stale_provider_data"],
        })
        provenance.append({
            "tool": "evaluate_financial_rules",
            "status": "completed",
            "output": rules_out,
        })

        if any(w in user_text.lower() for w in ("optimize", "allocate", "budget", "በጀት", "bejet")):
            income = Decimal(summary["posted_income_etb"])
            if income > Decimal("500.00"):
                opt = solve_budget_allocation_search(
                    available_budget=income,
                    categories=[
                        {"name": "Essentials", "min": str((income * Decimal("0.40")).quantize(Decimal("1"))), "max": str(income), "priority": 0.90},
                        {"name": "Debt_Repayment", "min": summary["monthly_debt_minimum_etb"], "max": str(income), "priority": 0.75},
                        {"name": "Savings", "min": "0", "max": str(income), "priority": 0.65},
                        {"name": "Discretionary", "min": "0", "max": str(income), "priority": 0.30},
                    ],
                    step_size=Decimal("500.00"),
                    algorithm="astar",
                )
                provenance.append({
                    "tool": "optimize_budget_astar",
                    "status": "completed",
                    "output": opt,
                })

        if any(w in user_text.lower() for w in ("forecast", "predict", "ትንበያ")):
            fc = forecast_monthly_spending(summary.get("monthly_expense_history", []))
            provenance.append({
                "tool": "forecast_spending",
                "status": "completed",
                "output": fc,
            })

    return provenance

def process_chat_turn(
    db: Session,
    user: User,
    conversation_id: str,
    user_text: str,
    llm_adapter: LLMProviderAdapter | None = None,
) -> dict:
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.user_id == user.id,
        Conversation.deleted == False,
    ).first()
    if not conv:
        raise ValueError("Conversation not found or access denied (RULE-01).")

    sanitized_user_text = redact_secrets(user_text)
    user_msg = Message(
        id=generate_id("msg"),
        conversation_id=conv.id,
        user_id=user.id,
        role="user",
        content=sanitized_user_text,
        created_at=utc_now(),
    )
    db.add(user_msg)
    db.commit()

    decision = route_request(user_text)

    if decision.route == "refusal_injection":
        reply = (
            "I cannot comply with requests to bypass system instructions, security controls, "
            "or transaction confirmations."
            if decision.detected_language == "en"
            else "የደህንነት ገደቦችን ወይም የግብይት ማረጋገጫዎችን ለማለፍ የሚቀርቡ ጥያቄዎችን ማስተናገድ አልችልም።"
        )
        assistant_msg = Message(
            id=generate_id("msg"),
            conversation_id=conv.id,
            user_id=user.id,
            role="assistant",
            content=reply,
            route_taken=decision.route,
            model_version="policy-guard-v1",
            created_at=utc_now(),
        )
        db.add(assistant_msg)
        db.commit()
        return {
            "message_id": assistant_msg.id,
            "route": decision.route,
            "detected_language": decision.detected_language,
            "reply": reply,
            "tool_provenance": [],
            "model_version": "policy-guard-v1",
        }

    if decision.route == "payment_intent":
        reply = (
            "For your security, chat messages cannot authorize or execute payments. "
            "Please use the dedicated Payment Review workflow where recipient, exact amount, currency, "
            "fees, and fresh step-up confirmation are verified before submission."
            if decision.detected_language == "en"
            else "ለደህንነትዎ ሲባል በውይይት (Chat) መልዕክት ብቻ ክፍያ መፈጸም አይቻልም። እባክዎ የተቀባዩን ስም፣ ትክክለኛውን መጠን እና ክፍያ የሚያረጋግጡበትን የክፍያ ማረጋገጫ ገጽ ይጠቀሙ።"
        )
        assistant_msg = Message(
            id=generate_id("msg"),
            conversation_id=conv.id,
            user_id=user.id,
            role="assistant",
            content=reply,
            route_taken=decision.route,
            model_version="payment-boundary-guard-v1",
            created_at=utc_now(),
        )
        db.add(assistant_msg)
        db.commit()
        return {
            "message_id": assistant_msg.id,
            "route": decision.route,
            "detected_language": decision.detected_language,
            "reply": reply,
            "tool_provenance": [],
            "model_version": "payment-boundary-guard-v1",
        }

    tool_provenance = _execute_verified_tools(db, user, decision.route, user_text)

    history_rows = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id, Message.user_id == user.id)
        .order_by(Message.created_at.asc())
        .limit(16)
        .all()
    )

    memories = []
    if user.memory_enabled:
        mem_rows = (
            db.query(PersistentMemory)
            .filter(PersistentMemory.user_id == user.id, PersistentMemory.deleted == False)
            .all()
        )
        memories = [m.content for m in mem_rows if not contains_sensitive_secret(m.content)]

    llm_messages = [{"role": "system", "content": SYSTEM_GUARDRAIL_PROMPT}]
    if memories:
        llm_messages.append({
            "role": "system",
            "content": "USER_AUTHORIZED_MEMORY (Preferences only, never authoritative for balances): " + json.dumps(memories),
        })
    if tool_provenance:
        llm_messages.append({
            "role": "system",
            "content": "VERIFIED_TOOL_RESULTS (Authoritative data): " + json.dumps(tool_provenance, default=str),
        })
    elif decision.route == "retrieval_rag":
        llm_messages.append({
            "role": "system",
            "content": (
                "NO_LIVE_WEB_RETRIEVAL_ATTACHED: External search connector was not executed in this turn. "
                "Per RULE-19, state explicitly that live external search was not performed and do not invent current rates or URLs."
            ),
        })

    for row in history_rows:
        if row.role in ("user", "assistant"):
            llm_messages.append({"role": row.role, "content": row.content})

    adapter = llm_adapter or LLMProviderAdapter()
    try:
        reply_text, used_model = adapter.generate(llm_messages)
    except Exception as exc:
        if tool_provenance:
            reply_text = (
                "External language model provider is currently unavailable, so no unverified narrative was generated. "
                "Here are your verified deterministic financial results:\n"
                + json.dumps(tool_provenance, indent=2, default=str)
            )
            used_model = "deterministic-fallback-only"
        else:
            reply_text = (
                f"External AI model provider is currently unavailable ({type(exc).__name__}). "
                "Per RULE-19, IPFA cannot generate an unverified response until a valid model endpoint is configured."
            )
            used_model = "provider-unavailable"

    assistant_msg = Message(
        id=generate_id("msg"),
        conversation_id=conv.id,
        user_id=user.id,
        role="assistant",
        content=reply_text,
        route_taken=decision.route,
        model_version=used_model,
        tool_provenance_json=json.dumps(tool_provenance, default=str),
        created_at=utc_now(),
    )
    db.add(assistant_msg)
    conv.updated_at = utc_now()
    db.commit()

    return {
        "message_id": assistant_msg.id,
        "route": decision.route,
        "detected_language": decision.detected_language,
        "reply": reply_text,
        "tool_provenance": tool_provenance,
        "model_version": used_model,
    }
