# SKILLS.md — Implementation Patterns: Decision Trace Infrastructure

> Reusable, tested patterns for every layer of the system.
> Copy these directly. Each skill maps to a corrected challenge from CLAUDE.md.

---

## Skill 1 — Append-Only Decision Store

Handles: storage, immutability, outcome appends, resolution appends.

```python
# decision_store/store.py
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

STORE_PATH = Path("decision_traces")
STORE_PATH.mkdir(exist_ok=True)


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_required_fields(trace: dict) -> list[str]:
    """Returns list of missing required fields."""
    required = [
        "decision_id", "decision_type", "decision_time",
        "trace_provenance", "trace_confidence",
        "decision_maker", "decision_subject",
        "options_considered", "signals_visible_at_time",
        "constraints", "capture", "commit", "access_control"
    ]
    return [f for f in required if f not in trace]


def save_trace(trace: dict) -> dict:
    """
    Save a decision trace. Immutable after creation.
    Returns the saved trace with stored_at timestamp.
    """
    missing = _validate_required_fields(trace)
    if missing:
        raise ValueError(f"Missing required fields: {missing}")

    trace = dict(trace)
    trace["stored_at"] = _now_utc()
    trace["outcome"] = trace.get("outcome", None)

    path = STORE_PATH / f"{trace['decision_id']}.json"
    if path.exists():
        raise ValueError(
            f"Trace {trace['decision_id']} already exists. "
            "Traces are immutable. Use append_outcome() or append_resolution()."
        )

    with open(path, "w") as f:
        json.dump(trace, f, indent=2)

    return trace


def append_outcome(parent_trace_id: str, outcome: dict, judgment_quality: str) -> dict:
    """
    Append an outcome record. Never mutates the original trace.
    judgment_quality: validated | overturned | mixed | pending
    """
    valid_qualities = {"validated", "overturned", "mixed", "pending"}
    if judgment_quality not in valid_qualities:
        raise ValueError(f"judgment_quality must be one of {valid_qualities}")

    outcome_record = {
        "trace_id": f"{parent_trace_id}_outcome_{uuid.uuid4().hex[:8]}",
        "parent_trace_id": parent_trace_id,
        "record_type": "outcome",
        "observed_at": _now_utc(),
        "outcome": outcome,
        "judgment_quality": judgment_quality,
        "stored_at": _now_utc()
    }

    path = STORE_PATH / f"{outcome_record['trace_id']}.json"
    with open(path, "w") as f:
        json.dump(outcome_record, f, indent=2)

    return outcome_record


def append_resolution(
    parent_trace_ids: list[str],
    conflicting_interpretations: list[dict],
    chosen_interpretation: str,
    resolution_rationale: str,
    resolved_by: str
) -> dict:
    """
    Record which interpretation was chosen when agents/humans disagreed.
    This IS a new decision trace — it captures the act of resolving ambiguity.
    """
    resolution_record = {
        "trace_id": f"resolution_{uuid.uuid4().hex[:12]}",
        "record_type": "resolution",
        "decision_time": _now_utc(),
        "parent_traces": parent_trace_ids,
        "conflicting_interpretations": conflicting_interpretations,
        "resolved_by": resolved_by,
        "chosen_interpretation": chosen_interpretation,
        "resolution_rationale": resolution_rationale,
        "stored_at": _now_utc()
    }

    path = STORE_PATH / f"{resolution_record['trace_id']}.json"
    with open(path, "w") as f:
        json.dump(resolution_record, f, indent=2)

    return resolution_record


def load_trace(trace_id: str) -> Optional[dict]:
    path = STORE_PATH / f"{trace_id}.json"
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f)


def load_all_traces(record_types: list[str] = None) -> list[dict]:
    """
    Load all traces, optionally filtered by record_type.
    record_types: None (all), or list like ["decision", "outcome", "resolution"]
    """
    traces = []
    for file in STORE_PATH.glob("*.json"):
        with open(file) as f:
            t = json.load(f)
        if record_types is None or t.get("record_type", "decision") in record_types:
            traces.append(t)
    return traces
```

---

## Skill 2 — Versioned Policy Registry

Handles: policy versioning, constraint type lookup, version-range queries.

