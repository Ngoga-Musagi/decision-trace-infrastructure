# The Missing Layer in Enterprise AI: Decision Traces and the Context Graph

**Why capturing judgment — not just data — is the next trillion-dollar infrastructure problem, and how to build the foundation today.**

---

## The Problem That Every Enterprise Hits

Every enterprise runs on two kinds of knowledge.

The first kind is easy to store: facts, records, outcomes. Who is the customer. What did they buy. What is their credit score today. This is what your CRM, your ERP, and your data warehouse hold.

The second kind evaporates the moment it is acted upon: *why* a decision was made. Why the exception was granted. Why this deal got a different discount. Why the hire was approved despite the mixed references. Why the loan went through even though the credit score was below threshold.

The first kind — facts — is well-served by every system built in the last thirty years.

The second kind — judgment — has no system. It lives in Slack threads, in someone's head, in a two-line field that says "CEO approved" or "strategic account." And when that person leaves, or when a new situation arises that looks like the last one but not quite, the organization has to rediscover its own reasoning from scratch.

This is the gap that Decision Trace Infrastructure fills.

---

## What a Decision Trace Is (and Is Not)

A decision trace is not a log. It is not an audit trail in the compliance sense. It is not a record of *what happened* — your systems of record already do that.

A decision trace is a durable record of *decision-time perspective*:

- What options were on the table
- What signals were visible *at that moment* (not what we know now)
- What constraints were in force (which policy version, what deadlines)
- Who made the decision, with what authority, under what incentives
- What was explicitly rejected and why
- What the stated reasoning was, captured as close to the moment as possible

The critical distinction is temporal. The CRM knows what the opportunity looks like *now*. The decision trace knows what it looked like *when the discount was approved*. Those are different things, and the difference is exactly what makes context reconstructable rather than lost.

Foundation Capital articulated this precisely in their December 2025 analysis: systems of record capture *what happened*, but decision traces capture *why it was allowed to happen*. Agents don't just need rules — they need the record of how rules were applied, where exceptions were made, and who approved what.

---

## The Thesis: Context Is Reconstructed, Not Stored

The central claim of this work is this: **context is not an asset you store; it is a state you reconstruct at decision time.**

Storing context statically — as a "context graph" in the sense of a precomputed knowledge structure — is a category error. Meaning is not fixed. The same historical decision looks different depending on today's constraints, today's incentives, and what we have learned since. A loan approved under policy v2.0 means something different when evaluated against policy v2.1. An exception granted by an L3 analyst carries different weight when the approver had growth incentives versus risk incentives.

What we need is not stored meaning. We need stored *evidence* — raw decision traces that can be reinterpreted when a new decision must be made. The interpretation is performed at runtime by agents and humans together. The evidence is the append-only trace store.

This leads to the architectural rule that governs everything else: **meaning is never stored; it is reconstructed.**

---

## The Architecture

The system sits between signals and systems of record — a layer that has never existed before:

```
Operational Signals (CRM, Kafka, documents, metrics, policies)
        ↓
Versioned Policy Registry
        ↓
Decision Boundary ← the critical insertion point
        ↓
Decision Trace Capture
  [options considered · signals visible THEN · constraints ·
   authority/incentives · stated rationale · confidence · provenance]
        ↓
Decision Trace Store (append-only, immutable)
        ↓
Constraint Retrieval Engine + Outcome Tracker + Graph Index
        ↓
Resolution Layer ← captures which interpretation was chosen
```

Three principles govern every layer:

**Append-only, never overwrite.** A trace reflects what was known at the moment of the decision. Corrections, outcomes, and new interpretations are new records with parent links. The original trace is never mutated.

**The graph is derived, never canonical.** The graph index — built in Neo4j for reasons we will return to — is always rebuildable from the append-only store. It is an index for traversal, not a source of truth.

**Hard constraints are gates, not scores.** In retrieval, legal and regulatory constraints must match exactly, or the trace is excluded entirely. They are not scored. This prevents legally non-comparable decisions from contaminating each other.

---

## The Schema: What a Decision Trace Actually Contains

The schema is the most important design decision in the system. Here is the full canonical structure, with commentary on each section:

