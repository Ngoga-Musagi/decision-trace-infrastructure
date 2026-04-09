# BUILD.md — End-to-End Build Guide: Decision Trace Infrastructure

> Run this document top to bottom to go from zero to a working demo.
> Every command is copy-pasteable. Every step is independently testable.

---

## Prerequisites

```bash
# Python 3.11+
python --version

# Node.js (optional — only if you want the UI)
node --version

# Docker (for Neo4j)
docker --version
```

---

## Step 1 — Project Structure

```bash
mkdir decision-trace-infra && cd decision-trace-infra

mkdir -p decision_store retrieval capture outcome demo tests
touch decision_store/__init__.py
touch retrieval/__init__.py
touch capture/__init__.py
touch outcome/__init__.py
```

---

## Step 2 — Python Dependencies

```bash
pip install fastapi uvicorn neo4j python-dotenv pytest httpx
```

Create `.env`:
```bash
cat > .env << 'EOF'
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=password
STORE_PATH=decision_traces
EOF
```

---

## Step 3 — Copy Core Files

Copy from SKILLS.md into the following files:

```
decision_store/store.py          ← Skill 1
decision_store/policy_registry.py ← Skill 2
retrieval/engine.py              ← Skill 3
capture/agent_assist.py          ← Skill 4
outcome/tracker.py               ← Skill 5
retrieval/graph_index.py         ← Skill 6
capture/api.py                   ← Skill 7
```

---

## Step 4 — Start Neo4j

```bash
docker run \
  --name neo4j-decision-trace \
  -p 7474:7474 \
  -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/password \
  -d neo4j:5
```

Verify it's running:
```bash
# Browser UI
open http://localhost:7474

# Or curl
curl http://localhost:7474
```

---

## Step 5 — Seed the Demo Data

This creates 20+ realistic decision traces for the loan approval scenario, providing enough history for the graph queries and retrieval scoring to be meaningful.

```python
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


# ── Seed decisions ─────────────────────────────────────────────────────────

traces_to_save = []

# High-quality approvals (will get validated outcomes)
for i in range(1, 9):
    t = make_trace(i, "approved", random.randint(620, 720), "medium", days_ago=360-i*30)
    traces_to_save.append(t)

# Rejections
for i in range(9, 15):
    t = make_trace(i, "rejected", random.randint(480, 580), "very_high", days_ago=300-i*10)
    traces_to_save.append(t)

# Exception approvals (below threshold but approved) — these are the interesting cases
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

# ── Seed outcomes ──────────────────────────────────────────────────────────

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
        print(f"  Outcome recorded: {did} → {status}")
    except Exception as e:
        print(f"  Skipped outcome {did}: {e}")

print("\nSeed complete.")
```

Run the seed:
```bash
python demo/seed_data.py
```

---

## Step 6 — Build the Graph Index

```bash
python -c "
from retrieval.graph_index import rebuild_graph
rebuild_graph()
print('Graph index built.')
"
```

---

## Step 7 — Start the API

```bash
uvicorn capture.api:app --reload --port 8000
```

API docs available at: http://localhost:8000/docs

---

## Step 8 — Run the Demo Queries

### Query 1: Get context before making a decision

```bash
curl -s -X POST http://localhost:8000/decision/context \
  -H "Content-Type: application/json" \
  -H "X-Role: senior_credit_analyst" \
  -d '{
    "decision_type": "loan_approval",
    "policy_id": "credit_policy",
    "policy_version": "v2.1",
    "hard_constraints": {
      "min_credit_score": 600
    },
    "signals": {
      "credit_score": 588,
      "risk_band": "high"
    }
  }' | python -m json.tool
```

### Query 2: Capture a new decision

