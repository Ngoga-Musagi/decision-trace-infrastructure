# CLAUDE.md — Project Memory: Decision Trace Infrastructure

> This file is the authoritative memory for this project.
> Every architectural decision, corrected error, and resolved ambiguity lives here.
> Read this before making any change. Update this after every significant change.

---

## What This Project Is

A **Decision Trace Infrastructure** system that captures judgment at the moment decisions are made — not outcomes after the fact. It sits between operational signals and systems of record, preserving decision-time perspective (options considered, signals visible, constraints in force, authority and incentives of the decider, stated rationale) as append-only, immutable records.

**The core thesis:** Context is not stored — it is reconstructed at decision time from raw evidence. This system provides that evidence.

**What it is NOT:**
- Not a context graph (that is a derived index, not the canonical layer)
- Not a RAG system (no precomputed relevance)
- Not a static knowledge graph
- Not a system of record for outcomes (that is the CRM/Core Banking/HRIS job)

---

## Architecture Layers (Canonical)

```
Operational Signals (CRM, Kafka, documents, metrics)
        ↓
Versioned Policy Registry  ← constraint taxonomy lives here
        ↓
Decision Boundary (human approval / agent proposal / exception)
        ↓
Decision Trace Capture  ← CRITICAL insertion point
  [trace_provenance + trace_confidence + completeness_flags]
        ↓
Decision Trace Store (append-only, immutable)
  [JSON / Delta / Iceberg / S3+JSONL]
        ↓
  ┌─────────────────┬──────────────────┐
  ▼                 ▼                  ▼
Constraint       Outcome           Graph Index
Retrieval        Tracker           Projection
Engine           (append-only)     (derived, never canonical)
  └─────────────────┴──────────────────┘
        ↓
Resolution Layer
  [records which interpretation was chosen + why → new trace]
        ↓
Systems of Record (CRM / Core Banking / HRIS)
  [final state only — no judgment]
```

**Immutable rule:** The graph index is ALWAYS derived from the append-only store. It can be rebuilt at any time. It is never the source of truth.

---

## Canonical Decision Trace Schema (v1.1)

This is the authoritative schema. Do not add fields without updating this file.

```json
{
  "decision_id": "string — globally unique, format: {type}_{entity}_{timestamp}",
  "decision_type": "string — enum: loan_approval | deal_discount | hiring | pricing | escalation",
  "decision_time": "ISO 8601 UTC",

  "trace_provenance": {
    "author_type": "human | agent | inferred",
    "author_id": "string",
    "rationale_authored_by": "human_freetext | agent_inferred_then_confirmed | agent_inferred | reconstructed_post_hoc",
    "capture_latency_seconds": "integer — seconds between decision and trace capture",
    "completeness_flags": {
      "options_considered_exhaustive": "boolean",
      "signals_complete": "boolean",
      "constraints_verified": "boolean"
    }
  },

  "trace_confidence": {
    "overall": "float 0–1",
    "rationale_confidence": "float 0–1",
    "epistemic_quality": "confirmed_at_decision_time | reconstructed_same_day | reconstructed_post_hoc | agent_inferred",
    "note": "string — optional explanation of confidence degradation"
  },

  "decision_maker": {
    "actor_id": "string",
    "role": "string",
    "authority_level": "L1 | L2 | L3 | L4",
    "incentives": ["array of strings"]
  },

  "decision_subject": {
    "entity_type": "string",
    "entity_id": "string",
    "request": {}
  },

  "options_considered": [
    {
      "option": "string",
      "status": "chosen | discarded | deferred",
      "reason": "string — required when status is discarded or deferred"
    }
  ],

  "signals_visible_at_time": {},

  "constraints": {
    "policy_id": "string — references policy registry",
    "policy_version": "string — semver e.g. v2.1",
    "constraint_type_map": {
      "field_name": "hard | policy | soft | temporal"
    }
  },

  "capture": {
    "method": "agent_assisted_confirm | human_freetext | api_hook | form_submission",
    "rationale_structured": [
      { "factor": "string", "weight": "primary | secondary | supporting" }
    ],
    "rationale_freetext": "string"
  },

  "precedent_references": ["array of decision_ids"],

  "commit": {
    "decision": "string — the actual outcome",
    "conditions": ["array of strings — any conditions attached"]
  },

  "access_control": {
    "visibility": "public | internal | restricted | confidential",
    "read_roles": ["array of role strings"],
    "redact_fields_for": {
      "role_name": ["array of field paths to redact"]
    },
    "retention_policy": "string e.g. 7_years",
    "jurisdiction": "string e.g. RW | US | EU"
  },

  "outcome": null
}
```

