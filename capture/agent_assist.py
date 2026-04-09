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
