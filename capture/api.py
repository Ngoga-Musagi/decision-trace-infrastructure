# capture/api.py
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from typing import Optional
import uuid
from datetime import datetime, timezone

from decision_store.store import save_trace, load_trace, load_all_traces
from retrieval.engine import retrieve_similar_decisions
from capture.agent_assist import reconstruct_rationale, build_capture_block
from decision_store.policy_registry import get_active_policy, POLICY_REGISTRY
from retrieval.graph_index import rebuild_graph, query_precedent_chain
from outcome.tracker import record_outcome, get_outcome_stats

app = FastAPI(title="Decision Trace Infrastructure")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/ui", StaticFiles(directory="frontend", html=True), name="frontend")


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


@app.get("/decisions")
def list_decisions():
    """List all decision traces (summary view)."""
    traces = load_all_traces(record_types=["decision"])
    summaries = []
    for t in sorted(traces, key=lambda x: x.get("decision_time", ""), reverse=True):
        summaries.append({
            "decision_id": t["decision_id"],
            "decision_type": t.get("decision_type"),
            "decision_time": t.get("decision_time"),
            "decision": t.get("commit", {}).get("decision"),
            "actor": t.get("decision_maker", {}).get("actor_id"),
            "entity": t.get("decision_subject", {}).get("entity_id"),
            "credit_score": t.get("signals_visible_at_time", {}).get("credit_score"),
            "risk_band": t.get("signals_visible_at_time", {}).get("risk_band"),
            "confidence": t.get("trace_confidence", {}).get("overall"),
            "precedent_references": t.get("precedent_references", []),
        })
    return {"decisions": summaries, "count": len(summaries)}


@app.get("/outcomes")
def list_outcomes():
    """List all outcome records."""
    outcomes = load_all_traces(record_types=["outcome"])
    return {"outcomes": sorted(outcomes, key=lambda x: x.get("observed_at", ""), reverse=True)}


@app.get("/stats/{decision_type}")
def stats(decision_type: str):
    """Get outcome statistics for a decision type."""
    return get_outcome_stats(decision_type)


@app.get("/policies")
def list_policies():
    """List all policies in the registry."""
    return POLICY_REGISTRY


@app.get("/precedent-chain/{decision_id}")
def precedent_chain(decision_id: str, max_hops: int = 3):
    """Get the precedent chain for a decision via Neo4j."""
    try:
        chain = query_precedent_chain(decision_id, max_hops=max_hops)
        return {"decision_id": decision_id, "chains": chain}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/decision/{decision_id}")
def get_decision(decision_id: str, x_role: str = Header(default="analyst")):
    """Retrieve a specific decision trace."""
    trace = load_trace(decision_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Decision trace not found")
    return trace
