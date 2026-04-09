#!/bin/bash
set -e

echo "==> Waiting for Neo4j to be ready..."
until python -c "
from neo4j import GraphDatabase
import os
d = GraphDatabase.driver(
    os.getenv('NEO4J_URI', 'bolt://neo4j:7687'),
    auth=(os.getenv('NEO4J_USER', 'neo4j'), os.getenv('NEO4J_PASSWORD', 'password'))
)
d.verify_connectivity()
d.close()
print('Neo4j is ready.')
" 2>/dev/null; do
  echo "   Neo4j not ready yet, retrying in 3s..."
  sleep 3
done

# Seed data only if store is empty
TRACE_COUNT=$(find decision_traces -name '*.json' 2>/dev/null | wc -l)
if [ "$TRACE_COUNT" -eq 0 ]; then
  echo "==> Seeding demo data..."
  python demo/seed_data.py
else
  echo "==> Store already has $TRACE_COUNT traces, skipping seed."
fi

echo "==> Building Neo4j graph index..."
python -c "from retrieval.graph_index import rebuild_graph; rebuild_graph()"

echo "==> Starting API server..."
exec uvicorn capture.api:app --host 0.0.0.0 --port 8000
