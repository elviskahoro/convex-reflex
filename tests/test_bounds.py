"""Trace-time bounds: every traced read in tasks_model must stay under Convex's per-function read limit."""
from convex_orm import Program

import web.tasks_model as tm

MAX_READS = 16000  # conservative: hosted Convex documents 16384 reads per function (local default is 32000)


def test_reads_within_convex_limits():
    programs = [v for v in vars(tm).values() if isinstance(v, Program)]
    assert programs
    for p in programs:
        reads = sum(r["max_reads"] for r in getattr(p, "plan", []))
        assert reads <= MAX_READS, f"{p.name} may read {reads} docs (limit {MAX_READS})"
