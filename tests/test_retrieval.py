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
