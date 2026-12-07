"""
Appendix A: Academic AI Demonstration Engines integrated into Production Financial Intelligence
- Chapter 2: PEAS Specification & Multi-Attribute Utility Decision Agent
- Chapter 3: Uniform Cost Search (UCS) & Admissible A* Budget Allocation / Debt Payoff Search
- Chapter 4: Versioned Knowledge & Rule-Based Reasoning Engine with Conflict Resolution
- Chapter 5: Time-Aware Regression & Decision-Tree Spending Forecaster with Drift Detection
"""
from __future__ import annotations
import heapq
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_EVEN
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.tree import DecisionTreeRegressor
from sklearn.metrics import mean_absolute_error

PEAS_SPECIFICATION = {
    "agent_name": "IPFA Utility-Based Financial Decision Agent",
    "performance_measure": [
        "Budget feasibility (0 hard constraint violations)",
        "Essential obligations coverage ratio (target = 1.00)",
        "Savings goal velocity & debt interest reduction",
        "Zero unverified/fabricated balance claims (RULE-03)",
        "User-aligned multi-attribute utility score U(plan) in [0, 1]",
    ],
    "environment": {
        "observability": "Partially observable (manual entries + periodic bank sync with freshness TTL)",
        "determinism": "Deterministic accounting ledger; stochastic future expenses/income",
        "episodic_vs_sequential": "Sequential multi-period financial planning",
        "static_vs_dynamic": "Dynamic (transactions, provider states, and prices evolve over time)",
        "discrete_vs_continuous": "Continuous monetary quantities quantized to 0.01 ETB minor units",
        "agents": "Multi-agent (User, IPFA Orchestrator, External Bank/Payment Providers)",
    },
    "actuators": [
        "Structured budget allocation recommendations",
        "Deterministic rule-based risk alerts",
        "Draft payment staging (never autonomous execution per RULE-11)",
        "Bilingual (Amharic/English) grounded explanations",
    ],
    "sensors": [
        "Authenticated financial ledger & bank API adapters",
        "User profile, priorities, constraints & explicit consents",
        "Bilingual/code-switched natural-language prompts",
    ],
}

def evaluate_plan_utility(
    income: Decimal,
    essentials: Decimal,
    debt_payment: Decimal,
    savings: Decimal,
    discretionary: Decimal,
    weights: dict[str, float] | None = None,
) -> dict:
    w = weights or {"essentials": 0.45, "debt": 0.25, "savings": 0.20, "discretionary": 0.10}
    total_allocated = essentials + debt_payment + savings + discretionary
    if income <= Decimal("0.00"):
        return {"feasible": False, "utility": 0.0, "reason": "Income must be > 0 ETB"}
    if total_allocated > income:
        return {
            "feasible": False,
            "utility": 0.0,
            "reason": f"Infeasible allocation: {total_allocated} ETB exceeds income {income} ETB (RULE-05)",
        }

    ess_score = min(float(essentials / income) / 0.50, 1.0)
    debt_score = min(float(debt_payment / income) / 0.20, 1.0)
    sav_score = min(float(savings / income) / 0.20, 1.0)
    disc_score = max(0.0, 1.0 - abs(float(discretionary / income) - 0.10) / 0.20)

    utility = round(
        w.get("essentials", 0.45) * ess_score
        + w.get("debt", 0.25) * debt_score
        + w.get("savings", 0.20) * sav_score
        + w.get("discretionary", 0.10) * disc_score,
        4,
    )
    return {
        "feasible": True,
        "utility": utility,
        "components": {
            "essentials_score": round(ess_score, 4),
            "debt_score": round(debt_score, 4),
            "savings_score": round(sav_score, 4),
            "discretionary_score": round(disc_score, 4),
        },
        "weights_used": w,
        "unallocated_etb": str((income - total_allocated).quantize(Decimal("0.01"))),
    }

@dataclass(order=True)
class _SearchNode:
    priority: float
    g_cost: float
    state: tuple[int, ...] = field(compare=False)
    path: list[str] = field(compare=False)