```python
# decision_store/policy_registry.py
from datetime import date
from typing import Optional


POLICY_REGISTRY = {
    "credit_policy": [
        {
            "version": "v2.0",
            "valid_from": "2025-01-01",
            "valid_to": "2025-09-30",
            "hard_constraints": {
                "min_credit_score": 580,
                "jurisdiction": ["RW", "KE", "UG"]
            },
            "policy_constraints": {
                "max_auto_approval_score": 640,
                "approval_deadline_hours": 6
            },
            "soft_constraints": {
                "preferred_risk_band": "medium",
                "preferred_term_months_max": 36
            }
        },
        {
            "version": "v2.1",
            "valid_from": "2025-10-01",
            "valid_to": None,
            "hard_constraints": {
                "min_credit_score": 600,
                "jurisdiction": ["RW", "KE", "UG"]
            },
            "policy_constraints": {
                "max_auto_approval_score": 650,
                "approval_deadline_hours": 4
            },
            "soft_constraints": {
                "preferred_risk_band": "medium",
                "preferred_term_months_max": 24
            }
        }
    ],
    "deal_discount_policy": [
        {
            "version": "v1.0",
            "valid_from": "2025-01-01",
            "valid_to": None,
            "hard_constraints": {
                "max_discount_pct": 25,
                "requires_vp_approval_above_pct": 10
            },
            "policy_constraints": {
                "standard_discount_max_pct": 10
            },
            "soft_constraints": {
                "preferred_deal_size_min": 50000
            }
        }
    ]
}

CONSTRAINT_TYPE_MAP = {
    "min_credit_score": "hard",
    "jurisdiction": "hard",
    "max_discount_pct": "hard",
    "requires_vp_approval_above_pct": "hard",
    "max_auto_approval_score": "policy",
    "approval_deadline_hours": "temporal",
    "standard_discount_max_pct": "policy",
    "preferred_risk_band": "soft",
    "preferred_term_months_max": "soft",
    "preferred_deal_size_min": "soft"
}


def get_policy(policy_id: str, version: str) -> Optional[dict]:
    versions = POLICY_REGISTRY.get(policy_id, [])
    for v in versions:
        if v["version"] == version:
            return v
    return None


def get_active_policy(policy_id: str, on_date: str = None) -> Optional[dict]:
    """Get the policy version active on a given date (default: today)."""
    check_date = date.fromisoformat(on_date) if on_date else date.today()
    versions = POLICY_REGISTRY.get(policy_id, [])
    for v in reversed(versions):
        valid_from = date.fromisoformat(v["valid_from"])
        valid_to = date.fromisoformat(v["valid_to"]) if v["valid_to"] else date.max
        if valid_from <= check_date <= valid_to:
            return v
    return None


def version_distance(v1: str, v2: str) -> float:
    """
    Returns numeric distance between two semver-like versions.
    v2.0 -> v2.1 = 0.1, v2.0 -> v3.0 = 1.0
    """
    def parse(v):
        v = v.lstrip("v")
        parts = v.split(".")
        return tuple(int(p) for p in parts)

    try:
        p1, p2 = parse(v1), parse(v2)
        major_diff = abs(p1[0] - p2[0])
        minor_diff = abs(p1[1] - p2[1]) * 0.1 if len(p1) > 1 and len(p2) > 1 else 0
        return major_diff + minor_diff
    except Exception:
        return 1.0  # unknown versions are maximally distant
```

---

## Skill 3 — Constraint-Based Retrieval Engine

Handles: hard-gate filtering, weighted scoring, confidence weighting, outcome-aware retrieval.