```json
{
  "decision_id": "loan_approval_001",
  "decision_type": "loan_approval",
  "decision_time": "2026-01-20T15:32:00Z",

  "trace_provenance": {
    "author_type": "human",
    "author_id": "credit_officer_17",
    "rationale_authored_by": "agent_inferred_then_confirmed",
    "capture_latency_seconds": 38,
    "completeness_flags": {
      "options_considered_exhaustive": true,
      "signals_complete": true,
      "constraints_verified": true
    }
  },

  "trace_confidence": {
    "overall": 0.85,
    "rationale_confidence": 0.78,
    "epistemic_quality": "confirmed_at_decision_time"
  },

  "decision_maker": {
    "actor_id": "credit_officer_17",
    "role": "Senior Credit Analyst",
    "authority_level": "L3",
    "incentives": ["growth", "portfolio_quality"]
  },

  "decision_subject": {
    "entity_type": "client",
    "entity_id": "client_842",
    "request": { "loan_amount": 25000, "term_months": 24 }
  },

  "options_considered": [
    { "option": "approve", "status": "chosen" },
    { "option": "reject", "status": "discarded", "reason": "strategic_override" },
    { "option": "manual_review", "status": "discarded", "reason": "deadline_pressure" }
  ],

  "signals_visible_at_time": {
    "credit_score": 590,
    "monthly_income": 1200,
    "existing_loans": 1,
    "risk_band": "high"
  },

  "constraints": {
    "policy_id": "credit_policy",
    "policy_version": "v2.1",
    "constraint_type_map": {
      "min_credit_score": "hard",
      "approval_deadline_hours": "temporal",
      "max_auto_approval_score": "policy"
    },
    "approval_deadline_hours": 4,
    "max_auto_approval_score": 650
  },

  "capture": {
    "method": "agent_inferred_then_confirmed",
    "rationale_structured": [
      { "factor": "sales_escalation", "weight": "primary" },
      { "factor": "precedent_reference", "weight": "supporting" }
    ],
    "rationale_freetext": "Client accepted higher rate; strategic region exception."
  },

  "precedent_references": ["loan_approval_879"],

  "commit": {
    "decision": "approved",
    "conditions": ["interest_rate_+3%", "shorter_term"]
  },

  "access_control": {
    "visibility": "restricted",
    "read_roles": ["senior_credit_analyst", "risk_committee", "compliance"],
    "redact_fields_for": {
      "junior_analyst": ["decision_maker.incentives"]
    },
    "retention_policy": "7_years",
    "jurisdiction": "RW"
  },

  "outcome": null
}
```

**Why `trace_provenance` matters.** Real-world observation — including work by practitioner Joseph Jude — shows that "reason for discount" fields in B2B systems typically produce entries like "Customer asked" or "CEO approved." These are socially acceptable summaries, not reasoning. The `rationale_authored_by` field records *how* the rationale was captured: `agent_inferred_then_confirmed` is far more reliable than `reconstructed_post_hoc`. The `capture_latency_seconds` field matters too — a rationale written 30 seconds after a decision is more reliable than one written three days later. These fields let the retrieval engine weight traces by epistemic quality, not just recency.

**Why `options_considered` with `reason` on rejected options.** The rejected options are almost always missing from systems today. But they contain crucial information: why the default path was not taken. An approval that happened because `manual_review` was discarded due to `deadline_pressure` is different from one where manual review was genuinely not appropriate. The difference matters when a future decision is being made under similar pressure.

**Why constraints reference a versioned policy registry.** Storing `"credit_policy_v2.1"` as a free string makes policy evolution invisible. The policy registry stores what v2.1 actually meant at `valid_from: 2025-10-01` — its hard constraints, policy constraints, and soft preferences. A trace made under v2.0 and one made under v2.1 are not directly comparable for hard constraint matching. The registry enforces this.

---

## The Capture Problem: Why People Write "CEO Approved"

This is the hardest problem in the system, and it deserves direct treatment.

Most people, when asked to record why they made a decision, will write the most socially acceptable, legally defensible, and cognitively low-effort thing they can. "Strategic account." "CEO approved." "Client asked." These are not lies, but they are not reasoning.

There are three mitigations, used in combination:

**Structured capture over free text.** Instead of a blank text field, the system presents structured choices at capture time. The human selects from factors that the system has identified as relevant to this decision type. Free text becomes the addendum, not the primary record.

**Agent-assisted rationale reconstruction.** After a decision is made, an agent examines the signals visible at that time, the constraints in force, and the outcome of the commit, and reconstructs the most probable rationale as a draft. The human confirms or edits — much lower friction than authoring from scratch. The `rationale_authored_by: agent_inferred_then_confirmed` label in the schema records exactly this.

**`capture_latency_seconds` as a quality signal.** A rationale confirmed 30 seconds after the decision scores much higher than one confirmed three days later. The retrieval engine uses `epistemic_quality` as a scoring factor, so poorly-captured traces are surfaced less often as precedent.

These mitigations do not solve the fundamental problem — that many high-impact decisions are social acts first and rational artifacts second — but they reduce the garbage-in rate enough to make the system useful.

---

## Why Neo4j Is the Right Choice Over SQL for Precedent Traversal

The canonical retrieval query for this system is:

> *Find all decisions that were exceptions to policy v2.1, where the precedent they referenced was itself an exception, and where that ancestor exception had a validated outcome.*

