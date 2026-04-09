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
    # NODE KEY requires Enterprise Edition; use index instead for Community Edition
    session.run("CREATE INDEX IF NOT EXISTS FOR (p:Policy) ON (p.policy_id, p.version)")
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