```python
# retrieval/engine.py
from datetime import datetime, timezone
from decision_store.store import load_all_traces
from decision_store.policy_registry import version_distance, get_policy
import math


def recency_weight(decision_time_str: str, half_life_days: float = 180.0) -> float:
    """
    Exponential decay: a decision made today scores 1.0.
    A decision made half_life_days ago scores 0.5.
    """
    try:
        dt = datetime.fromisoformat(decision_time_str.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        age_days = (now - dt).days
        return math.exp(-math.log(2) * age_days / half_life_days)
    except Exception:
        return 0.1


def epistemic_quality_weight(quality: str) -> float:
    """Higher weight for traces captured closer to the actual decision moment."""
    weights = {
        "confirmed_at_decision_time": 1.0,
        "reconstructed_same_day": 0.8,
        "reconstructed_post_hoc": 0.5,
        "agent_inferred": 0.4
    }
    return weights.get(quality, 0.3)


def judgment_quality_weight(judgment_quality: str) -> float:
    """Boost traces whose outcomes were validated; penalize overturned decisions."""
    weights = {
        "validated": 1.2,
        "mixed": 0.9,
        "pending": 1.0,
        "overturned": 0.5
    }
    return weights.get(judgment_quality, 1.0)


def hard_constraints_match(candidate: dict, current_hard: dict) -> bool:
    """
    Hard constraints are binary gates.
    If ANY hard constraint doesn't match, the trace is excluded entirely.
    """
    candidate_constraints = candidate.get("constraints", {})
    for key, required_value in current_hard.items():
        candidate_value = candidate_constraints.get(key)
        if candidate_value is None:
            return False
        if isinstance(required_value, list):
            if candidate_value not in required_value:
                return False
        elif candidate_value != required_value:
            return False
    return True


def score_trace(candidate: dict, current_decision: dict, outcome_map: dict) -> float:
    """
    Score a candidate trace against the current decision context.

    Scoring weights:
      - 0.35 policy match (same policy_id + version proximity)
      - 0.25 recency
      - 0.20 epistemic quality (how reliably was the trace captured)
      - 0.20 outcome feedback (validated decisions score higher)

    Hard constraints are gates (not scores) — checked before this function is called.
    """
    constraints = candidate.get("constraints", {})
    provenance = candidate.get("trace_provenance", {})
    confidence = candidate.get("trace_confidence", {})

    policy_id_match = int(
        constraints.get("policy_id") == current_decision.get("policy_id")
    )
    version_dist = version_distance(
        constraints.get("policy_version", "v0.0"),
        current_decision.get("policy_version", "v0.0")
    )
    policy_score = policy_id_match * max(0.0, 1.0 - version_dist)

    recency_score = recency_weight(candidate.get("decision_time", "2020-01-01T00:00:00Z"))

    epist_quality = confidence.get("epistemic_quality", "agent_inferred")
    quality_score = epistemic_quality_weight(epist_quality)

    trace_id = candidate.get("decision_id", "")
    outcome_record = outcome_map.get(trace_id)
    jq = outcome_record.get("judgment_quality", "pending") if outcome_record else "pending"
    outcome_score = judgment_quality_weight(jq)

    raw_score = (
        0.35 * policy_score +
        0.25 * recency_score +
        0.20 * quality_score +
        0.20 * (outcome_score / 1.2)  # normalize outcome back to 0-1 range
    )

    confidence_overall = confidence.get("overall", 0.5)
    return raw_score * confidence_overall


def retrieve_similar_decisions(
    current_decision: dict,
    requesting_role: str = "analyst",
    top_k: int = 10
) -> list[dict]:
    """
    Main retrieval function.

    current_decision must include:
      - decision_type: str
      - policy_id: str
      - policy_version: str
      - hard_constraints: dict  ← enforced as binary gates
      - signals: dict           ← for soft matching (optional)

    Returns up to top_k traces, sorted by score descending,
    with fields redacted per requesting_role.
    """
    all_traces = load_all_traces(record_types=["decision"])
    outcome_records = load_all_traces(record_types=["outcome"])
    outcome_map = {o["parent_trace_id"]: o for o in outcome_records}

    candidates = []
    for trace in all_traces:
        if trace.get("decision_type") != current_decision["decision_type"]:
            continue

        if not hard_constraints_match(trace, current_decision.get("hard_constraints", {})):
            continue

        if not check_access(trace, requesting_role):
            continue

        score = score_trace(trace, current_decision, outcome_map)
        candidates.append((score, trace))

    candidates.sort(key=lambda x: x[0], reverse=True)
    top = candidates[:top_k]

    return [redact_fields(trace, requesting_role) for _, trace in top]


def check_access(trace: dict, requesting_role: str) -> bool:
    """Returns True if requesting_role can read this trace."""
    ac = trace.get("access_control", {})
    visibility = ac.get("visibility", "internal")

    if visibility == "public":
        return True
    if visibility == "internal":
        return True
    if visibility == "restricted":
        read_roles = ac.get("read_roles", [])
        return requesting_role in read_roles
    if visibility == "confidential":
        return requesting_role in ac.get("read_roles", [])
    return False


def redact_fields(trace: dict, requesting_role: str) -> dict:
    """Redact fields the requesting_role is not permitted to see."""
    import copy
    trace = copy.deepcopy(trace)
    ac = trace.get("access_control", {})
    redact_map = ac.get("redact_fields_for", {})
    fields_to_redact = redact_map.get(requesting_role, [])

    for field_path in fields_to_redact:
        parts = field_path.split(".")
        obj = trace
        for part in parts[:-1]:
            obj = obj.get(part, {})
        if parts[-1] in obj:
            obj[parts[-1]] = "[REDACTED]"

    return trace
```

