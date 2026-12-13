"""Output validator (ARCHITECTURE 6.8). Hard issues make a plan invalid; requested-output gaps are reported separately
so the agent can be asked once to fill them and the plan can be marked `degraded` if it still does not."""
from __future__ import annotations

from dataclasses import dataclass, field

from engine.baseline import structural_check
from engine.pack import citable_handles
from models.evidence import PeerEvidence, RawEvidenceBundle
from models.pack import EvaluatedEvidencePack
from models.spec import RequestedOutput
from output.assembler import COLUMNS, PlanRow
from spec.compiler import CompiledCase


@dataclass
class Validation:
    hard: list[str] = field(default_factory=list)       # the plan breaks an invariant
    missing: list[str] = field(default_factory=list)    # a requested output has no content

    @property
    def ok(self) -> bool:
        return not self.hard and not self.missing


def _shape_errors(row: PlanRow) -> list[str]:
    errs = []
    if tuple(row.to_record()) != COLUMNS:
        errs.append("columns do not match the output contract")
    for a in row.allocations:
        if set(a) != {"ad_variant_id", "scope", "allocation_usd"} or "scope_id" not in a["scope"]:
            errs.append(f"allocation shape: {a}")
    for m in row.decision_metrics:
        if not {"ad_variant_id", "scope", "primary", "secondary"} <= set(m):
            errs.append(f"decision metric shape: {m.get('ad_variant_id')}")
            continue
        if not {"name", "value", "unit", "status"} <= set(m["primary"]):
            errs.append("primary metric fields")
        if not {"name", "value", "unit", "status", "operator", "limit", "meets_limit"} <= set(m["secondary"]):
            errs.append("secondary metric fields")
    for c in row.creative_recommendations:
        if not {"ad_variant_id", "element", "proposed_change", "reference"} <= set(c):
            errs.append("creative recommendation fields")
    for c in row.comparisons:
        need = {"status", "comparison_id", "arms", "varied", "held_fixed"}
        need |= {"finding"} if c.get("status") == "analyzed" else {"decision_rule"}
        if not need <= set(c):
            errs.append(f"comparison fields ({c.get('status')})")
        if c.get("status") == "proposed" and c.get("comparison_id") is not None:
            errs.append("proposed comparison must have comparison_id null")
        if c.get("status") == "proposed" and not c.get("decision_rule"):
            errs.append("proposed comparison needs a decision_rule")
        if c.get("status") == "analyzed" and not c.get("finding"):
            errs.append("analyzed comparison needs a finding")
    for r in row.evidence_refs:
        if not r.get("source_id") or not r.get("detail"):
            errs.append("evidence ref needs source_id and detail")
    if not row.rationale:
        errs.append("rationale is empty")
    return errs


def validate_row(row: PlanRow, pack: EvaluatedEvidencePack, compiled: CompiledCase, bundle: RawEvidenceBundle,
                 peers: PeerEvidence) -> Validation:
    v = Validation()
    v.hard += _shape_errors(row)
    v.hard += structural_check(pack, compiled)

    canon = {(a.scope_id, a.ad_id): round(a.allocation_usd, 2) for a in pack.canonical.allocations}
    got = {(a["scope"]["scope_id"], a["ad_variant_id"]): round(float(a["allocation_usd"]), 2) for a in row.allocations}
    if got != canon:
        v.hard.append("allocations differ from the canonical solve")
    if abs(sum(got.values()) + float(row.unallocated_budget_usd) - pack.budget_usd) > 0.005:
        v.hard.append("allocations + unallocated != budget")
    cands = {c.key for c in pack.candidates}
    got_metrics = [(m["scope"]["scope_id"], m["ad_variant_id"]) for m in row.decision_metrics]
    if len(got_metrics) != len(set(got_metrics)) or not set(got_metrics) <= cands:
        v.hard.append("decision metrics repeat or invent a candidate")
    for key in got:
        if key not in set(got_metrics):
            v.hard.append(f"funded {key} has no decision metrics")

    citable = citable_handles(bundle, peers)
    ids = [r["source_id"] for r in row.evidence_refs]
    for i in ids:
        if i not in citable and i != pack.case_id:
            v.hard.append(f"evidence ref {i} is outside the visible catalog")
    if len(ids) != len(set(ids)):
        v.hard.append("duplicate evidence refs")

    # nothing cited may be dated after the cutoff
    as_of = bundle.context.as_of
    dated = {r.report_id: r.reported_on for r in (*bundle.outcome_reports, *bundle.secondary_reports,
                                                   *peers.outcome_reports, *peers.secondary_reports)}
    dated.update({r.limit_id: r.reported_on for r in bundle.limits})
    dated.update({r.segment_report_id: r.reported_on for r in bundle.segments})
    for i in ids:
        if i in dated and dated[i] > as_of:
            v.hard.append(f"{i} is dated after the cutoff")

    for c in row.creative_recommendations:
        if c["ad_variant_id"] is not None and c["ad_variant_id"] not in bundle.catalog.ad_ids:
            v.hard.append(f"creative recommendation names unknown ad {c['ad_variant_id']}")
        if c.get("source_id") and c["source_id"] not in citable:
            v.hard.append(f"creative source {c['source_id']} is outside the visible catalog")
    v.hard += [n for n in row.notes if n.startswith("dropped")]

    wanted = set(compiled.requested_outputs)
    if RequestedOutput.CREATIVE_RECOMMENDATION in wanted and not row.creative_recommendations:
        v.missing.append("a creative recommendation was requested: add an entry to `creative_recommendations` "
                         "(element, proposed_change, reference, reason, source_id)")
    if RequestedOutput.PROPOSE_TEST in wanted and not any(c["status"] == "proposed" for c in row.comparisons):
        v.missing.append("a proposed test was requested: add a `comparisons` entry with status 'proposed', arms, "
                         "varied, held_fixed and decision_rule (not only `test_recommendation`)")
    if (RequestedOutput.COMPLETED_COMPARISON_REVIEW in wanted and pack.comparisons
            and not any(c["status"] == "analyzed" for c in row.comparisons)):
        v.missing.append("a review of the completed comparison was requested: add a `comparisons` entry with status "
                         "'analyzed', the recorded comparison_id and your finding")
    return v
