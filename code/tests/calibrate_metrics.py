"""Calibration helper 2: compare engine metrics/statuses to decision_metrics_json in the samples."""
import csv, json, sys
sys.path.insert(0, ".")
import config
from data.database import Database
from data.repository import open_case
from data.request_loader import load_requests
from engine.eligibility import evaluate_candidates
from engine.metrics import primary_value

db = Database()
reqs = load_requests(config.SAMPLE_REQUESTS_CSV)
out = {r["case_id"]: r for r in csv.DictReader(open(config.DATASET_DIR / "sample_output.csv", encoding="utf-8"))}
n = bad = nonempty = 0
for r in reqs:
    o = out[r.case_id]
    nonempty += bool(json.loads(o["allocations_json"]))
    b = open_case(db, r).build_raw_bundle()
    ev = {e.key: e for e in evaluate_candidates(b)}
    for m in json.loads(o["decision_metrics_json"]):
        key = (m["scope"]["scope_id"], m["ad_variant_id"])
        e = ev.get(key)
        n += 1
        if e is None:
            bad += 1; print(r.case_id, key, "NO CANDIDATE"); continue
        p, s = m["primary"], m["secondary"]
        issues = []
        pv = primary_value(r.objective, e.pooled.spend_usd, e.pooled.outcomes,
                           None if r.outcome_value_usd is None else r.outcome_value_usd - (r.incentive_cost_usd or 0))
        if p["status"] != e.pooled.outcome_status: issues.append(("p.status", p["status"], e.pooled.outcome_status))
        if p["name"] != pv.name or p["unit"] != pv.unit: issues.append(("p.name/unit", (p["name"], p["unit"]), (pv.name, pv.unit)))
        if p["value"] is not None and (pv.value is None or abs(p["value"] - pv.value) > 0.01):
            issues.append(("p.value", p["value"], pv.value))
        if s["status"] != e.pooled.secondary_status: issues.append(("s.status", s["status"], e.pooled.secondary_status))
        if s.get("value") is not None and (e.pooled.secondary_rate_pct is None or abs(s["value"] - e.pooled.secondary_rate_pct) > 0.01):
            issues.append(("s.value", s["value"], e.pooled.secondary_rate_pct))
        if s.get("meets_limit") != e.meets_limit: issues.append(("meets", s.get("meets_limit"), e.meets_limit))
        if issues:
            bad += 1; print(r.case_id, r.objective, key, issues)
print("metrics checked", n, "mismatching", bad, "| nonempty allocations", nonempty, "/", len(reqs))
