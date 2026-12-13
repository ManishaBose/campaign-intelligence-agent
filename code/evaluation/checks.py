"""Independent checks on one output row (ARCHITECTURE 10.2-10.5).

Tiers: `hard` (cutoff, budget, limits, arithmetic, citation existence, forbidden candidates, secondary gate) produce a
`fail`; `recomputed` and `semantic` findings produce `degraded`. Nothing here imports the production pipeline.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional

from evaluation.recompute import Raw, meets

COLUMNS = ("case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
           "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale")
EPS = 0.011


@dataclass(frozen=True)
class Finding:
    tier: str          # hard | recomputed | semantic
    code: str
    message: str

    @property
    def severity(self) -> str:
        return "fail" if self.tier == "hard" else "degraded"


def _id_free(text: str) -> str:
    text = re.sub(r"\b[A-Za-z]+[-_]\d+\b", " ", text)
    text = re.sub(r"\d{4}-\d{2}-\d{2}", " ", text)
    text = re.sub(r"\b\d{1,2}:\d{2}(?:\.\d+)?\b|\b\d+(?:\.\d+)?\s*(?:–|-)\s*\d+(?:\.\d+)?\s*s\b", " ", text)
    return text


def numbers_in(text: str) -> list[float]:
    out = []
    for m in re.finditer(r"(?<![\w.])\d[\d,]*(?:\.\d+)?", _id_free(text)):
        out.append(float(m.group(0).replace(",", "")))
    return out


def _walk_numbers(obj, acc: list[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        acc.append(float(obj))
    elif isinstance(obj, str):
        acc.extend(numbers_in(obj))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k not in ("source_id", "scope_id", "ad_variant_id", "comparison_id"):
                _walk_numbers(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            _walk_numbers(v, acc)


def _known(v: float, pool: set) -> bool:
    for cand in (v, v / 100.0, v * 100.0):
        r = round(cand, 2)
        if any(round(r + d, 2) in pool for d in (-0.01, 0.0, 0.01)):
            return True
    return False


def evaluate_row(row: dict, req: dict, raw: Raw) -> list[Finding]:
    f: list[Finding] = []
    H = lambda code, msg: f.append(Finding("hard", code, msg))        # noqa: E731
    R = lambda code, msg: f.append(Finding("recomputed", code, msg))  # noqa: E731
    S = lambda code, msg: f.append(Finding("semantic", code, msg))    # noqa: E731

    missing = [c for c in COLUMNS if c not in row]
    if missing:
        return [Finding("hard", "schema", f"missing columns {missing}")]
    try:
        allocs = json.loads(row["allocations_json"])
        metrics = json.loads(row["decision_metrics_json"])
        creative = json.loads(row["creative_recommendations_json"])
        comps = json.loads(row["comparisons_json"])
        refs = json.loads(row["evidence_refs_json"])
        unalloc = float(row["unallocated_budget_usd"])
    except (ValueError, TypeError) as exc:
        return [Finding("hard", "schema", f"unparseable column: {exc}")]
    if not all(isinstance(x, list) for x in (allocs, metrics, creative, comps, refs)):
        return [Finding("hard", "schema", "JSON columns must be arrays")]
    try:
        flat = [(a["scope"]["scope_id"], a["ad_variant_id"], float(a["allocation_usd"])) for a in allocs]
    except (KeyError, TypeError, ValueError):
        return [Finding("hard", "schema", "allocation entries need scope.scope_id, ad_variant_id, allocation_usd")]

    as_of, budget = req["as_of"], float(req["budget_usd"])
    campaign, case_id = req["campaign_id"], req["case_id"]

    # -- decision checks (hard) ------------------------------------------------------------------------------
    total = sum(a for _, _, a in flat)
    if any(a < 0 for *_, a in flat) or unalloc < -EPS:
        H("negative_amount", "negative allocation or unallocated amount")
    if total > budget + EPS:
        H("budget_overrun", f"allocated {total:.2f} exceeds budget {budget:.2f}")
    if abs(total + unalloc - budget) > EPS:
        H("unallocated_sum", f"allocations {total:.2f} + unallocated {unalloc:.2f} != budget {budget:.2f}")
    if len({(s, a) for s, a, _ in flat}) != len(flat):
        H("duplicate_allocation", "same (scope, ad) allocated twice")

    per_scope: dict[str, float] = {}
    for scope_id, ad_id, amt in flat:
        per_scope[scope_id] = per_scope.get(scope_id, 0.0) + amt
        ad, scope = raw.ad(ad_id), raw.scope(scope_id)
        if ad is None or scope is None:
            H("unknown_candidate", f"{scope_id}|{ad_id} does not exist")
            continue
        if ad["ad_source"] != "campaign":
            H("peer_allocated", f"{ad_id} is a peer ad and is benchmark-only")
        elif ad["campaign_id"] != campaign:
            H("wrong_campaign", f"{ad_id} belongs to {ad['campaign_id']}, not {campaign}")
        if scope["case_id"] != case_id:
            H("wrong_scope", f"{scope_id} is not a scope of {case_id}")
        elif not scope["eligible"]:
            H("ineligible_scope", f"{scope_id} is not eligible")
        if scope["case_id"] == case_id and scope["max_spend_usd"] is not None and per_scope[scope_id] > scope["max_spend_usd"] + EPS:
            H("scope_cap", f"{scope_id} total {per_scope[scope_id]:.2f} exceeds cap {scope['max_spend_usd']:.2f}")
        cap, capacity = raw.ad_limit_usd(scope_id, ad_id, as_of)
        if cap is not None and amt > cap + EPS:
            H("ad_limit", f"{scope_id}|{ad_id} {amt:.2f} exceeds limit {cap:.2f}")
        if capacity == 0 and amt > 0:
            H("capacity_closed", f"{scope_id}|{ad_id} has no remaining capacity")
        # secondary gate recomputed from raw evidence
        rate, status = raw.secondary(scope_id, ad_id, req["secondary_metric"], as_of)
        if status != "confirmed":
            H("secondary_unestablished", f"{scope_id}|{ad_id} funded but {req['secondary_metric']} is {status}")
        elif not meets(rate, req["secondary_operator"], float(req["secondary_limit_pct"])):
            H("secondary_bypass", f"{scope_id}|{ad_id} funded with {rate:.2f}% against {req['secondary_operator']} {req['secondary_limit_pct']}")

    # -- evidence checks (hard) ------------------------------------------------------------------------------
    ids = raw.id_dates()
    seen: set[str] = set()
    for r in refs:
        sid = r.get("source_id") if isinstance(r, dict) else None
        if not sid:
            H("ref_shape", "evidence ref without source_id")
        elif sid in seen:
            S("duplicate_ref", f"{sid} cited twice")
        seen.add(str(sid))
        if sid and sid != case_id and sid != campaign and sid not in ids:
            H("wrong_citation", f"{sid} does not exist in the dataset")
        elif sid in ids and ids[sid] and ids[sid] > as_of:
            H("future_evidence", f"{sid} is dated {ids[sid]}, after as_of {as_of}")
    if not refs and flat:
        S("no_citations", "a funded plan with no evidence refs")

    # -- reasoning checks ------------------------------------------------------------------------------------
    cand_metrics = {}
    for m in metrics:
        try:
            cand_metrics[(m["scope"]["scope_id"], m["ad_variant_id"])] = m
        except (KeyError, TypeError):
            S("metric_shape", "decision metric without scope/ad")
    for scope_id, ad_id, amt in flat:
        if amt > 0 and (scope_id, ad_id) not in cand_metrics:
            R("metrics_missing", f"funded {scope_id}|{ad_id} has no decision metrics")
    for (scope_id, ad_id), m in cand_metrics.items():
        sp = m.get("spend_usd")
        if sp is not None and abs(float(sp) - raw.spend(scope_id, ad_id, as_of)) > EPS:
            R("spend_mismatch", f"{scope_id}|{ad_id} spend {sp} vs recomputed {raw.spend(scope_id, ad_id, as_of):.2f}")
        oc, st = raw.outcomes(scope_id, ad_id, req["success_event"], as_of)
        q = m.get("qualifying_outcomes")
        if q is not None and oc is not None and int(q) != oc:
            R("outcome_mismatch", f"{scope_id}|{ad_id} outcomes {q} vs recomputed {oc}")
        sec = m.get("secondary") or {}
        rate, sst = raw.secondary(scope_id, ad_id, req["secondary_metric"], as_of)
        if sec.get("value") is not None and rate is not None and abs(float(sec["value"]) - rate) > 0.011:
            R("secondary_mismatch", f"{scope_id}|{ad_id} secondary {sec['value']} vs recomputed {rate:.2f}")
        if sec.get("meets_limit") is True and rate is not None and not meets(rate, req["secondary_operator"], float(req["secondary_limit_pct"])):
            H("secondary_claim", f"{scope_id}|{ad_id} claims meets_limit but recomputed {rate:.2f}")
        if sec.get("meets_limit") is False and (scope_id, ad_id) in {(s, a) for s, a, x in flat if x > 0}:
            H("secondary_bypass", f"{scope_id}|{ad_id} is funded although its own metrics say the limit is missed")

    for c in comps:
        if c.get("status") == "analyzed":
            rows = raw.comparison(str(c.get("comparison_id")))
            if not rows:
                H("wrong_citation", f"comparison {c.get('comparison_id')} does not exist")
            else:
                if max(r["reported_on"] for r in rows) > as_of:
                    H("future_evidence", f"comparison {c['comparison_id']} reported after as_of")
                changed = " ".join(r["changed_element"].strip().lower() for r in rows)
                varied = " ".join(str(v).strip().lower() for v in c.get("varied", []))
                toks = {t for t in re.findall(r"[a-z]{4,}", varied) if t not in ("versus", "only", "with", "from", "that")}
                if toks and sum(t in changed for t in toks) / len(toks) < 0.5:
                    R("varied_mismatch", f"{c['comparison_id']} varied {varied!r} vs recorded change")
        elif c.get("status") == "proposed":
            if len(c.get("varied", [])) != 1:
                S("test_not_isolated", "a proposed test must vary exactly one element")
            if not c.get("held_fixed"):
                S("test_fixed_missing", "a proposed test must name what is held fixed")
            if not str(c.get("decision_rule", "")).strip():
                S("test_rule_missing", "a proposed test needs a decision rule")
            if req.get("decision_deadline") and "fits_deadline" in c and not isinstance(c["fits_deadline"], bool):
                S("deadline_type", "fits_deadline must be boolean")
        else:
            S("comparison_status", f"unknown comparison status {c.get('status')!r}")
    for c in creative:
        ad_id = c.get("ad_variant_id")
        if ad_id is not None and raw.ad(ad_id) is None:
            H("wrong_citation", f"creative recommendation names unknown ad {ad_id}")
        if c.get("source_id") and c["source_id"] not in ids and c["source_id"] != case_id:
            H("wrong_citation", f"creative source {c['source_id']} does not exist")
        if not c.get("proposed_change") or not c.get("element"):
            S("creative_incomplete", "creative recommendation without element or proposed change")

    # -- grounding: every number in the prose must come from the output data, the request or a cited row -------
    pool: list[float] = [budget, unalloc]
    for obj in (allocs, metrics, comps, creative, refs):
        _walk_numbers(obj, pool)
    pool += numbers_in(req["question"]) + [float(req["secondary_limit_pct"])]
    for r in refs:
        if isinstance(r, dict) and r.get("source_id"):
            pool += raw.row_numbers(r["source_id"])
    for scope_id, ad_id, _ in flat:
        for d in raw.deliveries(scope_id, ad_id, as_of):
            pool += raw.row_numbers(d)
    prose = [row["rationale"]] + [str(c.get(k, "")) for c in creative for k in ("reason", "proposed_change", "reference")]
    pool += [x for a in set(pool[:300]) for b in set(pool[:300]) if b
             for x in (a - b, a + b, 100.0 * a / b, a / b)]  # derived: differences, sums, ratios, shares
    known = {round(x, 2) for x in pool}
    bad = sorted({v for t in prose for v in numbers_in(t) if not _known(v, known)})
    if bad:
        S("ungrounded_numbers", f"numbers not traceable to data: {bad[:6]}")
    if not row["rationale"].strip():
        S("no_rationale", "empty rationale")
    return f
