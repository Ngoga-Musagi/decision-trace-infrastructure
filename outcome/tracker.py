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