---

## Skill 4 — Agent-Assisted Capture

Handles: reducing garbage-in by letting agents reconstruct rationale for human confirmation.

```python
# capture/agent_assist.py
from datetime import datetime, timezone


def reconstruct_rationale(
    decision_type: str,
    signals: dict,
    constraints: dict,
    commit: dict,
    policy: dict
) -> list[dict]:
    """
    Heuristic rationale reconstruction.
    In production, replace this with an LLM call to the Anthropic API.

    Returns a list of structured rationale factors for human confirmation.
    """
    factors = []
    decision = commit.get("decision", "")
    hard = policy.get("hard_constraints", {})
    policy_c = policy.get("policy_constraints", {})

    if decision == "approved":
        min_score = hard.get("min_credit_score", 0)
        actual_score = signals.get("credit_score", 0)
        if actual_score < min_score:
            factors.append({
                "factor": "credit_score_below_hard_minimum_exception",
                "weight": "primary",
                "evidence": f"score {actual_score} < minimum {min_score}"
            })
        elif actual_score < policy_c.get("max_auto_approval_score", 9999):
            factors.append({
                "factor": "credit_score_below_auto_approval_threshold",
                "weight": "primary",
                "evidence": f"score {actual_score} requires manual review"
            })

        risk_band = signals.get("risk_band", "")
        preferred = policy.get("soft_constraints", {}).get("preferred_risk_band", "")
        if risk_band != preferred:
            factors.append({
                "factor": f"risk_band_{risk_band}_outside_preferred_{preferred}",
                "weight": "secondary",
                "evidence": f"risk_band: {risk_band}, preferred: {preferred}"
            })

    elif decision == "rejected":
        min_score = hard.get("min_credit_score", 0)
        actual_score = signals.get("credit_score", 0)
        if actual_score < min_score:
            factors.append({
                "factor": "credit_score_below_hard_minimum",
                "weight": "primary",
                "evidence": f"score {actual_score} < minimum {min_score}"
            })

    if not factors:
        factors.append({
            "factor": "standard_policy_applied",
            "weight": "primary",
            "evidence": "no constraint violations detected"
        })

    return factors


def build_capture_block(
    method: str,
    reconstructed_factors: list[dict],
    freetext: str = "",
    confirmed_by_human: bool = True
) -> dict:
    """
    Build the capture block for a decision trace.
    If confirmed_by_human is True, method becomes 'agent_inferred_then_confirmed'.
    """
    if method == "agent_inferred" and confirmed_by_human:
        method = "agent_inferred_then_confirmed"

    return {
        "method": method,
        "rationale_structured": reconstructed_factors,
        "rationale_freetext": freetext
    }
```

---

## Skill 5 — Outcome Tracker

Handles: linking real-world outcomes back to decisions, closing the feedback loop.