**Outcome records** are separate appended documents with `record_type: "outcome"` and `parent_trace_id` linking back. They never overwrite the original trace.

**Resolution records** are separate appended documents with `record_type: "resolution"` that capture which interpretation was chosen when agents or humans disagreed. They always reference `parent_traces: [array of conflicting trace IDs]`.

---

## Errors Corrected — Do Not Repeat

### E001 — Free-text rationale as primary capture
**Problem:** Original schema used `stated_rationale` as a free-text array. Real-world observation shows this produces social summaries ("CEO approved", "strategic account"), not reasoning.
**Fix:** Structured `capture.rationale_structured` with factor + weight is primary. Free text is a fallback field `capture.rationale_freetext`. Capture method is always recorded.
**Status:** Fixed in schema v1.1.

### E002 — No confidence or provenance layer
**Problem:** Two traces with identical structure could have wildly different epistemic quality (one captured in real time, one reconstructed a week later). Downstream agents had no way to weight them.
**Fix:** `trace_provenance` and `trace_confidence` are required top-level fields. `epistemic_quality` enum drives retrieval weighting.
**Status:** Fixed in schema v1.1.

### E003 — Constraint retrieval underspecified
**Problem:** `score = constraint_match + semantic_similarity + recency_weight` was written in the guide but never implemented. "Similar constraints" was undefined.
**Fix:** Constraints now have a `constraint_type_map` (hard | policy | soft | temporal). Hard constraints are binary gates — if they don't match, the trace is excluded entirely regardless of other scores. Policy and soft constraints are scored. See SKILLS.md for the full scoring function.
**Status:** Fixed in retrieval engine design.

### E004 — No outcome feedback loop
**Problem:** The system was a historical archive, not a learning system. No connection between decisions and what actually happened.
**Fix:** Outcome records appended (never overwriting) as separate documents with `parent_trace_id`. `judgment_quality` enum (validated | overturned | mixed | pending) feeds back into retrieval scoring.
**Status:** Fixed in schema v1.1 and retrieval engine.

### E005 — Graph index treated as optional and unspecified
**Problem:** Thesis correctly identified graph as derived index, but gave no specification for when or how it gets built. The query "find precedents of precedents" is impossible on flat JSONL.
**Fix:** Graph index is built asynchronously on every trace append event. Neo4j is preferred over SQL for multi-hop precedent queries. Canonical nodes: Decision, Actor, Policy, Entity, Outcome. Canonical edges: MADE_UNDER, REFERENCES, LED_TO, OVERRIDES. See BUILD.md for Neo4j setup.
**Status:** Fixed in architecture.

### E006 — No access control model
**Problem:** Traces contain incentive data, authority levels, and exception approvals. No model for who can read what.
**Fix:** `access_control` block is a required schema field. Retrieval engine enforces visibility at query time. Fields are redacted per role before results are returned.
**Status:** Fixed in schema v1.1.

### E007 — No resolution mechanism for conflicting interpretations
**Problem:** Thesis claims meaning is reconstructed, not stored — but two agents querying the same history could reach contradictory interpretations with no way to resolve or record the resolution.
**Fix:** Resolution records (separate append, `record_type: "resolution"`) capture which interpretation was chosen and why. The act of resolving a conflict IS a new decision trace. History compounds because every resolution adds evidence.
**Status:** Fixed in schema v1.1.

