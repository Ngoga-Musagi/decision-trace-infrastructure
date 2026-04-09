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
