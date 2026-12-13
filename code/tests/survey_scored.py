"""Ad-hoc survey: run the default engine over all scored requests and summarise what it sees."""
import re
import sys
import time
from collections import Counter

sys.path.insert(0, ".")
import config
from data.database import Database
from data.repository import open_case
from data.request_loader import load_requests
from engine.allocation import build_problem, solve, verify_allocation
from engine.eligibility import evaluate_candidates
from engine.limits import parse_limit_terms

db = Database()
reqs = load_requests(config.REQUESTS_CSV)
print("requests", len(reqs))
disp, obj, errors, viol = Counter(), Counter(), [], []
n_fundable, nothing, statuses = [], [], Counter()
unparsed_snap_defs, limit_texts = Counter(), Counter()
unalloc_full, kinds = 0, Counter()
t0 = time.time()
for r in reqs:
    try:
        b = open_case(db, r).build_raw_bundle()
        ev = evaluate_candidates(b)
        prob = build_problem(r, ev, b.scopes)
        res = solve(prob)
    except Exception as exc:  # noqa
        errors.append((r.case_id, type(exc).__name__, str(exc)[:150]))
        continue
    obj[r.objective] += 1
    for e in ev:
        disp[e.disposition.value] += 1
        statuses[(e.pooled.outcome_status, e.pooled.secondary_status)] += 1
    nf = sum(e.fundable for e in ev)
    n_fundable.append(nf)
    if nf == 0:
        nothing.append(r.case_id)
    v = verify_allocation(prob, list(res.allocations))
    if v:
        viol.append((r.case_id, v[:2]))
    if res.unallocated_usd >= r.budget_usd - 0.005 and nf:
        unalloc_full += 1
    for lim in b.limits:
        t = parse_limit_terms(lim.reason or "")
        for k in ("block_price_usd", "contribution_per_outcome_usd"):
            if getattr(t, k) is not None:
                kinds[k] += 1
        for k in ("indivisible", "not_approved"):
            if getattr(t, k):
                kinds[k] += 1
        kinds["limit_rows"] += 1
    if prob.blocks:
        kinds["cases_with_blocks"] += 1
    if prob.group_caps:
        kinds["cases_with_group_caps"] += 1
    if any(c.net_value_per_outcome_usd for c in prob.candidates):
        kinds["cases_with_net_unit"] += 1
print("seconds", round(time.time() - t0, 1))
print("objectives", dict(obj))
print("dispositions", dict(disp))
print("(outcome,secondary) statuses", dict(statuses))
print("fundable per case: min", min(n_fundable), "max", max(n_fundable), "mean", round(sum(n_fundable) / len(n_fundable), 2))
print("cases with nothing fundable", len(nothing), nothing[:15])
print("fundable but nothing allocated", unalloc_full)
print("errors", len(errors)); [print("  ", e) for e in errors[:10]]
print("verify violations", len(viol)); [print("  ", e) for e in viol[:10]]
print("structure", dict(kinds))