```python
# outcome/tracker.py
from decision_store.store import append_outcome, load_trace, load_all_traces


JUDGMENT_MAP = {
    "loan_repaid_on_time": "validated",
    "loan_defaulted": "overturned",
    "loan_partially_repaid": "mixed",
    "deal_renewed": "validated",
    "deal_churned": "overturned",
    "hire_still_employed_12m": "validated",
    "hire_left_under_90d": "overturned"
}


def record_outcome(
    decision_id: str,
    outcome_status: str,
    outcome_details: dict
) -> dict:
    """
    Record an observed outcome for a past decision.
    Automatically infers judgment_quality from the outcome_status.
    """
    parent = load_trace(decision_id)
    if parent is None:
        raise ValueError(f"No trace found for decision_id: {decision_id}")

    judgment_quality = JUDGMENT_MAP.get(outcome_status, "pending")

    outcome = {
        "status": outcome_status,
        **outcome_details
    }

    return append_outcome(decision_id, outcome, judgment_quality)


def get_outcome_stats(decision_type: str) -> dict:
    """
    Summarise outcome quality for a given decision type.
    Useful for showing whether judgment is improving over time.
    """
    outcomes = load_all_traces(record_types=["outcome"])
    decisions = {t["decision_id"]: t for t in load_all_traces(record_types=["decision"])}

    relevant_outcomes = []
    for o in outcomes:
        parent = decisions.get(o.get("parent_trace_id", ""))
        if parent and parent.get("decision_type") == decision_type:
            relevant_outcomes.append(o)

    counts = {"validated": 0, "overturned": 0, "mixed": 0, "pending": 0}
    for o in relevant_outcomes:
        jq = o.get("judgment_quality", "pending")
        counts[jq] = counts.get(jq, 0) + 1

    total = len(relevant_outcomes)
    return {
        "decision_type": decision_type,
        "total_with_outcomes": total,
        "counts": counts,
        "validation_rate": round(counts["validated"] / total, 2) if total > 0 else None
    }
```

---

## Skill 6 — Neo4j Graph Index Projection

Handles: building the derived graph index from the append-only store. Never the source of truth.

### Why Neo4j over SQL for This Use Case

The core query is: *"Find all decisions that were exceptions to policy v2.1, where the precedent they referenced was itself an exception, and that precedent had a validated outcome."*

**In SQL:**
```sql
-- 3-hop join — expensive and brittle
SELECT d1.*
FROM decisions d1
JOIN decisions d2 ON d1.precedent_ref = d2.decision_id
JOIN decisions d3 ON d2.precedent_ref = d3.decision_id
JOIN outcomes o ON d3.decision_id = o.parent_trace_id
WHERE d1.policy_version = 'v2.1'
  AND d1.is_exception = true
  AND d2.is_exception = true
  AND o.judgment_quality = 'validated';
```
- Each hop is a full join scan
- Performance degrades O(n³) as trace volume grows
- Schema changes require new join columns
- Adding a 4th hop requires rewriting the query

**In Cypher (Neo4j):**
```cypher
MATCH (d1:Decision)-[:REFERENCES]->(d2:Decision)-[:REFERENCES]->(d3:Decision)
      -[:LED_TO]->(o:Outcome)
WHERE d1.policy_version = 'v2.1'
  AND d1.is_exception = true
  AND d2.is_exception = true
  AND o.judgment_quality = 'validated'
RETURN d1, d2, d3, o
```
- Traversal is O(log n) on indexed properties
- Adding hops is additive, not multiplicative
- Schema changes don't require query rewrites

### Graph Schema

```
Nodes:
  (:Decision {decision_id, decision_type, decision_time, policy_id, policy_version, outcome_decision})
  (:Actor {actor_id, role, authority_level})
  (:Policy {policy_id, version, valid_from, valid_to})
  (:Entity {entity_id, entity_type})
  (:Outcome {trace_id, judgment_quality, outcome_status})

Edges:
  (:Decision)-[:MADE_BY]->(:Actor)
  (:Decision)-[:MADE_UNDER]->(:Policy)
  (:Decision)-[:CONCERNS]->(:Entity)
  (:Decision)-[:REFERENCES]->(:Decision)
  (:Decision)-[:LED_TO]->(:Outcome)
  (:Decision)-[:OVERRIDES]->(:Policy)  -- for exception decisions
```

### Graph Index Builder