This is a 3-hop graph traversal. Let us compare how SQL and Neo4j handle it.

### The SQL Approach

```sql
SELECT d1.*
FROM decisions d1
JOIN decisions d2 ON d1.precedent_ref = d2.decision_id
JOIN decisions d3 ON d2.precedent_ref = d3.decision_id
JOIN outcomes o   ON d3.decision_id = o.parent_trace_id
WHERE d1.policy_version = 'v2.1'
  AND d1.is_exception = true
  AND d2.is_exception = true
  AND o.judgment_quality = 'validated';
```

This works on a small dataset. The problems emerge at scale:

**Exponential join cost.** Each hop is a full table join. A 3-hop query on a table of 100,000 decisions requires scanning up to 10^15 row combinations before the query planner optimises. Performance degrades O(n^k) where k is the number of hops.

**Schema brittleness.** Adding a 4th hop requires a new join. Adding a new relationship type requires a new column or a new table. The schema is not naturally extensible for graph traversal.

**`precedent_ref` is a single column.** A decision can reference multiple precedents. In SQL, this requires a separate `decision_precedents` join table, turning every hop into two joins.

**Temporal queries are awkward.** "Find all decisions made under v2.1 that were also made within 6 months of each other in the same authority chain" requires window functions and date arithmetic across joined rows. It is doable, but the query becomes unmaintainable.

### The Neo4j / Cypher Approach

```cypher
MATCH (d1:Decision)-[:REFERENCES]->(d2:Decision)-[:REFERENCES]->(d3:Decision)
      -[:LED_TO]->(o:Outcome)
WHERE d1.policy_version = 'v2.1'
  AND d1.is_exception = true
  AND d2.is_exception = true
  AND o.judgment_quality = 'validated'
RETURN d1, d2, d3, o
ORDER BY d1.decision_time DESC
```

**Traversal is O(log n) on indexed properties.** Neo4j stores relationships as direct pointers between nodes. Following a `[:REFERENCES]` edge does not scan a table — it follows a pointer. Performance is proportional to the number of matching paths, not the total number of decisions.

**Adding hops is additive.** A 4th hop is one more `-[:REFERENCES]->(d4:Decision)` clause. The query structure does not change.

**Multiple precedents are native.** A decision node can have multiple `[:REFERENCES]` edges. The traversal handles fan-out naturally.

**The graph schema for this system:**

```
Nodes:
  (:Decision {decision_id, decision_type, decision_time,
               policy_id, policy_version, is_exception,
               judgment_quality, epistemic_quality})
  (:Actor {actor_id, role, authority_level})
  (:Policy {policy_id, version, valid_from, valid_to})
  (:Entity {entity_id, entity_type})
  (:Outcome {trace_id, judgment_quality, outcome_status})

Edges:
  (:Decision)-[:MADE_BY]->(:Actor)
  (:Decision)-[:MADE_UNDER]->(:Policy)
  (:Decision)-[:CONCERNS]->(:Entity)
  (:Decision)-[:REFERENCES]->(:Decision)
  (:Decision)-[:LED_TO]->(:Outcome)
  (:Decision)-[:OVERRIDES]->(:Policy)
```

**The practical difference becomes clear at 1,000+ decisions.** Below that, SQL is fine. Above it, the precedent chain queries that make the system useful — "what is the authority chain behind this exception?" — become impractical in SQL and trivial in Neo4j.

### The Critical Architectural Rule

The graph is built from the append-only store. It is always derivable and rebuildable. If the Neo4j instance is lost, you rebuild it from the JSONL files. The graph is an index, not the source of truth. This is what makes the architecture sound: the canonical evidence layer (append-only flat files) is always primary.

---

## The Retrieval Engine: How Context Is Reconstructed

When a new decision must be made, the system performs decision-conditioned reconstruction, not retrieval-augmented generation. The difference matters:

RAG asks: *what content is semantically similar to this query?*
Decision-conditioned reconstruction asks: *what past decisions were made under similar constraints, captured with sufficient reliability, and validated by their outcomes?*

The scoring function reflects this:

```
score = (
  0.35 × policy_match
  0.25 × recency_weight
  0.20 × epistemic_quality_weight
  0.20 × outcome_quality_weight
) × confidence_overall
```

With the hard constraint gate applied first: if a trace was made under a different hard constraint regime (different legal minimum, different jurisdiction), it is excluded entirely before scoring begins.

The `epistemic_quality_weight` is new to this architecture and addresses the garbage-in problem directly:

| Epistemic Quality | Weight |
|---|---|
| confirmed_at_decision_time | 1.0 |
| reconstructed_same_day | 0.8 |
| reconstructed_post_hoc | 0.5 |
| agent_inferred | 0.4 |

