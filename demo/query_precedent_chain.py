# demo/query_precedent_chain.py
import sys
sys.path.insert(0, ".")

from retrieval.graph_index import query_precedent_chain, query_validated_exceptions

print("=== Precedent chain for loan_approval_021 ===")
chain = query_precedent_chain("loan_approval_021", max_hops=3)
for c in chain:
    print(c)

print("\n=== Validated exceptions under credit_policy v2.1 ===")
exceptions = query_validated_exceptions("credit_policy", "v2.1")
for e in exceptions:
    print(e)
