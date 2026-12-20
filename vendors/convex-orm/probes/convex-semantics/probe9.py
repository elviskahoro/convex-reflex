# Differential fuzzing: random IR programs, Mojo evaluator vs generated TS vs generic interpreter on real Convex.
import sys
from harness import run_all, FUZZ_SCENARIOS
bad = run_all(FUZZ_SCENARIOS, label="FUZZ ")
sys.exit(1 if bad else 0)
