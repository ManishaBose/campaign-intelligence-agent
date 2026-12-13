"""Glue: raw bundle + compiled requirements -> EvaluatedEvidencePack with a canonical solve (no LLM involved)."""
from __future__ import annotations

from collections import defaultdict
from typing import Iterable, Optional

from engine.ab_analysis import analyze_comparison
from engine.allocation import OptimizationProblem, solve
from engine.eligibility import CandidateEvaluation, Disposition
from engine.metrics import ctr_pct, cpc, cpm, outcomes_per_100, safe_div
from engine.peers import build_peer_benchmarks
from models.evidence import PeerEvidence, RawEvidenceBundle
from models.pack import (EXCLUDED_BY_RULE, FINDING_RESTRICTED, AcceptedRestriction, CandidateRecord,
                         ComparisonRecord, EvaluatedEvidencePack, ReferenceAssessment, SegmentTable, SegmentView)
from spec.compiler import CompiledCase


def citable_handles(bundle: RawEvidenceBundle, peers: PeerEvidence) -> frozenset:
    """Client catalog plus the cutoff-visible peer evidence, which may be cited as benchmark context only."""
    ids = set(bundle.catalog.all_ids())
    for group, attr in ((peers.ads, "ad_id"), (peers.scopes, "scope_id"), (peers.deliveries, "delivery_id"),
                        (peers.outcome_reports, "report_id"), (peers.secondary_reports, "report_id")):
        ids |= {getattr(x, attr) for x in group}
    return frozenset(ids)


def restricted_keys(evals: Iterable[CandidateEvaluation], restrictions: Iterable[AcceptedRestriction]) -> frozenset:
    out = set()
    for r in restrictions:
        for e in evals:
            if e.ad_id == r.ad_id and (r.scope_id is None or e.scope_id == r.scope_id):
                out.add(e.key)
    return frozenset(out)


def apply_restrictions(problem: OptimizationProblem, keys: frozenset) -> OptimizationProblem:
    """Drop restricted candidates/blocks from the problem; group caps keep only live keys."""
    if not keys:
        return problem
    return problem.model_copy(update={
        "candidates": tuple(c for c in problem.candidates if c.key not in keys),
        "blocks": tuple(b for b in problem.blocks if (b.scope_id, b.ad_id) not in keys),
    })


def canonical_problem(compiled: CompiledCase, restrictions: Iterable[AcceptedRestriction] = ()) -> OptimizationProblem:
    keys = restricted_keys(compiled.evaluations, restrictions)
    return apply_restrictions(compiled.problem, keys)


def _segment_tables(bundle: RawEvidenceBundle) -> tuple[SegmentTable, ...]:
    dmap = {d.delivery_id: d for d in bundle.deliveries}
    by_delivery: dict[str, list] = defaultdict(list)
    for s in bundle.segments:
        by_delivery[s.delivery_id].append(s)
    tables = []
    for did in sorted(by_delivery):
        d = dmap.get(did)
        if d is None:
            continue
        rows = sorted(by_delivery[did], key=lambda s: s.segment_start_ms)
        views = tuple(SegmentView(
            segment_report_id=s.segment_report_id, start_ms=s.segment_start_ms, end_ms=s.segment_end_ms,
            playbacks_at_start=s.playbacks_at_start, playbacks_at_end=s.playbacks_at_end,
            retention_pct=None if not s.playbacks_at_start else round(s.playbacks_at_end / s.playbacks_at_start * 100, 4),
            cta_clicks=s.cta_clicks,
            cta_per_100_starts=None if s.cta_clicks is None or not s.playbacks_at_start
            else round(s.cta_clicks / s.playbacks_at_start * 100, 4),
        ) for s in rows)
        tables.append(SegmentTable(delivery_id=did, ad_id=d.ad_id, scope_id=d.scope_id, segments=views,
                                   evidence_handles=tuple(sorted({did, d.ad_id, d.scope_id,
                                                                  *(s.segment_report_id for s in rows)}))))
    return tuple(tables)


