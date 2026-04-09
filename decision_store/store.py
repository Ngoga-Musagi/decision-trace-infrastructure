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
