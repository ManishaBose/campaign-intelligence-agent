"""Calibration regression: the default engine (no hand-written spec) must reproduce every worked sample answer.

Known note: case_03's rationale says "four late orders out of 23", but the data and the reported 19.05% imply 4/21.
The engine matches the reported metric, so the rationale text is treated as an inconsistency in the sample, not the engine.
"""
import csv
import json

import pytest

import config
from data.repository import open_case
from engine.allocation import build_problem, solve, verify_allocation
from engine.eligibility import evaluate_candidates

MUST_PASS = {"case_01", "case_02", "case_04"}


@pytest.fixture(scope="module")
def expected():
    with open(config.DATASET_DIR / "sample_output.csv", encoding="utf-8") as fh:
        return {r["case_id"]: r for r in csv.DictReader(fh)}


def test_all_sample_allocations_reproduce(db, samples, expected):
    diffs = []
    for r in samples:
        b = open_case(db, r).build_raw_bundle()
        ev = evaluate_candidates(b)
        problem = build_problem(r, ev, b.scopes)
        res = solve(problem)
        assert verify_allocation(problem, list(res.allocations)) == []
        got = {(a.scope_id, a.ad_id): a.allocation_usd for a in res.allocations}
        exp_rows = json.loads(expected[r.case_id]["allocations_json"])
        exp = {(a["scope"]["scope_id"], a["ad_variant_id"]): a["allocation_usd"] for a in exp_rows}
        exp_un = float(expected[r.case_id]["unallocated_budget_usd"])
        if got != exp or abs(res.unallocated_usd - exp_un) > 0.01:
            diffs.append(r.case_id)
    assert not diffs, f"allocation mismatches: {diffs}"
    assert MUST_PASS.isdisjoint(diffs)
