# Decision Trace Infrastructure

A system that captures **judgment at the moment decisions are made** — not outcomes after the fact. It preserves the decision-time perspective (options considered, signals visible, constraints in force, authority and incentives of the decider, stated rationale) as append-only, immutable records.

**Core thesis:** Context is not stored — it is reconstructed at decision time from raw evidence. This system provides that evidence.

---

## Quick Start

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and Docker Compose

### Run the full stack

```bash
docker compose up --build -d
```

This starts two containers:

| Service | URL | Description |
|---|---|---|
| **API + Frontend** | [http://localhost:8000/ui/](http://localhost:8000/ui/) | Web UI for exploring traces |
| **API Docs** | [http://localhost:8000/docs](http://localhost:8000/docs) | Swagger/OpenAPI interactive docs |
| **Neo4j Browser** | [http://localhost:7474](http://localhost:7474) | Graph visualization (login: `neo4j` / `password`) |

On first start, the system automatically:
1. Waits for Neo4j to become healthy
2. Seeds 24 decision traces and 8 outcome records (loan approval scenario)
3. Builds the Neo4j graph index from the append-only store
4. Starts the FastAPI server

### Stop

```bash
docker compose down           # stop containers (data persists in volumes)
docker compose down -v        # stop containers and delete all data
```

### View logs

```bash
docker compose logs -f api    # API server logs
docker compose logs -f neo4j  # Neo4j logs
```

---

## What the UI Lets You Do

Open [http://localhost:8000/ui/](http://localhost:8000/ui/) and explore these pages:

### Dashboard
Overview of the entire trace store: total decisions, approval/rejection counts, validation rate, and a table of recent decisions. Click any row to see the full trace detail.

### All Traces
Browse every decision trace with search (by ID, actor, entity) and filtering (approved/rejected). Each row is clickable and opens a detail modal showing provenance, confidence, structured rationale, constraints, options considered, access control, and the raw JSON.

### Query Context
Simulate the moment *before* a decision is made. Set the decision type, your role, credit score, risk band, and hard constraints, then hit **Find Similar Decisions**. The retrieval engine scores and ranks historical traces using:
- Policy match (same policy + version proximity) — 35%
- Recency (exponential decay, 180-day half-life) — 25%
- Epistemic quality (how the trace was captured) — 20%
- Outcome quality (validated decisions rank higher) — 20%

Hard constraints act as binary gates: if they don't match, the trace is excluded entirely before scoring.

### Capture Decision
Record a new decision trace. Fill in the actor, signals, constraints, and decision. If you leave the rationale blank, the agent-assist module will reconstruct structured rationale factors from the signals and policy. Every captured trace is immutable — it can never be edited or deleted.

### Record Outcome
Link a real-world outcome (loan repaid, defaulted, etc.) back to a past decision. Outcomes are appended as separate records with `parent_trace_id` — they never overwrite the original trace. This closes the feedback loop: validated decisions rank higher in future retrieval.

### Precedent Chains
Explore multi-hop precedent references via the Neo4j graph. Enter a decision ID (e.g., `loan_approval_021`) and see the full chain: which decisions it referenced, and which decisions *those* referenced. This is the query that justifies using a graph database.

---

## Architecture

```
Operational Signals (CRM, Kafka, documents, metrics)
        |
Versioned Policy Registry        <- constraint taxonomy
        |
Decision Boundary                <- human / agent / exception
        |
Decision Trace Capture           <- CRITICAL insertion point
  [provenance + confidence + completeness flags]
        |
Decision Trace Store             <- append-only, immutable (JSON files)
        |
   +-----------------+------------------+
   |                 |                  |
Constraint       Outcome           Graph Index
Retrieval        Tracker           Projection
Engine           (append-only)     (Neo4j, derived)
   +-----------------+------------------+
        |
Resolution Layer
  [records which interpretation was chosen + why]
        |
Systems of Record (CRM / Core Banking / HRIS)
```

**Immutable rule:** The Neo4j graph is always derived from the append-only JSON store. It can be rebuilt at any time. It is never the source of truth.

---

## Project Structure

```
decision-trace-infra/
|-- docker-compose.yml        # Full stack: API + Neo4j
|-- Dockerfile                # API container image
|-- entrypoint.sh             # Boot sequence: wait, seed, index, serve
|-- requirements.txt          # Python dependencies
|
|-- decision_store/
|   |-- store.py              # Append-only trace store (save, load, outcomes, resolutions)
|   |-- policy_registry.py    # Versioned policy registry with constraint types
|
|-- retrieval/
|   |-- engine.py             # Constraint-based retrieval with scoring + access control
|   |-- graph_index.py        # Neo4j graph index builder + precedent chain queries
|
|-- capture/
|   |-- api.py                # FastAPI endpoints (context, capture, outcome, etc.)
|   |-- agent_assist.py       # Agent-assisted rationale reconstruction
|
|-- outcome/
|   |-- tracker.py            # Outcome recording + judgment quality stats
|
|-- frontend/
|   |-- index.html            # Single-page UI (vanilla HTML/CSS/JS)
|
|-- demo/
|   |-- seed_data.py          # Generates 24 traces + 8 outcomes for the loan scenario
|   |-- query_precedent_chain.py  # Demo: multi-hop graph queries
|   |-- query_stats.py        # Demo: outcome statistics
|
|-- tests/
|   |-- test_retrieval.py     # Unit tests for retrieval engine
|
|-- CLAUDE.md                 # Authoritative project memory (schema, errors, decisions)
|-- SKILLS.md                 # Implementation patterns (all source code)
|-- BUILD.md                  # Step-by-step build guide
|-- BLOG.md                   # Thesis framing + technical blog post
```

---

## API Reference

All endpoints accept and return JSON.

### `POST /decision/context`
Find relevant past decisions before making a new one.

```bash
curl -X POST http://localhost:8000/decision/context \
  -H "Content-Type: application/json" \
  -H "X-Role: senior_credit_analyst" \
  -d '{
    "decision_type": "loan_approval",
    "policy_id": "credit_policy",
    "policy_version": "v2.1",
    "hard_constraints": { "min_credit_score": 600 },
    "signals": { "credit_score": 588, "risk_band": "high" }
  }'
```

The `X-Role` header controls access: traces with `visibility: restricted` are only returned if your role is in `read_roles`. Fields are redacted per role.

### `POST /decision/capture`
Capture a decision trace. The full schema is documented in `CLAUDE.md`. Required fields:

| Field | Description |
|---|---|
| `decision_type` | `loan_approval`, `deal_discount`, etc. |
| `decision_time` | ISO 8601 UTC |
| `decision_maker` | `actor_id`, `role`, `authority_level`, `incentives` |
| `decision_subject` | `entity_type`, `entity_id`, `request` |
| `options_considered` | Array of `{option, status, reason}` |
| `signals_visible_at_time` | Signals available at decision time |
| `constraints` | `policy_id`, `policy_version`, `constraint_type_map` |
| `trace_provenance` | `author_type`, `capture_latency_seconds`, `completeness_flags` |
| `trace_confidence` | `overall`, `epistemic_quality` |
| `commit` | `decision`, `conditions` |
| `access_control` | `visibility`, `read_roles`, `retention_policy`, `jurisdiction` |

If `capture` is omitted, the agent-assist module reconstructs structured rationale from the signals and policy.

### `POST /decision/outcome`
Record a real-world outcome for a past decision.

```bash
curl -X POST http://localhost:8000/decision/outcome \
  -H "Content-Type: application/json" \
  -d '{
    "decision_id": "loan_approval_001",
    "outcome_status": "loan_repaid_on_time",
    "outcome_details": { "months_to_resolution": 22 }
  }'
```

Outcome statuses and their judgment quality mapping:
| Status | Judgment Quality |
|---|---|
| `loan_repaid_on_time` | validated |
| `loan_defaulted` | overturned |
| `loan_partially_repaid` | mixed |

### `GET /decisions`
List all decision traces (summary view).

### `GET /decision/{decision_id}`
Get a single trace. Supports `X-Role` header for access control.

### `GET /outcomes`
List all outcome records.

### `GET /stats/{decision_type}`
Outcome statistics for a decision type (counts, validation rate).

### `GET /precedent-chain/{decision_id}?max_hops=3`
Multi-hop precedent chain from the Neo4j graph.

### `GET /policies`
List all policies in the versioned registry.

---

## Key Design Principles

1. **Append-only, never overwrite.** Traces are immutable. Outcomes and corrections are new records linked via `parent_trace_id`.

2. **Graph is derived, never canonical.** Neo4j is rebuilt from the JSON store. If it's lost, rebuild it.

3. **Hard constraints are gates, not scores.** Legal/regulatory constraints must match exactly or the trace is excluded. They don't participate in scoring.

4. **Meaning is reconstructed, not stored.** The system stores evidence. Context emerges when a current decision reinterprets the past through today's constraints and hindsight.

5. **Capture latency is a quality signal.** A rationale written 3 seconds after a decision is more reliable than one written 3 days later.

6. **Structured rationale over free text.** The `capture.rationale_structured` field (factor + weight + evidence) is primary. Free text is a fallback.

---

## Running Without Docker

If you prefer to run locally:

```bash
# Install dependencies
pip install -r requirements.txt

# Start Neo4j (Docker still needed for the database)
docker run --name neo4j-dti -p 7474:7474 -p 7687:7687 -e NEO4J_AUTH=neo4j/password -d neo4j:5

# Seed data
python demo/seed_data.py

# Build graph index
python -c "from retrieval.graph_index import rebuild_graph; rebuild_graph()"

# Start the API
uvicorn capture.api:app --reload --port 8000

# Run tests
pytest tests/ -v
```

---

## Running Tests

```bash
# Inside the container
docker compose exec api pytest tests/ -v

# Or locally
pytest tests/ -v
```

---

## Neo4j Graph Queries

Open [http://localhost:7474](http://localhost:7474) (login: `neo4j` / `password`) and try:

```cypher
// All decisions and their precedent chains
MATCH (d1:Decision)-[:REFERENCES]->(d2:Decision)
RETURN d1, d2 LIMIT 30

// Multi-hop: exceptions referencing exceptions
MATCH (d1:Decision)-[:REFERENCES]->(d2:Decision)-[:REFERENCES]->(d3:Decision)
WHERE d1.is_exception = true AND d2.is_exception = true
RETURN d1.decision_id, d2.decision_id, d3.decision_id

// Actor decision history
MATCH (a:Actor)-[:MADE_BY]-(d:Decision)
RETURN a.actor_id, count(d) AS decisions, collect(d.outcome_decision) AS outcomes
ORDER BY decisions DESC
```

---

## License

This project is for research and educational purposes.
# decision-trace-infrastructure