A trace captured 45 seconds after the decision by the decider themselves is four times more influential than one inferred by an agent from indirect evidence. This is appropriate: the system should surface the most epistemically reliable precedents first.

---

## The Feedback Loop: How the System Compounds

A historical archive of decisions that never connects to outcomes is a museum, not an intelligence system.

The outcome tracker closes the loop. When a loan is repaid on time, that outcome is appended as a new record with `parent_trace_id` pointing to the original decision. The original trace is never modified. The `judgment_quality` field (`validated | overturned | mixed | pending`) feeds back into retrieval scoring: exceptions that proved sound carry more weight as precedents than ones that defaulted.

This is the compounding mechanism. Each validated outcome strengthens the signal from similar decisions. Each overturned decision reduces the weight of its precedent. Over time, the system develops a calibrated record of which judgment patterns work in which constraint environments.

The feedback loop also validates the core thesis: the value is not in storing context, but in storing evidence that context can be built from. Each outcome appended to the store enriches future reconstructions without changing the historical record.

---

## The Resolution Layer: What Happens When Interpretations Conflict

The thesis claims meaning is reconstructed, not stored. But this creates a practical problem: two agents querying the same history under the same current decision could reach contradictory interpretations. Which one wins?

The resolution record captures exactly this:

```json
{
  "record_type": "resolution",
  "parent_traces": ["loan_approval_001", "loan_approval_879"],
  "conflicting_interpretations": [
    { "agent": "agent_A", "interpretation": "precedent supports approval" },
    { "agent": "agent_B", "interpretation": "policy v2.1 supersedes precedent" }
  ],
  "resolved_by": "risk_committee_chair",
  "chosen_interpretation": "policy_v2.1_supersedes",
  "resolution_rationale": "Policy update explicitly addressed this edge case"
}
```

The resolution record is itself a new decision trace. The act of choosing between competing interpretations is itself a judgment — and it deserves the same durable record as any other decision.

This is how the system achieves consistency without freezing meaning. Meaning remains reconstructed at runtime. But every resolution adds evidence to the store, so future reconstructions can learn from how past ambiguities were resolved. History compounds because every interpretation dispute that gets resolved becomes a new trace in the system.

---

## What This Is Not

It is worth being precise about what this architecture does not do.

**It is not a context graph in the static knowledge graph sense.** Knowledge graphs describe what is true at a point in time. This system describes how decisions were made over time. The difference is temporal depth, causal edges, and decision provenance — all the things a knowledge graph cannot provide.

**It is not GraphRAG.** GraphRAG precomputes relationships and retrieves them based on semantic similarity. This system retrieves based on constraint similarity, with semantic matching as a secondary signal. The distinction matters because semantically similar decisions may be legally incomparable, and the hard constraint gate enforces this.

**It is not a replacement for systems of record.** CRM, Core Banking, HRIS — these systems continue to hold the final state of every entity. Decision traces sit beside them as a side-channel, not a replacement. The systems of record get the commit. The trace store gets the judgment.

---

## What to Build First

For anyone implementing this, the priority order is:

1. **The schema with provenance and confidence fields.** This is the foundation. Every other capability depends on having epistemic quality data.

2. **The versioned policy registry.** Policy references as free strings make the system brittle. Three hours of setup here prevents months of query inconsistency.

3. **The constraint-based retrieval engine with the hard-gate design.** This is where the business value is most immediately visible.

4. **Agent-assisted capture.** The garbage-in problem will kill the system's usefulness faster than any technical issue. Reduce the friction of high-quality capture immediately.

5. **Outcome tracking.** Start recording outcomes from day one, even if the feedback loop does not influence retrieval immediately. The data compounds over time.

6. **The Neo4j graph index.** Once you have 20+ traces, you will feel the need for multi-hop queries naturally. Build the index then, not before.

The demo scenario to choose is loan approval or deal discounting — high exception rate, clear policy structure, outcomes observable within a reasonable time horizon.

---

## The Deeper Point

The last generation of enterprise software — Salesforce, Workday, SAP — built trillion-dollar businesses by becoming systems of record for facts.

The next generation will build equivalent value by becoming systems of record for judgment: not what the opportunity looks like today, but why it was handled the way it was, under which constraints, by which authority, and with what outcome.

Every enterprise already captures the first kind of knowledge. Almost none capture the second.

Decision trace infrastructure is the missing layer between data and intelligence — the evidence base from which context can be reconstructed, not retrieved; reinterpreted, not frozen; and compounded, not merely archived.

The breakthrough is not a context graph. It is preserving judgment without freezing meaning — so the next decision can be made with the full weight of institutional history, not just its residue.

---

*This architecture is fully documented with implementation code in CLAUDE.md (architectural decisions and error log), SKILLS.md (reusable implementation patterns), and BUILD.md (end-to-end setup instructions).*
