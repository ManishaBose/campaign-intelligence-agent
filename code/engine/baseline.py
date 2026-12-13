"""Deterministic baseline plan (no agent) and its structural validator."""
from __future__ import annotations

from engine.allocation import verify_allocation
from engine.pack import canonical_problem
from models.evidence import RawEvidenceBundle
from models.pack import EvaluatedEvidencePack
from models.spec import RequirementSpec
from spec.compiler import CompiledCase, compile_spec


def compile_without_spec(bundle: RawEvidenceBundle) -> CompiledCase:
    """Degraded path when no spec validated: an empty spec, so only the request-level limit and limit-text terms apply."""
    case = compile_spec(RequirementSpec(rules=[], sentence_map=[], requested_outputs=[], unresolved=[]), bundle)
    case.notes.append("degraded: no validated requirement spec; request-level secondary limit only")
    return case


def structural_check(pack: EvaluatedEvidencePack, compiled: CompiledCase) -> list[str]:
    """Independent re-verification of the canonical plan against the pack. Empty list = structurally valid."""
    errs: list[str] = []
    canon = pack.canonical
    if not canon.canonical:
        errs.append("plan is not canonical")
    errs += verify_allocation(canonical_problem(compiled, pack.restrictions), list(canon.allocations))
    total = round(sum(a.allocation_usd for a in canon.allocations), 2)
    if abs(total - canon.allocated_usd) > 0.005:
        errs.append("allocated_usd does not equal the sum of lines")
    if abs(round(canon.allocated_usd + canon.unallocated_usd, 2) - pack.budget_usd) > 0.005:
        errs.append("allocated + unallocated != budget")
    peer_ads = {p.ad_id for p in pack.peers}
    for a in canon.allocations:
        rec = pack.candidate(a.scope_id, a.ad_id)
        if rec is None:
            errs.append(f"{a.scope_id}|{a.ad_id}: not a pack candidate")
            continue
        if not rec.fundable:
            errs.append(f"{a.scope_id}|{a.ad_id}: funded but disposition {rec.disposition}")
        if rec.meets_limit is not True and pack.constraints:
            errs.append(f"{a.scope_id}|{a.ad_id}: secondary limit not established")
        if a.ad_id in peer_ads:
            errs.append(f"{a.scope_id}|{a.ad_id}: peer ad funded")
    return errs
