"""Deterministic Finalize for the no-agent paths: used when the agent hits a limit, fails, or LLMs are disabled.

The numbers are identical to an agent-authored plan (they come from the canonical solve); only the prose is a
plain template built from pack facts, so it never states anything the pack does not contain.
"""
from __future__ import annotations

from models.actions import ComparisonNote, Finalize
from models.pack import EvaluatedEvidencePack
from output.assembler import num


def template_rationale(pack: EvaluatedEvidencePack) -> str:
    funded = [c for c in pack.candidates if c.canonical_allocation_usd > 0]
    if funded:
        parts = [f"Fund {c.ad_id} in {c.scope_id} with ${num(c.canonical_allocation_usd)}" for c in funded]
        text = "; ".join(parts) + f". ${num(pack.canonical.unallocated_usd)} of the ${num(pack.budget_usd)} stays unallocated."
    else:
        text = f"No ad qualifies for funding, so the full ${num(pack.budget_usd)} stays unallocated."
    blocked = [c for c in pack.candidates if not c.fundable]
    if blocked:
        text += f" {len(blocked)} placement(s) are not fundable under the stated limits and evidence rules."
    return text


def deterministic_finalize(pack: EvaluatedEvidencePack) -> Finalize:
    dispositions = {f"{c.scope_id}|{c.ad_id}": ("fund" if c.canonical_allocation_usd > 0 else "do_not_fund")
                    for c in pack.candidates}
    comps = tuple(ComparisonNote(status="analyzed", comparison_id=c.analysis.comparison_id,
                                 finding=_finding(c.analysis)) for c in pack.comparisons)
    return Finalize(solver_result_handle=pack.canonical.handle, dispositions=dispositions,
                    rationale=template_rationale(pack), cited_handles=(), comparisons=comps)


def _finding(an) -> str:
    bits = []
    for a in an.arms:
        p = a.pooled
        if p is None:
            continue
        cpo = "n/a" if p.cost_per_outcome is None else f"${num(p.cost_per_outcome)} per outcome"
        sec = "secondary result pending" if a.meets_limit is None else ("meets the limit" if a.meets_limit else "misses the limit")
        bits.append(f"{a.arm_id}: {cpo}, {sec}")
    return "; ".join(bits) or "Comparison recorded; no pooled result available."
