# IPFA — Intelligent Personal Finance Advisor (SRS v1.2 Implementation)

Strict, production-first Python/FastAPI implementation derived directly from **IPFA-SRS-001 v1.2** and **Master Project Charter & Development Governance Agreement v1.1**.

## Architectural & SRS Invariants Enforced
1. **No FAQ-Only Stubs (`FR-GAI-001..015`, `AI-ORCH-001..010`):** Real LLM provider gateway (`OpenAI-compatible` / `Gemini` / local `Ollama` HTTP adapter) with multi-turn session context, task routing, RAG evidence provenance, tool execution schemas, prompt-injection defense, and `RULE-19` truthful action reporting.
2. **Strict Separation of AI & Financial Source of Truth (`Section 6.4`, `RULE-02`, `RULE-03`):** Conversational memory is never used as the source of truth for balances, transactions, or provider permissions.
3. **Decimal-Safe Currency Arithmetic (`Section 7.1`, `NFR-DATA-001`):** `decimal.Decimal` with `ROUND_HALF_EVEN` (ETB default, ISO currency codes). Zero binary `float` usage in financial ledgers.
4. **Academic AI Evidence (`Appendix A`):**
   - **Chapter 2 (PEAS & Utility Agent):** Explicit PEAS specification & multi-attribute utility decision engine.
   - **Chapter 3 (Search):** Exact **Uniform Cost Search (UCS)** and admissible **A*** budget allocation & debt-payoff planner with verifiable cost/heuristic proofs.
   - **Chapter 4 (Knowledge & Reasoning):** Versioned rule engine (`RULE-*`) with forward-chaining inference, priority conflict resolution, and firing explanations.
   - **Chapter 5 (Machine Learning):** Time-aware train/test split Regression & Decision-Tree spending forecaster with confidence intervals, baseline comparison, and drift flags.
   - **NLP (`FR-LANG-001..004`):** Amharic (`አማርኛ`), English, and Latin-script Amharic (`Franco-Amharic` / code-switching) intent & language router.
5. **Banking & Payment Lifecycle (`Section 8`, `FR-BANK-001..004`, `FR-PAY-001..011`):**
   - Explicit consent & scope registry, encrypted token storage (Fernet/AES), revocation semantics.
   - 9-state payment lifecycle (`DRAFT`, `AWAITING_CONFIRMATION`, `SUBMITTED`, `PENDING`, `UNKNOWN`, `SUCCEEDED`, `FAILED`, `REVERSED`, `DISPUTED`), single-use confirmation tokens (`RULE-11`), idempotency keys (`RULE-14`), HMAC webhook replay protection, and provider reconciliation (`RULE-13`).

## Quickstart
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -v
uvicorn app.main:app --reload
```
