# demo/query_stats.py
import sys
sys.path.insert(0, ".")

from outcome.tracker import get_outcome_stats
stats = get_outcome_stats("loan_approval")
print(stats)