```python
# retrieval/graph_index.py
# Requires: pip install neo4j

from neo4j import GraphDatabase
from decision_store.store import load_all_traces
import os

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")


def get_driver():
    return GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))


def rebuild_graph():
    """
    Rebuild the entire graph index from the append-only store.
    Call this on startup and after every trace append.
    Safe to run multiple times — uses MERGE to avoid duplicates.
    """
    traces = load_all_traces(record_types=["decision"])
    outcomes = load_all_traces(record_types=["outcome"])
    outcome_map = {o["parent_trace_id"]: o for o in outcomes}

    driver = get_driver()
    with driver.session() as session:
        _create_constraints(session)
        for trace in traces:
            _upsert_decision_node(session, trace, outcome_map.get(trace["decision_id"]))
        for trace in traces:
            _upsert_edges(session, trace)
    driver.close()
    print(f"Graph rebuilt: {len(traces)} decision nodes.")


def _create_constraints(session):
    session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (d:Decision) REQUIRE d.decision_id IS UNIQUE")
    session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (a:Actor) REQUIRE a.actor_id IS UNIQUE")
    session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (p:Policy) REQUIRE (p.policy_id, p.version) IS NODE KEY")
    session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (e:Entity) REQUIRE e.entity_id IS UNIQUE")


def _upsert_decision_node(session, trace: dict, outcome_record=None):
    is_exception = any(
        c.get("status") == "chosen" and c.get("option") not in ["approve", "standard_approval"]
        for c in trace.get("options_considered", [])
    )
    jq = outcome_record.get("judgment_quality") if outcome_record else None

    session.run("""
        MERGE (d:Decision {decision_id: $decision_id})
        SET d.decision_type = $decision_type,
            d.decision_time = $decision_time,
            d.policy_id = $policy_id,
            d.policy_version = $policy_version,
            d.outcome_decision = $outcome_decision,
            d.is_exception = $is_exception,
            d.judgment_quality = $judgment_quality,
            d.epistemic_quality = $epistemic_quality

        MERGE (a:Actor {actor_id: $actor_id})
        SET a.role = $role, a.authority_level = $authority_level

        MERGE (p:Policy {policy_id: $policy_id, version: $policy_version})

        MERGE (e:Entity {entity_id: $entity_id})
        SET e.entity_type = $entity_type

        MERGE (d)-[:MADE_BY]->(a)
        MERGE (d)-[:MADE_UNDER]->(p)
        MERGE (d)-[:CONCERNS]->(e)
    """, {
        "decision_id": trace["decision_id"],
        "decision_type": trace.get("decision_type"),
        "decision_time": trace.get("decision_time"),
        "policy_id": trace.get("constraints", {}).get("policy_id"),
        "policy_version": trace.get("constraints", {}).get("policy_version"),
        "outcome_decision": trace.get("commit", {}).get("decision"),
        "is_exception": is_exception,
        "judgment_quality": jq,
        "epistemic_quality": trace.get("trace_confidence", {}).get("epistemic_quality"),
        "actor_id": trace.get("decision_maker", {}).get("actor_id"),
        "role": trace.get("decision_maker", {}).get("role"),
        "authority_level": trace.get("decision_maker", {}).get("authority_level"),
        "entity_id": trace.get("decision_subject", {}).get("entity_id"),
        "entity_type": trace.get("decision_subject", {}).get("entity_type")
    })


def _upsert_edges(session, trace: dict):
    for ref_id in trace.get("precedent_references", []):
        session.run("""
            MATCH (d1:Decision {decision_id: $d1})
            MATCH (d2:Decision {decision_id: $d2})
            MERGE (d1)-[:REFERENCES]->(d2)
        """, {"d1": trace["decision_id"], "d2": ref_id})


def query_precedent_chain(decision_id: str, max_hops: int = 3) -> list[dict]:
    """
    Find the full precedent chain for a given decision.
    This is the query that justifies Neo4j over SQL.
    """
    driver = get_driver()
    with driver.session() as session:
        result = session.run(f"""
            MATCH path = (d:Decision {{decision_id: $decision_id}})
                         -[:REFERENCES*1..{max_hops}]->(ancestor:Decision)
            RETURN [node in nodes(path) | node.decision_id] AS chain,
                   length(path) AS hops,
                   last(nodes(path)).judgment_quality AS ancestor_quality
            ORDER BY hops
        """, {"decision_id": decision_id})
        return [record.data() for record in result]


def query_validated_exceptions(policy_id: str, policy_version: str) -> list[dict]:
    """
    Find all exception decisions under a given policy that had validated outcomes.
    This is a 2-hop query: Decision -> Outcome (with is_exception filter).
    """
    driver = get_driver()
    with driver.session() as session:
        result = session.run("""
            MATCH (d:Decision)-[:LED_TO]->(o:Outcome)
            WHERE d.policy_id = $policy_id
              AND d.policy_version = $policy_version
              AND d.is_exception = true
              AND o.judgment_quality = 'validated'
            RETURN d.decision_id AS decision_id,
                   d.decision_time AS decision_time,
                   d.outcome_decision AS outcome,
                   o.judgment_quality AS quality
            ORDER BY d.decision_time DESC
        """, {"policy_id": policy_id, "policy_version": policy_version})
        return [record.data() for record in result]
```

