"""Calibration helper: compare default-engine allocations with the worked sample answers."""
import csv, json, sys
sys.path.insert(0, ".")
import config
from data.database import Database
from data.repository import open_case
from data.request_loader import load_requests
from engine.eligibility import evaluate_candidates
from engine.allocation import build_problem, solve

db = Database()
reqs = load_requests(config.SAMPLE_REQUESTS_CSV)
out = {r["case_id"]: r for r in csv.DictReader(open(config.DATASET_DIR / "sample_output.csv", encoding="utf-8"))}
ok = 0
for r in reqs:
    b = open_case(db, r).build_raw_bundle()
    ev = evaluate_candidates(b)
    prob = build_problem(r, ev, b.scopes)
    res = solve(prob)
    got = {(a.scope_id, a.ad_id): a.allocation_usd for a in res.allocations}
    exp = {(a["scope"]["scope_id"], a["ad_variant_id"]): a["allocation_usd"] for a in json.loads(out[r.case_id]["allocations_json"])}
    exp_un = float(out[r.case_id]["unallocated_budget_usd"])
    same = got == exp and abs(res.unallocated_usd - exp_un) < 0.01
    ok += same
    print(r.case_id, r.objective, "OK" if same else "DIFF")
    if not same:
        print("   exp", exp, "unalloc", exp_un)
        print("   got", got, "unalloc", res.unallocated_usd, "binding", res.binding_constraints)
        for e in ev:
            if e.fundable or e.key in exp:
                print("   cand", e.key, e.disposition.value, e.pooled.cost_per_outcome, e.pooled.outcomes, e.pooled.secondary_rate_pct, e.meets_limit)
print(ok, "/", len(reqs))
