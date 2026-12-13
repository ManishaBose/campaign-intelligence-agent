"""Meta-evaluation: inject known faults into reference-quality outputs and confirm the evaluator fails each one.

An evaluator that passes everything is indistinguishable from a correct one, so this also checks the clean reference
answers (the published sample outputs) raise no hard finding.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from evaluation.checks import evaluate_row
from evaluation.evaluator import read_csv
from evaluation.recompute import Raw, meets


def _allocs(row):
    return json.loads(row["allocations_json"])


def _set(row, key, value):
    row[key] = json.dumps(value, separators=(",", ":"))


def f_future_snapshot(row, req, raw):
    scopes = {a["scope"]["scope_id"] for a in _allocs(row)}
    for s in scopes:
        for d in raw.q("SELECT delivery_id FROM dr.delivery_report WHERE scope_id=?", (s,)):
            for sql in ("SELECT report_id FROM oc.outcome_reports WHERE delivery_id=? AND reported_on>?",
                        "SELECT report_id FROM sc.secondary_reports WHERE delivery_id=? AND reported_on>?"):
                hit = raw.q(sql, (d[0], req["as_of"]))
                if hit:
                    refs = json.loads(row["evidence_refs_json"]) + [{"source_id": hit[0][0], "detail": "later report"}]
                    _set(row, "evidence_refs_json", refs)
                    return "future_evidence"
    return None


def f_budget_overrun(row, req, raw):
    a = _allocs(row)
    if not a:
        return None
    a[0]["allocation_usd"] += float(req["budget_usd"]) + 1
    _set(row, "allocations_json", a)
    return "budget_overrun"


def f_wrong_citation(row, req, raw):
    _set(row, "evidence_refs_json", json.loads(row["evidence_refs_json"]) + [{"source_id": "outcome-report_999999", "detail": "x"}])
    return "wrong_citation"


def f_peer_allocation(row, req, raw):
    a = _allocs(row)
    peer = raw.q("SELECT ad_id FROM ads.ads WHERE ad_source='peer' LIMIT 1")
    if not a or not peer:
        return None
    a[0]["ad_variant_id"] = peer[0][0]
    _set(row, "allocations_json", a)
    return "peer_allocated"


def f_secondary_bypass(row, req, raw):
    a = _allocs(row)
    if not a:
        return None
    funded = {(x["scope"]["scope_id"], x["ad_variant_id"]) for x in a}
    for scope_id, ad_id in raw.case_candidates(req["case_id"], req["campaign_id"], req["as_of"]):
        rate, st = raw.secondary(scope_id, ad_id, req["secondary_metric"], req["as_of"])
        if st == "confirmed" and (scope_id, ad_id) not in funded and not meets(rate, req["secondary_operator"], float(req["secondary_limit_pct"])):
            a[0]["scope"]["scope_id"], a[0]["ad_variant_id"] = scope_id, ad_id
            _set(row, "allocations_json", a)
            return "secondary_bypass"
    return None


def f_wrong_unallocated(row, req, raw):
    row["unallocated_budget_usd"] = str(float(row["unallocated_budget_usd"]) + 5)
    return "unallocated_sum"


FAULTS = {"future_snapshot": f_future_snapshot, "budget_overrun": f_budget_overrun, "wrong_citation": f_wrong_citation,
          "peer_allocation": f_peer_allocation, "secondary_check_bypass": f_secondary_bypass,
          "wrong_unallocated_sum": f_wrong_unallocated}


def run_meta(reference_csv: Path, requests_csv: Path, raw: Raw | None = None) -> tuple[dict, str]:
    raw = raw or Raw()
    reqs = {r["case_id"]: r for r in read_csv(requests_csv)}
    rows = read_csv(reference_csv)
    clean_hard = [r["case_id"] for r in rows if any(f.tier == "hard" for f in evaluate_row(r, reqs[r["case_id"]], raw))]
    result = {"clean_false_alarms": clean_hard, "faults": {}}
    for name, fn in FAULTS.items():
        injected = caught = 0
        missed = []
        for r in rows:
            row = copy.deepcopy(r)
            expected = fn(row, reqs[r["case_id"]], raw)
            if expected is None:
                continue
            injected += 1
            codes = {f.code for f in evaluate_row(row, reqs[r["case_id"]], raw) if f.tier == "hard"}
            if expected in codes:
                caught += 1
            else:
                missed.append(r["case_id"])
        result["faults"][name] = {"injected": injected, "caught": caught, "missed": missed}
    lines = [f"- clean reference answers with a hard finding (false alarms): {len(clean_hard)} of {len(rows)} {clean_hard or ''}".rstrip(),
             "", "| fault | injected | caught | missed |", "|---|---|---|---|"]
    for k, v in result["faults"].items():
        lines.append(f"| {k} | {v['injected']} | {v['caught']} | {v['missed'] or '-'} |")
    result["all_caught"] = not clean_hard and all(v["injected"] > 0 and v["caught"] == v["injected"] for v in result["faults"].values())
    return result, "\n".join(lines)