---

## Skill 7 — FastAPI Decision Boundary Endpoints

Handles: the HTTP layer for capturing decisions and querying context.

```python
# capture/api.py
from fastapi import FastAPI, HTTPException, Header
from typing import Optional
import uuid
from datetime import datetime, timezone

from decision_store.store import save_trace, load_trace
from retrieval.engine import retrieve_similar_decisions
from capture.agent_assist import reconstruct_rationale, build_capture_block
from decision_store.policy_registry import get_active_policy
from retrieval.graph_index import rebuild_graph
from outcome.tracker import record_outcome

app = FastAPI(title="Decision Trace Infrastructure")


@app.post("/decision/context")
def get_context(payload: dict, x_role: str = Header(default="analyst")):
    """
    Given a current decision context, retrieve relevant past decision traces.
    Called BEFORE the decision is made.
    """
    required = ["decision_type", "policy_id", "policy_version"]
    missing = [f for f in required if f not in payload]
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing fields: {missing}")

    results = retrieve_similar_decisions(
        current_decision=payload,
        requesting_role=x_role,
        top_k=payload.get("top_k", 10)
    )
    return {"similar_decisions": results, "count": len(results)}


@app.post("/decision/capture")
def capture_decision(payload: dict):
    """
    Capture a decision trace after a decision is made.
    Optionally uses agent-assisted rationale reconstruction.
    """
    decision_id = payload.get("decision_id") or f"{payload.get('decision_type', 'decision')}_{uuid.uuid4().hex[:8]}"
    payload["decision_id"] = decision_id

    policy = get_active_policy(
        payload.get("constraints", {}).get("policy_id", ""),
        payload.get("decision_time", datetime.now(timezone.utc).isoformat())[:10]
    )

    if policy and "capture" not in payload:
        factors = reconstruct_rationale(
            decision_type=payload.get("decision_type", ""),
            signals=payload.get("signals_visible_at_time", {}),
            constraints=payload.get("constraints", {}),
            commit=payload.get("commit", {}),
            policy=policy
        )
        payload["capture"] = build_capture_block(
            method="agent_inferred",
            reconstructed_factors=factors,
            confirmed_by_human=False
        )

    try:
        saved = save_trace(payload)
        rebuild_graph()
        return {"status": "captured", "decision_id": saved["decision_id"]}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/decision/outcome")
def record_decision_outcome(payload: dict):
    """Record a real-world outcome for a past decision."""
    decision_id = payload.get("decision_id")
    outcome_status = payload.get("outcome_status")
    outcome_details = payload.get("outcome_details", {})

    if not decision_id or not outcome_status:
        raise HTTPException(status_code=400, detail="decision_id and outcome_status required")

    try:
        result = record_outcome(decision_id, outcome_status, outcome_details)
        rebuild_graph()
        return {"status": "outcome_recorded", "trace_id": result["trace_id"]}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/decision/{decision_id}")
def get_decision(decision_id: str, x_role: str = Header(default="analyst")):
    """Retrieve a specific decision trace."""
    trace = load_trace(decision_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Decision trace not found")
    return trace
```

---

## Quick Reference — Scoring Weights

| Component | Weight | Notes |
|---|---|---|
| Policy match | 0.35 | Same policy_id + version proximity |
| Recency | 0.25 | Exponential decay, 180-day half-life |
| Epistemic quality | 0.20 | confirmed_at_decision_time = 1.0 |
| Outcome quality | 0.20 | validated = 1.2x multiplier |
| Confidence overall | multiplier | Applied as final multiplier |
| Hard constraints | gate | Exclude entirely if not matched |

## Quick Reference — Epistemic Quality Weights

| Quality | Weight |
|---|---|
| confirmed_at_decision_time | 1.0 |
| reconstructed_same_day | 0.8 |
| reconstructed_post_hoc | 0.5 |
| agent_inferred | 0.4 |

## Quick Reference — Judgment Quality Weights

| Quality | Multiplier |
|---|---|
| validated | 1.2 |
| pending | 1.0 |
| mixed | 0.9 |
| overturned | 0.5 |
