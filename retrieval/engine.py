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
      - hard_constraints: dict  <- enforced as binary gates
      - signals: dict           <- for soft matching (optional)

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