def build_pack(bundle: RawEvidenceBundle, peers: PeerEvidence, compiled: CompiledCase, *, version: int = 1,
               restrictions: Iterable[AcceptedRestriction] = (), extra_notes: Iterable[str] = ()) -> EvaluatedEvidencePack:
    req = bundle.context.request
    restrictions = tuple(restrictions)
    restricted = restricted_keys(compiled.evaluations, restrictions)
    problem = apply_restrictions(compiled.problem, restricted)
    canonical = solve(problem, canonical=True)
    allocated = {(a.scope_id, a.ad_id): a.allocation_usd for a in canonical.allocations}
    scope_caps = dict(problem.scope_caps)
    value_per_outcome = {c.key: c.net_value_per_outcome_usd for c in problem.candidates}

    records: list[CandidateRecord] = []
    for e in compiled.evaluations:
        disposition = e.disposition.value
        reasons = list(e.reasons)
        if e.fundable and e.key in compiled.excluded_keys:
            disposition, reasons = EXCLUDED_BY_RULE, ["excluded by a validated requirement or for lack of a contribution value (see notes)"]
        elif e.fundable and e.key in restricted:
            disposition, reasons = FINDING_RESTRICTED, ["restricted by an accepted finding"]
        fundable = disposition == Disposition.ELIGIBLE.value
        p = e.pooled
        lim = e.resolved_limit
        handles = {e.scope_id, e.ad_id, *p.delivery_ids, *p.outcome_report_ids, *p.secondary_report_ids}
        for cr in e.constraint_results:
            handles |= set(cr.report_ids)
        if lim is not None:
            handles.add(lim.limit_id)
        records.append(CandidateRecord(
            scope_id=e.scope_id, ad_id=e.ad_id, disposition=disposition, reasons=tuple(reasons), fundable=fundable,
            delivery_ids=tuple(p.delivery_ids), spend_usd=p.spend_usd, impressions=p.impressions, clicks=p.clicks,
            ctr_pct=ctr_pct(p.clicks, p.impressions), cpc_usd=cpc(p.spend_usd, p.clicks),
            cpm_usd=cpm(p.spend_usd, p.impressions), outcomes=p.outcomes, outcome_status=p.outcome_status,
            cost_per_outcome_usd=p.cost_per_outcome, outcomes_per_100_usd=outcomes_per_100(p.outcomes, p.spend_usd),
            net_value_per_outcome_usd=value_per_outcome.get(e.key),
            constraints=e.constraint_results, meets_limit=e.meets_limit,
            limit_id=None if lim is None else lim.limit_id,
            ad_limit_usd=None if lim is None else lim.max_spend_usd,
            remaining_capacity=None if lim is None else lim.remaining_capacity,
            scope_cap_usd=scope_caps.get(e.scope_id),
            group_caps=tuple(g.name for g in problem.group_caps if e.key in g.keys),
            canonical_allocation_usd=allocated.get(e.key, 0.0),
            evidence_handles=tuple(sorted(handles)),
        ))

    # comparisons visible at the cutoff, analysed against the primary constraint
    c0 = compiled.constraints[0] if compiled.constraints else None
    d_by_id = {d.delivery_id: d for d in bundle.deliveries}
    comparisons = []
    for cid in sorted(bundle.catalog.comparison_ids):
        if c0 is None:
            break
        an = analyze_comparison(cid, bundle.ab_arms, bundle.deliveries, bundle.outcome_reports,
                                bundle.secondary_reports, as_of=bundle.context.as_of, success_event=req.success_event,
                                secondary_metric=c0.metric, operator=c0.operator, limit_pct=c0.limit_pct)
        dids = {did for a in an.arms for did in a.delivery_ids}
        ads = sorted({d_by_id[x].ad_id for x in dids if x in d_by_id})
        scs = sorted({d_by_id[x].scope_id for x in dids if x in d_by_id})
        handles = {cid, *dids, *ads, *scs}
        for a in an.arms:
            if a.pooled is not None:
                handles |= set(a.pooled.outcome_report_ids) | set(a.pooled.secondary_report_ids)
        comparisons.append(ComparisonRecord(analysis=an, ad_ids=tuple(ads), scope_ids=tuple(scs),
                                            evidence_handles=tuple(sorted(handles))))

    windows = {w for e in compiled.evaluations for w in e.pooled.secondary_window_days}
    peer_records = build_peer_benchmarks(bundle, peers, windows, secondary_metric=(c0.metric if c0 else req.secondary_metric))

    reference: Optional[ReferenceAssessment] = None
    if compiled.reference_delivery_id is not None:
        rid = compiled.reference_delivery_id
        d = d_by_id.get(rid)
        if d is None:
            reference = ReferenceAssessment(delivery_id=rid, visible=False, scope_id=None, ad_id=None, disposition=None,
                                            reasons=(), note="reference delivery is not visible at the cutoff")
        else:
            rec = next((r for r in records if r.key == (d.scope_id, d.ad_id)), None)
            reference = ReferenceAssessment(
                delivery_id=rid, visible=True, scope_id=d.scope_id, ad_id=d.ad_id,
                disposition=None if rec is None else rec.disposition, reasons=() if rec is None else rec.reasons,
                note="benchmark subject only; never funded by this role")

    return EvaluatedEvidencePack(
        version=version, case_id=req.case_id, as_of=bundle.context.as_of, objective=req.objective,
        budget_usd=req.budget_usd,
        constraints=tuple(c.model_dump() for c in compiled.constraints), min_confirmed=compiled.min_confirmed,
        candidates=tuple(records), peers=peer_records, comparisons=tuple(comparisons),
        segment_tables=_segment_tables(bundle), reference=reference, canonical=canonical, restrictions=restrictions,
        notes=tuple([*compiled.notes, *extra_notes]),
    )