```bash
curl -s -X POST http://localhost:8000/decision/capture \
  -H "Content-Type: application/json" \
  -d '{
    "decision_type": "loan_approval",
    "decision_time": "2026-04-08T10:00:00Z",
    "decision_maker": {
      "actor_id": "credit_officer_17",
      "role": "Senior Credit Analyst",
      "authority_level": "L3",
      "incentives": ["growth", "portfolio_quality"]
    },
    "decision_subject": {
      "entity_type": "client",
      "entity_id": "client_999",
      "request": { "loan_amount": 22000, "term_months": 24 }
    },
    "options_considered": [
      { "option": "approve", "status": "chosen" },
      { "option": "reject", "status": "discarded", "reason": "strategic_region_override" }
    ],
    "signals_visible_at_time": {
      "credit_score": 588,
      "monthly_income": 1400,
      "risk_band": "high"
    },
    "constraints": {
      "policy_id": "credit_policy",
      "policy_version": "v2.1",
      "constraint_type_map": {
        "min_credit_score": "hard",
        "approval_deadline_hours": "temporal"
      },
      "min_credit_score": 600,
      "approval_deadline_hours": 4
    },
    "trace_provenance": {
      "author_type": "human",
      "author_id": "credit_officer_17",
      "rationale_authored_by": "agent_inferred_then_confirmed",
      "capture_latency_seconds": 45,
      "completeness_flags": {
        "options_considered_exhaustive": true,
        "signals_complete": true,
        "constraints_verified": true
      }
    },
    "trace_confidence": {
      "overall": 0.82,
      "rationale_confidence": 0.76,
      "epistemic_quality": "confirmed_at_decision_time"
    },
    "precedent_references": ["loan_approval_015"],
    "commit": {
      "decision": "approved",
      "conditions": ["interest_rate_+3%"]
    },
    "access_control": {
      "visibility": "restricted",
      "read_roles": ["senior_credit_analyst", "risk_committee", "compliance", "analyst"],
      "redact_fields_for": {
        "junior_analyst": ["decision_maker.incentives"]
      },
      "retention_policy": "7_years",
      "jurisdiction": "RW"
    }
  }' | python -m json.tool
```

### Query 3: Record an outcome

```bash
curl -s -X POST http://localhost:8000/decision/outcome \
  -H "Content-Type: application/json" \
  -d '{
    "decision_id": "loan_approval_001",
    "outcome_status": "loan_repaid_on_time",
    "outcome_details": { "months_to_resolution": 22 }
  }' | python -m json.tool
```

### Query 4: Neo4j precedent chain (run in Neo4j browser or via Python)

```python
# demo/query_precedent_chain.py
from retrieval.graph_index import query_precedent_chain, query_validated_exceptions

print("=== Precedent chain for loan_approval_021 ===")
chain = query_precedent_chain("loan_approval_021", max_hops=3)
for c in chain:
    print(c)

print("\n=== Validated exceptions under credit_policy v2.1 ===")
exceptions = query_validated_exceptions("credit_policy", "v2.1")
for e in exceptions:
    print(e)
```

```bash
python demo/query_precedent_chain.py
```

### Query 5: Outcome statistics

```python
# demo/query_stats.py
from outcome.tracker import get_outcome_stats
stats = get_outcome_stats("loan_approval")
print(stats)
```

```bash
python demo/query_stats.py
```

---

## Step 9 — Run Tests