def solve_budget_allocation_search(
    available_budget: Decimal,
    categories: list[dict],
    step_size: Decimal = Decimal("500.00"),
    algorithm: str = "astar",
) -> dict:
    if step_size <= 0:
        raise ValueError("step_size must be positive")

    n = len(categories)
    max_units = int((available_budget // step_size))
    min_units = [int((Decimal(str(c.get("min", 0))) + step_size - Decimal("0.01")) // step_size) for c in categories]
    cap_units = [int(Decimal(str(c.get("max", available_budget))) // step_size) for c in categories]
    weights = [float(c.get("priority", 0.5)) for c in categories]
    step_costs = [max(0.01, round(1.0 - min(max(w, 0.0), 0.99), 4)) for w in weights]
    min_unit_cost = min(step_costs) if step_costs else 0.01

    if sum(min_units) > max_units:
        deficit = (Decimal(sum(min_units)) - Decimal(max_units)) * step_size
        return {
            "feasible": False,
            "algorithm": algorithm,
            "reason": f"Mandatory minimum obligations exceed available budget by {deficit} ETB (RULE-05).",
        }

    def is_goal(state: tuple[int, ...]) -> bool:
        return sum(state) == max_units and all(state[i] >= min_units[i] for i in range(n))

    def heuristic(state: tuple[int, ...]) -> float:
        if algorithm.lower() == "ucs":
            return 0.0
        unmet_mandatory_steps = sum(max(0, min_units[i] - state[i]) for i in range(n))
        remaining_total_steps = max(0, max_units - sum(state))
        required_steps = max(unmet_mandatory_steps, remaining_total_steps)
        return round(required_steps * min_unit_cost, 6)

    start_state = tuple(0 for _ in range(n))
    frontier: list[_SearchNode] = []
    heapq.heappush(frontier, _SearchNode(heuristic(start_state), 0.0, start_state, []))
    best_g: dict[tuple[int, ...], float] = {start_state: 0.0}
    nodes_expanded = 0

    while frontier:
        current = heapq.heappop(frontier)
        nodes_expanded += 1

        if current.g_cost > best_g.get(current.state, float("inf")):
            continue

        if is_goal(current.state):
            allocations = {}
            for i, c in enumerate(categories):
                amt = (Decimal(current.state[i]) * step_size).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
                allocations[c["name"]] = str(amt)
            return {
                "feasible": True,
                "algorithm": algorithm.upper(),
                "optimal": True,
                "admissibility_proof": (
                    "UCS uses g >= 0; A* uses h(s) = max(unmet_min_steps, remaining_steps) * min_step_cost <= h*(s)."
                ),
                "total_cost": round(current.g_cost, 4),
                "nodes_expanded": nodes_expanded,
                "allocations_etb": allocations,
            }

        used_units = sum(current.state)
        if used_units >= max_units:
            continue

        for i in range(n):
            if current.state[i] < cap_units[i]:
                nxt = list(current.state)
                nxt[i] += 1
                nxt_tuple = tuple(nxt)
                new_g = round(current.g_cost + step_costs[i], 6)
                if new_g < best_g.get(nxt_tuple, float("inf")):
                    best_g[nxt_tuple] = new_g
                    f_val = round(new_g + heuristic(nxt_tuple), 6)
                    heapq.heappush(
                        frontier,
                        _SearchNode(f_val, new_g, nxt_tuple, current.path + [f"+{step_size} -> {categories[i]['name']}"]),
                    )

    return {
        "feasible": False,
        "algorithm": algorithm.upper(),
        "nodes_expanded": nodes_expanded,
        "reason": "No allocation satisfies category caps while fully allocating budget.",
    }

RULE_BASE_VERSION = "2026.12.1"

def evaluate_financial_rules(facts: dict) -> dict:
    income = Decimal(str(facts.get("monthly_income", "0")))
    expenses = Decimal(str(facts.get("monthly_expenses", "0")))
    debt_service = Decimal(str(facts.get("monthly_debt_payment", "0")))
    emergency_fund = Decimal(str(facts.get("emergency_fund_balance", "0")))
    is_stale = bool(facts.get("provider_data_stale", False))

    fired = []

    if is_stale:
        fired.append({
            "rule_id": "FIN-RULE-001",
            "priority": 100,
            "severity": "warning",
            "version": RULE_BASE_VERSION,
            "kind": "observed_state",
            "explanation_en": "Connected account data exceeds freshness threshold; refresh before making decisions (RULE-04).",
            "explanation_am": "የተገናኘው የባንክ መረጃ ጊዜው አልፎበታል፤ ውሳኔ ከመወሰንዎ በፊት መረጃውን ያድሱ።",
        })

    if income > 0 and expenses > income:
        deficit = expenses - income
        fired.append({
            "rule_id": "FIN-RULE-002",
            "priority": 95,
            "severity": "critical",
            "version": RULE_BASE_VERSION,
            "kind": "observed_fact",
            "trigger": {"income": str(income), "expenses": str(expenses), "deficit": str(deficit)},
            "explanation_en": f"Monthly expenses ({expenses} ETB) exceed income ({income} ETB) by {deficit} ETB.",
            "explanation_am": f"ወርሃዊ ወጪ ({expenses} ብር) ከገቢ ({income} ብር) በ {deficit} ብር በልጧል።",
        })

    if income > 0 and (debt_service / income) > Decimal("0.35"):
        ratio = ((debt_service / income) * Decimal("100")).quantize(Decimal("0.1"))
        fired.append({
            "rule_id": "FIN-RULE-003",
            "priority": 85,
            "severity": "high",
            "version": RULE_BASE_VERSION,
            "kind": "observed_fact",
            "trigger": {"debt_to_income_pct": str(ratio), "threshold_pct": "35.0"},
            "explanation_en": f"Debt-to-income ratio is {ratio}%, above the 35.0% prudence threshold.",
            "explanation_am": f"የብድር ክፍያ ከገቢዎ {ratio}% ደርሷል፤ ይህ ከ35.0% ገደብ በላይ ነው።",
        })

    if expenses > 0 and emergency_fund < (expenses * Decimal("3")):
        target_ef = (expenses * Decimal("3")).quantize(Decimal("0.01"))
        fired.append({
            "rule_id": "FIN-RULE-004",
            "priority": 70,
            "severity": "advisory",
            "version": RULE_BASE_VERSION,
            "kind": "observed_fact",
            "trigger": {"emergency_fund": str(emergency_fund), "recommended_3m": str(target_ef)},
            "explanation_en": f"Emergency buffer ({emergency_fund} ETB) is below 3 months of expenses ({target_ef} ETB).",
            "explanation_am": f"የድንገተኛ ጊዜ ተቀማጭ ({emergency_fund} ብር) ከ3 ወር ወጪ ({target_ef} ብር) በታች ነው።",
        })

    fired.sort(key=lambda r: r["priority"], reverse=True)
    return {
        "rule_base_version": RULE_BASE_VERSION,
        "conflict_resolution_strategy": "strict_priority_ordering",
        "fired_count": len(fired),
        "alerts": fired,
    }

def forecast_monthly_spending(
    monthly_series: list[float],
    model_type: str = "ridge",
    horizon_months: int = 1,
) -> dict:
    if len(monthly_series) < 6:
        return {
            "status": "suppressed_insufficient_data",
            "minimum_periods_required": 6,
            "available_periods": len(monthly_series),
            "disclaimer": "Insufficient historical periods for reliable statistical forecast (Section 7.4).",
        }

    arr = np.array(monthly_series, dtype=float)
    X, y = [], []
    for t in range(3, len(arr)):
        X.append([arr[t - 3], arr[t - 2], arr[t - 1], float(t)])
        y.append(arr[t])
    X = np.array(X)
    y = np.array(y)

    split_idx = max(1, len(X) - 2)
    X_train, y_train = X[:split_idx], y[:split_idx]
    X_test, y_test = X[split_idx:], y[split_idx:]

    if model_type == "decision_tree":
        model = DecisionTreeRegressor(max_depth=3, random_state=42)
        model_id = "ipfa-dt-regressor-v1.0"
    else:
        model = Ridge(alpha=1.0)
        model_id = "ipfa-ridge-regressor-v1.0"

    model.fit(X_train, y_train)
    test_preds = model.predict(X_test)
    model_mae = float(mean_absolute_error(y_test, test_preds))

    baseline_preds = np.mean(X_test[:, :3], axis=1)
    baseline_mae = float(mean_absolute_error(y_test, baseline_preds))

    hist_mean = float(np.mean(arr[:-2]))
    hist_std = float(np.std(arr[:-2])) + 1e-6
    recent_mean = float(np.mean(arr[-2:]))
    z_shift = abs(recent_mean - hist_mean) / hist_std
    drift_flagged = z_shift > 2.5

    window = list(arr[-3:])
    step_t = len(arr)
    forecasts = []
    margin = max(model_mae * 1.25, hist_std * 0.5)
    for h in range(1, horizon_months + 1):
        feat = np.array([[window[-3], window[-2], window[-1], float(step_t)]])
        pred = max(0.0, float(model.predict(feat)[0]))
        forecasts.append({
            "horizon_step": h,
            "estimated_etb": str(Decimal(str(round(pred, 2))).quantize(Decimal("0.01"))),
            "interval_low_etb": str(Decimal(str(round(max(0.0, pred - margin), 2))).quantize(Decimal("0.01"))),
            "interval_high_etb": str(Decimal(str(round(pred + margin, 2))).quantize(Decimal("0.01"))),
        })
        window.append(pred)
        step_t += 1

    return {
        "is_estimate": True,
        "guaranteed": False,
        "model_version": model_id,
        "split_strategy": "time_aware_temporal_holdout",
        "validation_metrics": {
            "model_mae_etb": round(model_mae, 2),
            "baseline_moving_avg_mae_etb": round(baseline_mae, 2),
            "beats_baseline": model_mae <= baseline_mae,
        },
        "drift_monitoring": {
            "drift_flagged": drift_flagged,
            "z_shift": round(z_shift, 3),
        },
        "forecasts": forecasts,
        "disclaimer": "Statistical estimate only; not a guaranteed financial outcome (RULE-07, RULE-24).",
    }
