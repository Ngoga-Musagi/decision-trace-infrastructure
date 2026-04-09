# demo/seed_data.py
import sys
sys.path.insert(0, ".")

from decision_store.store import save_trace, append_outcome
from datetime import datetime, timezone, timedelta
import random

random.seed(42)

POLICY_ID = "credit_policy"
POLICY_VERSION = "v2.1"

def make_trace(n: int, decision: str, credit_score: int, risk_band: str,
               days_ago: int, is_exception: bool = False,
               precedent_refs: list = None) -> dict:
    dt = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
    trace = {
        "decision_id": f"loan_approval_{n:03d}",
        "decision_type": "loan_approval",
        "decision_time": dt,

        "trace_provenance": {
            "author_type": "human",
            "author_id": f"credit_officer_{(n % 5) + 10}",
            "rationale_authored_by": "agent_inferred_then_confirmed",
            "capture_latency_seconds": random.randint(15, 120),
            "completeness_flags": {
                "options_considered_exhaustive": True,
                "signals_complete": True,
                "constraints_verified": True
            }
        },

        "trace_confidence": {
            "overall": round(random.uniform(0.65, 0.95), 2),
            "rationale_confidence": round(random.uniform(0.60, 0.90), 2),
            "epistemic_quality": "confirmed_at_decision_time"
        },

        "decision_maker": {
            "actor_id": f"credit_officer_{(n % 5) + 10}",
            "role": "Senior Credit Analyst" if (n % 3 == 0) else "Credit Analyst",
            "authority_level": "L3" if (n % 3 == 0) else "L2",
            "incentives": ["portfolio_quality", "growth"]
        },

        "decision_subject": {
            "entity_type": "client",
            "entity_id": f"client_{800 + n}",
            "request": {
                "loan_amount": random.randint(10000, 50000),
                "term_months": random.choice([12, 24, 36])
            }
        },

        "options_considered": [
            {"option": "approve", "status": "chosen" if decision == "approved" else "discarded",
             "reason": None if decision == "approved" else "policy_compliance"},
            {"option": "reject", "status": "chosen" if decision == "rejected" else "discarded",
             "reason": None if decision == "rejected" else "client_qualified"},
            {"option": "manual_review", "status": "discarded", "reason": "deadline_pressure"}
        ],

        "signals_visible_at_time": {
            "credit_score": credit_score,
            "monthly_income": random.randint(800, 3000),
            "existing_loans": random.randint(0, 3),
            "risk_band": risk_band
        },

        "constraints": {
            "policy_id": POLICY_ID,
            "policy_version": POLICY_VERSION,
            "constraint_type_map": {
                "min_credit_score": "hard",
                "approval_deadline_hours": "temporal",
                "max_auto_approval_score": "policy"
            },
            "approval_deadline_hours": 4,
            "max_auto_approval_score": 650,
            "min_credit_score": 600
        },

        "capture": {
            "method": "agent_inferred_then_confirmed",
            "rationale_structured": [
                {"factor": "credit_score_assessment", "weight": "primary",
                 "evidence": f"score {credit_score}"},
                {"factor": "risk_band_evaluation", "weight": "secondary",
                 "evidence": f"band: {risk_band}"}
            ],
            "rationale_freetext": f"Standard {'exception' if is_exception else 'policy'} assessment."
        },

        "precedent_references": precedent_refs or [],

        "commit": {
            "decision": decision,
            "conditions": ["interest_rate_+3%"] if (decision == "approved" and is_exception) else []
        },

        "access_control": {
            "visibility": "restricted",
            "read_roles": ["senior_credit_analyst", "risk_committee", "compliance", "analyst"],
            "redact_fields_for": {
                "junior_analyst": ["decision_maker.incentives"]
            },
            "retention_policy": "7_years",
            "jurisdiction": "RW"
        },

        "outcome": None
    }
    return trace


# -- Seed decisions ---------------------------------------------------------------

traces_to_save = []

# High-quality approvals (will get validated outcomes)
for i in range(1, 9):
    t = make_trace(i, "approved", random.randint(620, 720), "medium", days_ago=360-i*30)
    traces_to_save.append(t)

# Rejections
for i in range(9, 15):
    t = make_trace(i, "rejected", random.randint(480, 580), "very_high", days_ago=300-i*10)
    traces_to_save.append(t)

# Exception approvals (below threshold but approved) -- these are the interesting cases
exception_trace_ids = []
for i in range(15, 21):
    precedents = [f"loan_approval_{random.randint(1, 8):03d}"]
    t = make_trace(i, "approved", random.randint(575, 599), "high",
                   days_ago=200-i*5, is_exception=True, precedent_refs=precedents)
    traces_to_save.append(t)
    exception_trace_ids.append(t["decision_id"])

# Second-order exceptions (exceptions that reference earlier exceptions)
for i in range(21, 25):
    precedents = [random.choice(exception_trace_ids)]
    t = make_trace(i, "approved", random.randint(570, 594), "high",
                   days_ago=100-i, is_exception=True, precedent_refs=precedents)
    traces_to_save.append(t)

# Save all
for t in traces_to_save:
    try:
        save_trace(t)
        print(f"  Saved: {t['decision_id']}")
    except ValueError as e:
        print(f"  Skipped {t['decision_id']}: {e}")

print(f"\nSaved {len(traces_to_save)} traces.")

# -- Seed outcomes ----------------------------------------------------------------

outcomes = [
    ("loan_approval_001", "loan_repaid_on_time", {"months_to_resolution": 24}),
    ("loan_approval_002", "loan_repaid_on_time", {"months_to_resolution": 22}),
    ("loan_approval_003", "loan_defaulted", {"months_to_resolution": 6}),
    ("loan_approval_004", "loan_repaid_on_time", {"months_to_resolution": 18}),
    ("loan_approval_005", "loan_repaid_on_time", {"months_to_resolution": 24}),
    ("loan_approval_015", "loan_repaid_on_time", {"months_to_resolution": 20, "note": "exception validated"}),
    ("loan_approval_016", "loan_defaulted", {"months_to_resolution": 4, "note": "exception overturned"}),
    ("loan_approval_017", "loan_partially_repaid", {"months_to_resolution": 15}),
]

for did, status, details in outcomes:
    try:
        append_outcome(did, details | {"status": status},
                       judgment_quality={
                           "loan_repaid_on_time": "validated",
                           "loan_defaulted": "overturned",
                           "loan_partially_repaid": "mixed"
                       }[status])
        print(f"  Outcome recorded: {did} -> {status}")
    except Exception as e:
        print(f"  Skipped outcome {did}: {e}")

print("\nSeed complete.")