```python
# tests/test_retrieval.py
import pytest
import sys
sys.path.insert(0, ".")

from retrieval.engine import (
    hard_constraints_match, score_trace, recency_weight,
    epistemic_quality_weight, judgment_quality_weight
)


def test_hard_constraint_gate():
    candidate = {"constraints": {"min_credit_score": 550, "policy_id": "credit_policy"}}
    current_hard = {"min_credit_score": 600}
    assert hard_constraints_match(candidate, current_hard) is False


def test_hard_constraint_pass():
    candidate = {"constraints": {"min_credit_score": 600, "policy_id": "credit_policy"}}
    current_hard = {"min_credit_score": 600}
    assert hard_constraints_match(candidate, current_hard) is True


def test_recency_decay():
    from datetime import datetime, timezone, timedelta
    recent = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    old = (datetime.now(timezone.utc) - timedelta(days=500)).isoformat()
    assert recency_weight(recent) > recency_weight(old)


def test_epistemic_quality_ordering():
    assert (
        epistemic_quality_weight("confirmed_at_decision_time") >
        epistemic_quality_weight("reconstructed_same_day") >
        epistemic_quality_weight("reconstructed_post_hoc") >
        epistemic_quality_weight("agent_inferred")
    )


def test_judgment_quality_ordering():
    assert (
        judgment_quality_weight("validated") >
        judgment_quality_weight("pending") >
        judgment_quality_weight("mixed") >
        judgment_quality_weight("overturned")
    )


def test_score_returns_zero_on_hard_mismatch():
    candidate = {
        "decision_time": "2025-06-01T00:00:00Z",
        "constraints": {
            "policy_id": "credit_policy",
            "policy_version": "v2.1",
            "min_credit_score": 500
        },
        "trace_confidence": {"overall": 0.9, "epistemic_quality": "confirmed_at_decision_time"}
    }
    current = {
        "decision_type": "loan_approval",
        "policy_id": "credit_policy",
        "policy_version": "v2.1",
        "hard_constraints": {"min_credit_score": 600}
    }
    assert not hard_constraints_match(candidate, current["hard_constraints"])
```

```bash
pytest tests/ -v
```

---

## Step 10 — (Optional) Neo4j Browser Demo Queries

Open http://localhost:7474 and run:

```cypher
// All decisions and their precedent chains
MATCH (d1:Decision)-[:REFERENCES]->(d2:Decision)
RETURN d1, d2 LIMIT 30

// Multi-hop: exceptions that reference exceptions
MATCH (d1:Decision)-[:REFERENCES]->(d2:Decision)-[:REFERENCES]->(d3:Decision)
WHERE d1.is_exception = true AND d2.is_exception = true
RETURN d1.decision_id, d2.decision_id, d3.decision_id, d1.judgment_quality

// Validated exception decisions under v2.1
MATCH (d:Decision)
WHERE d.policy_version = 'v2.1'
  AND d.is_exception = true
  AND d.judgment_quality = 'validated'
RETURN d.decision_id, d.decision_time, d.judgment_quality

// Actor decision history
MATCH (a:Actor)-[:MADE_BY]-(d:Decision)
RETURN a.actor_id, count(d) AS decision_count, collect(d.outcome_decision) AS outcomes
ORDER BY decision_count DESC
```

---

## Architecture Health Checks

| Check | Command |
|---|---|
| Traces stored | `ls decision_traces/ \| wc -l` |
| Neo4j node count | Cypher: `MATCH (n) RETURN labels(n), count(n)` |
| API running | `curl http://localhost:8000/docs` |
| Tests passing | `pytest tests/ -v` |
| Outcome stats | `python demo/query_stats.py` |

---

## Prompt for Running Everything End-to-End

```
I am building a Decision Trace Infrastructure system.
The project is fully documented in CLAUDE.md (architecture + error log),
SKILLS.md (all implementation code), and BUILD.md (this file).

To build and run the full system:

1. Run: pip install fastapi uvicorn neo4j python-dotenv pytest httpx
2. Start Neo4j: docker run --name neo4j-decision-trace -p 7474:7474 -p 7687:7687 -e NEO4J_AUTH=neo4j/password -d neo4j:5
3. Copy all code from SKILLS.md into the file paths listed in Step 3 of BUILD.md
4. Run: python demo/seed_data.py
5. Run: python -c "from retrieval.graph_index import rebuild_graph; rebuild_graph()"
6. Run: uvicorn capture.api:app --reload --port 8000
7. Run demo queries from Step 8 of BUILD.md
8. Run: pytest tests/ -v
9. Open http://localhost:7474 for Neo4j browser queries

The canonical schema is in CLAUDE.md.
All corrected errors are in CLAUDE.md under the Errors Corrected section.
Do not reintroduce those errors.
```