### E008 — Policy referenced as free string
**Problem:** `constraints.policy_version` was a free string like "credit_policy_v2.1". This makes version-range queries and policy evolution tracking impossible.
**Fix:** Policies live in a separate versioned Policy Registry. Traces reference `policy_id` + `policy_version` as separate fields. The registry stores `valid_from`, `valid_to`, `hard_constraints`, and `soft_constraints` per version.
**Status:** Fixed in architecture.

### E009 — Neo4j NODE KEY constraint requires Enterprise Edition
**Problem:** `CREATE CONSTRAINT ... IS NODE KEY` for `(:Policy {policy_id, version})` fails on Neo4j Community Edition with `ConstraintCreationFailed`.
**Fix:** Replaced with a composite index: `CREATE INDEX IF NOT EXISTS FOR (p:Policy) ON (p.policy_id, p.version)`. MERGE still works correctly with both properties specified. If upgrading to Enterprise Edition, the NODE KEY constraint can be restored.
**Status:** Fixed in `retrieval/graph_index.py`.

---

## Key Design Decisions (Do Not Reverse Without Updating This File)

**D001 — Append-only, never overwrite**
Traces are immutable after creation. Updates, corrections, and outcomes are new records with `parent_trace_id` links. This preserves decision-time fidelity — the trace always reflects what was known THEN, not what was learned later.

**D002 — Graph is derived, never canonical**
The graph index (Neo4j) is always rebuildable from the append-only store. If the graph is lost or corrupted, rebuild it. Never write directly to the graph as the source of truth.

**D003 — Hard constraints are gates, not scores**
In retrieval, hard constraints (legal, regulatory) must match exactly or the trace is excluded. They are not part of the scoring function. This prevents legally non-comparable decisions from influencing each other.

**D004 — Meaning is reconstructed, not stored**
The system stores evidence. Context emerges when a current decision reinterprets the past through today's incentives, constraints, and hindsight. Agents propose interpretations; humans arbitrate. The chosen interpretation is recorded as a new trace.

**D005 — capture_latency_seconds is a quality signal**
A rationale written 3 seconds after a decision is more reliable than one written 3 days later. This field drives confidence scoring and should always be captured.

**D006 — Neo4j over SQL for precedent traversal**
Multi-hop queries ("find exceptions to exceptions that had validated outcomes") require graph traversal. SQL requires N joins that degrade exponentially. Neo4j traverses these in O(log n). See SKILLS.md and blog post for detailed comparison.

---

## File Map

```
/
├── CLAUDE.md          ← this file (project memory)
├── SKILLS.md          ← implementation patterns and reusable code
├── BUILD.md           ← end-to-end setup and run instructions
├── BLOG.md            ← thesis framing + technical blog post
├── decision_store/
│   ├── schema.py      ← trace dataclass and validation
│   ├── store.py       ← append-only store (JSONL + Delta)
│   └── policy_registry.py
├── retrieval/
│   ├── engine.py      ← constraint-based retrieval with scoring
│   ├── graph_index.py ← Neo4j projection builder
│   └── access_control.py
├── capture/
│   ├── api.py         ← FastAPI decision boundary endpoints
│   └── agent_assist.py ← agent-assisted rationale reconstruction
├── outcome/
│   └── tracker.py     ← outcome append + judgment_quality
├── demo/
│   ├── loan_approval/ ← end-to-end demo scenario
│   └── seed_data.py   ← generates 20+ traces for graph demo
└── tests/
    └── test_retrieval.py
```

---

## Current Status

| Layer | Status |
|---|---|
| Schema v1.1 | Defined |
| Policy Registry | Designed, not coded |
| Capture API | Skeleton in BUILD.md |
| Append-only Store | Coded in SKILLS.md |
| Constraint Retrieval | Designed and coded in SKILLS.md |
| Outcome Tracker | Designed in SKILLS.md |
| Graph Index (Neo4j) | Designed in SKILLS.md |
| Access Control | Designed, not fully coded |
| Resolution Layer | Designed, not coded |
| Demo (loan approval) | In BUILD.md |

---

## Update Log

| Date | Change | Author |
|---|---|---|
| 2026-04-08 | Initial CLAUDE.md created from thesis + challenge review | Claude |
