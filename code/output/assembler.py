"""Plan assembler: the eight output columns, built from the canonical solve and the evidence pack.

Numbers (allocations, unallocated budget, decision metrics, evidence details, comparison results, test costs) are
produced here from tool-verified records. The agent contributes only judgement text: the rationale, creative
suggestions and comparison findings / decision rules.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from engine.experiments import available_for_test, estimate_experiment
from models.actions import ComparisonNote, CreativeRec, Finalize
from models.evidence import RawEvidenceBundle
from models.pack import CandidateRecord, EvaluatedEvidencePack
from spec.compiler import CompiledCase

COLUMNS = ("case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
           "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale")
MAX_EVIDENCE_REFS = 80


def num(x: Optional[float]) -> Optional[float]:
    """Integral values print as integers; everything else to two decimals; None stays null."""
    if x is None:
        return None
    x = round(float(x), 2)
    return int(x) if x == int(x) else x


@dataclass
class PlanRow:
    case_id: str
    allocations: list[dict]
    unallocated_budget_usd: float
    decision_metrics: list[dict]
    creative_recommendations: list[dict]
    comparisons: list[dict]
    evidence_refs: list[dict]
    rationale: str
    notes: list[str] = field(default_factory=list)

    def to_record(self) -> dict[str, str]:
        dump = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
        return {"case_id": self.case_id, "allocations_json": dump(self.allocations),
                "unallocated_budget_usd": json.dumps(self.unallocated_budget_usd),
                "decision_metrics_json": dump(self.decision_metrics),
                "creative_recommendations_json": dump(self.creative_recommendations),
                "comparisons_json": dump(self.comparisons), "evidence_refs_json": dump(self.evidence_refs),
                "rationale": self.rationale}


# -- allocations / metrics ----------------------------------------------------------------------------------
def allocations_json(pack: EvaluatedEvidencePack) -> list[dict]:
    return [{"ad_variant_id": a.ad_id, "scope": {"scope_id": a.scope_id}, "allocation_usd": num(a.allocation_usd)}
            for a in pack.canonical.allocations]


def _primary(pack: EvaluatedEvidencePack, c: CandidateRecord) -> dict:
    obj = getattr(pack.objective, "value", pack.objective)
    if obj == "cost_per_outcome":
        name, unit, value = "cost_per_outcome", "USD", c.cost_per_outcome_usd
    elif obj == "max_confirmed_outcomes":
        name, unit, value = "max_confirmed_outcomes", "count", c.outcomes
    else:
        name, unit = "net_value", "USD"
        value = None if c.outcomes is None or c.net_value_per_outcome_usd is None \
            else c.outcomes * c.net_value_per_outcome_usd - c.spend_usd
    status = getattr(c.outcome_status, "value", c.outcome_status)
    return {"name": name, "value": num(value), "unit": unit, "status": status}


def _secondary(cr) -> dict:
    return {"name": cr.metric, "value": num(cr.rate_pct), "unit": "percent",
            "status": getattr(cr.status, "value", cr.status), "operator": cr.operator,
            "limit": num(cr.limit_pct), "meets_limit": cr.meets_limit}


def decision_metrics_json(pack: EvaluatedEvidencePack) -> list[dict]:
    out = []
    for c in pack.candidates:
        if not c.constraints:
            continue
        row = {"ad_variant_id": c.ad_id, "scope": {"scope_id": c.scope_id}, "spend_usd": num(c.spend_usd),
               "qualifying_outcomes": c.outcomes, "primary": _primary(pack, c),
               "secondary": _secondary(c.constraints[0])}
        if len(c.constraints) > 1:
            row["additional_secondary"] = [_secondary(cr) for cr in c.constraints[1:]]
        out.append(row)
    return out


# -- evidence refs --------------------------------------------------------------------------------------------
class _Index:
    def __init__(self, bundle: RawEvidenceBundle):
        self.scopes = {s.scope_id: s for s in bundle.scopes}
        self.deliveries = {d.delivery_id: d for d in bundle.deliveries}
        self.outcomes = {r.report_id: r for r in bundle.outcome_reports}
        self.secondaries = {r.report_id: r for r in bundle.secondary_reports}
        self.limits = {r.limit_id: r for r in bundle.limits}
        self.segments = {r.segment_report_id: r for r in bundle.segments}
        self.ads = {a.ad_id: a for a in bundle.ads}

    def _where(self, delivery_id: str) -> str:
        d = self.deliveries.get(delivery_id)
        return f"{d.ad_id} in {d.scope_id}" if d else delivery_id

    def detail(self, handle: str) -> Optional[str]:
        if handle in self.scopes:
            s = self.scopes[handle]
            place = s.region or s.country
            cap = "No spend cap stated." if s.max_spend_usd is None else f"Spend cap ${num(s.max_spend_usd)}."
            elig = {True: "Eligible", False: "Ineligible", None: "Eligibility unstated for"}[s.eligible]
            return f"{elig} placement in {place} ({s.audience}). {cap}"
        if handle in self.limits:
            lim = self.limits[handle]
            parts = []
            if lim.max_spend_usd is not None:
                parts.append(f"max spend ${num(lim.max_spend_usd)}")
            if lim.remaining_capacity is not None:
                parts.append(f"{lim.remaining_capacity} remaining capacity")
            return f"Limit for {lim.ad_id} in {lim.scope_id}: {', '.join(parts) or 'no numeric cap'} (effective {lim.effective_on})."
        if handle in self.outcomes:
            r = self.outcomes[handle]
            what = "qualifying outcomes" if r.stage == "outcome" else "funnel events"
            if r.count is None:
                return f"{r.event} count for {self._where(r.delivery_id)} is pending" + \
                       (f" and settles on {r.settles_on}." if r.settles_on else ".")
            return f"{r.count} {what} ({r.event}) for {self._where(r.delivery_id)}."
        if handle in self.secondaries:
            r = self.secondaries[handle]
            if r.numerator is None or r.denominator is None:
                return f"{r.metric} for {self._where(r.delivery_id)} is pending" + \
                       (f" and settles on {r.settles_on}." if r.settles_on else ".")
            return f"{r.metric}: {r.numerator} of {r.denominator} reviewed over {r.window_days} days for {self._where(r.delivery_id)}."
        if handle in self.segments:
            r = self.segments[handle]
            return (f"Video segment {r.segment_start_ms}-{r.segment_end_ms} ms of {self._where(r.delivery_id)}: "
                    f"{r.playbacks_at_start} starts, {r.playbacks_at_end} reached the end.")
        if handle in self.ads:
            return f"Ad {handle} copy and creative."
        return None


def evidence_refs_json(pack: EvaluatedEvidencePack, bundle: RawEvidenceBundle, extra_handles=()) -> list[dict]:
    idx = _Index(bundle)
    first = pack.constraints[0] if pack.constraints else None
    lim = f"; {first['metric']} {first['operator']} {num(first['limit_pct'])}%" if first else ""
    refs = [{"source_id": pack.case_id,
             "detail": f"Budget ${num(pack.budget_usd)}, evidence cutoff {pack.as_of}, objective "
                       f"{getattr(pack.objective, 'value', pack.objective)}{lim}."}]
    seen = {pack.case_id}

    def add(handle: str, detail: Optional[str] = None) -> None:
        if handle in seen or len(refs) >= MAX_EVIDENCE_REFS:
            return
        d = detail or idx.detail(handle)
        if d:
            seen.add(handle)
            refs.append({"source_id": handle, "detail": d})

    for comp in pack.comparisons:  # recorded comparisons first so the reference cap never drops them
        an = comp.analysis
        add(an.comparison_id, f"Comparison {an.comparison_id}: " + ("; ".join(an.varied) or "arms compared") + ".")
    ordered = sorted(pack.candidates, key=lambda c: (-c.canonical_allocation_usd, not c.fundable, c.scope_id, c.ad_id))
    for c in ordered:
        for h in (c.scope_id, c.limit_id):
            if h:
                add(h)
        for h in c.evidence_handles:
            if h in idx.outcomes or h in idx.secondaries:
                add(h)
    for comp in pack.comparisons:
        an = comp.analysis
        add(an.comparison_id, f"Comparison {an.comparison_id}: " + ("; ".join(an.varied) or "arms compared") + ".")
    for h in extra_handles:
        add(h)
    return refs


# -- comparisons / creative ----------------------------------------------------------------------------------
def _arm_result(arm) -> dict:
    p = arm.pooled
    out: dict[str, Any] = {"arm_id": arm.arm_id, "delivery_ids": list(arm.delivery_ids),
                           "included_delivery_ids": list(arm.included_delivery_ids),
                           "excluded_delivery_ids": [e.delivery_id for e in arm.excluded]}
    if p is not None:
        out.update(spend_usd=num(p.spend_usd), qualifying_outcomes=p.outcomes, cost_per_outcome=num(p.cost_per_outcome),
                   outcome_status=getattr(p.outcome_status, "value", p.outcome_status),
                   secondary_numerator=p.secondary_numerator, secondary_denominator=p.secondary_denominator,
                   secondary_rate_pct=num(p.secondary_rate_pct),
                   secondary_status=getattr(p.secondary_status, "value", p.secondary_status),
                   meets_limit=arm.meets_limit)
    return out


def analyzed_comparison(pack: EvaluatedEvidencePack, note: ComparisonNote) -> Optional[dict]:
    rec = next((c for c in pack.comparisons if c.analysis.comparison_id == note.comparison_id), None)
    if rec is None:
        return None
    an = rec.analysis
    return {"status": "analyzed", "comparison_id": an.comparison_id, "arms": [a.arm_id for a in an.arms],
            "varied": list(an.varied), "held_fixed": list(an.held_fixed), "finding": note.finding,
            "arm_results": [_arm_result(a) for a in an.arms], "isolated_variable": an.isolated_variable,
            "design_flags": list(an.flags)}


def proposed_comparison(pack: EvaluatedEvidencePack, compiled: CompiledCase, note: ComparisonNote) -> dict:
    row: dict[str, Any] = {"status": "proposed", "comparison_id": None, "arms": list(note.arms),
                           "varied": list(note.varied), "held_fixed": list(note.held_fixed)}
    design = compiled.experiment_design
    if design is not None:
        est = estimate_experiment(design, available_for_test(pack.budget_usd, pack.canonical.allocated_usd))
        row.update(estimated_cost_usd=num(est.estimated_cost_usd), available_for_test_usd=num(est.available_for_test_usd),
                   fits_budget=est.fits_budget)
        if est.fits_deadline is not None:
            row["fits_deadline"] = est.fits_deadline
        if est.result_ready_on is not None:
            row["result_ready_on"] = est.result_ready_on
        if design.required_per_arm is not None:
            row["required_per_arm"] = design.required_per_arm
        if est.capacity_ok is not None:
            row["capacity_ok"] = est.capacity_ok
        if not est.fits_budget:
            row["shortfall_usd"] = num(est.shortfall_usd)
    row["decision_rule"] = note.decision_rule
    return row


def creative_json(recs: tuple[CreativeRec, ...]) -> list[dict]:
    out = []
    for r in recs:
        row: dict[str, Any] = {"ad_variant_id": r.ad_id, "element": r.element, "proposed_change": r.proposed_change,
                               "reference": r.reference}
        if r.reason:
            row["reason"] = r.reason
        if r.source_id:
            row["source_id"] = r.source_id
        out.append(row)
    return out


def assemble(pack: EvaluatedEvidencePack, bundle: RawEvidenceBundle, compiled: CompiledCase, f: Finalize) -> PlanRow:
    comparisons: list[dict] = []
    notes: list[str] = []
    for n in f.comparisons:
        if n.status == "analyzed":
            row = analyzed_comparison(pack, n)
            if row is None:
                notes.append(f"dropped analyzed note for unknown comparison {n.comparison_id!r}")
            else:
                comparisons.append(row)
        else:
            comparisons.append(proposed_comparison(pack, compiled, n))
    from output.fallback import _finding  # recorded comparisons are always reported; deterministic finding if the agent skipped one
    have = {c["comparison_id"] for c in comparisons if c["status"] == "analyzed"}
    for rec in pack.comparisons:
        if rec.analysis.comparison_id not in have:
            row = analyzed_comparison(pack, ComparisonNote(status="analyzed", comparison_id=rec.analysis.comparison_id,
                                                           finding=_finding(rec.analysis)))
            if row is not None:
                comparisons.insert(0, row)
    extra = [*f.cited_handles, *(r.source_id for r in f.creative_recommendations if r.source_id)]
    return PlanRow(
        case_id=pack.case_id, allocations=allocations_json(pack),
        unallocated_budget_usd=num(pack.canonical.unallocated_usd), decision_metrics=decision_metrics_json(pack),
        creative_recommendations=creative_json(f.creative_recommendations), comparisons=comparisons,
        evidence_refs=evidence_refs_json(pack, bundle, extra), rationale=f.rationale.strip(), notes=notes)


def conservative_row(case_id: str, budget_usd: float, reason: str) -> PlanRow:
    """Irrecoverable case: fund nothing, say why. Never a guess."""
    return PlanRow(case_id=case_id, allocations=[], unallocated_budget_usd=num(budget_usd), decision_metrics=[],
                   creative_recommendations=[], comparisons=[], evidence_refs=[],
                   rationale=f"No allocation recommended: the evidence could not be verified. {reason}".strip(),
                   notes=["conservative_row"])
