"""Compile a validated RequirementSpec plus the raw evidence into an executable CompiledCase.

The LLM never writes numbers into the optimization problem: group caps, blocks, contribution terms and exclusions
are all resolved here from validated parameters and the evidence rows. Contribution values and block prices found in
limit text are read with the deterministic parser (`parse_limit_terms`), which doubles as a cross-check of the spec.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from engine.allocation import (Block, GroupCap, OptimizationProblem, block_net_value, build_problem,
                               project_block_outcomes)
from engine.eligibility import CandidateEvaluation, SecondaryConstraint, evaluate_candidates
from engine.experiments import ExperimentDesign
from engine.limits import ScopeCapVersion, effective_group_cap, parse_limit_terms
from models.evidence import RawEvidenceBundle
from models.spec import RequirementSpec, RequestedOutput, RuleKind


@dataclass
class CompiledCase:
    constraints: list[SecondaryConstraint]
    min_confirmed: Optional[int]
    evaluations: list[CandidateEvaluation]
    problem: OptimizationProblem
    excluded_keys: frozenset
    reference_delivery_id: Optional[str] = None
    reference_visible: Optional[bool] = None
    experiment_design: Optional[ExperimentDesign] = None
    stress_mode: Optional[str] = None
    stress_k: Optional[int] = None
    conditional_test_ad_ids: tuple[str, ...] = ()
    requested_outputs: tuple[RequestedOutput, ...] = ()
    notes: list[str] = field(default_factory=list)


def _match_markets(bundle: RawEvidenceBundle, markets: list[str]) -> set[str]:
    wanted = [m.lower() for m in markets]
    out = set()
    for s in bundle.scopes:
        hay = " ".join(x for x in (s.region, s.country, s.audience) if x).lower()
        if any(w in hay for w in wanted):
            out.add(s.scope_id)
    return out


def compile_spec(spec: RequirementSpec, bundle: RawEvidenceBundle) -> CompiledCase:
    req = bundle.context.request
    notes: list[str] = []
    rules = spec.rules

    constraints = [SecondaryConstraint(metric=req.secondary_metric, operator=req.secondary_operator,
                                       limit_pct=req.secondary_limit_pct)]
    min_confirmed: Optional[int] = None
    for r in rules:
        if r.kind is RuleKind.SECONDARY_CONSTRAINT:
            c = SecondaryConstraint(metric=r.params.metric, operator=r.params.operator, limit_pct=r.params.limit_pct)
            if c not in constraints:
                constraints.append(c)
        elif r.kind is RuleKind.MIN_CONFIRMED_OUTCOMES:
            min_confirmed = r.params.n if min_confirmed is None else max(min_confirmed, r.params.n)

    evaluations = evaluate_candidates(bundle, constraints=constraints, min_confirmed=min_confirmed)

    excluded: set = set()
    for r in rules:
        if r.kind is not RuleKind.EXCLUDE_CANDIDATES:
            continue
        scopes = set(r.params.scope_ids) | _match_markets(bundle, r.params.markets)
        if r.params.markets and not scopes - set(r.params.scope_ids):
            notes.append(f"{r.rule_id}: markets {r.params.markets} matched no scope")
        ads = set(r.params.ad_ids)
        for ev in evaluations:
            by_scope = ev.scope_id in scopes if scopes else None
            by_ad = ev.ad_id in ads if ads else None
            checks = [c for c in (by_scope, by_ad) if c is not None]
            if checks and all(checks):
                excluded.add(ev.key)

    fundable = [e for e in evaluations if e.fundable and e.key not in excluded]

    group_caps: list[GroupCap] = []
    for r in rules:
        if r.kind is not RuleKind.GROUP_CAP:
            continue
        cap = effective_group_cap([ScopeCapVersion(effective_on=v.effective_on, amount_usd=v.amount_usd)
                                   for v in r.params.cap_versions], req.as_of)
        keys = tuple(sorted(e.key for e in fundable if e.ad_id in set(r.params.ad_ids)
                            and (not r.params.scope_ids or e.scope_id in set(r.params.scope_ids))))
        if cap is None:
            notes.append(f"{r.rule_id}: no cap version effective at {req.as_of}; cap not applied")
        elif keys:
            group_caps.append(GroupCap(name=r.rule_id, keys=keys, cap_usd=cap))

    # contribution per qualifying outcome: question-stated ad values, else the limit text, else the request value
    stated = {a.ad_id: a.amount_usd for r in rules if r.kind is RuleKind.CONTRIBUTION_TERMS for a in r.params.ad_values}
    incentive = req.incentive_cost_usd or 0.0
    net_by_key: dict = {}
    contribution_by_key: dict = {}
    for ev in fundable:
        c = stated.get(ev.ad_id)
        if c is None and ev.resolved_limit is not None:
            c = parse_limit_terms(ev.resolved_limit.reason).contribution_per_outcome_usd
        if c is None:
            c = req.outcome_value_usd
        if c is not None:
            contribution_by_key[ev.key] = c
            net_by_key[ev.key] = c - incentive
    if req.objective == "net_value":
        missing = [e.key for e in fundable if e.key not in net_by_key]
        if missing:
            excluded |= set(missing)
            notes.append(f"net_value objective but no contribution found for {len(missing)} candidate(s); "
                         "they cannot be valued and are not funded")

    blocks: list[Block] = []
    if any(r.kind is RuleKind.RESERVATION_ALTERNATIVES for r in rules):
        at_most_one = any(r.params.at_most_one for r in rules if r.kind is RuleKind.RESERVATION_ALTERNATIVES)
        for ev in fundable:
            terms = parse_limit_terms(ev.resolved_limit.reason) if ev.resolved_limit else None
            if terms is None or terms.block_price_usd is None:
                continue
            proj = project_block_outcomes(terms.block_price_usd, ev.pooled.outcomes or 0, ev.pooled.spend_usd)
            contribution = contribution_by_key.get(ev.key)
            blocks.append(Block(
                block_id=f"{ev.scope_id}|{ev.ad_id}", scope_id=ev.scope_id, ad_id=ev.ad_id, price_usd=terms.block_price_usd,
                projected_outcomes=proj,
                net_value_per_outcome_usd=None if contribution is None else contribution - incentive,
                exclusion_group="reservations" if at_most_one else None,
            ))
        if not blocks:
            notes.append("reservation rule present but no fundable candidate has a block price in its limit text")

    problem = build_problem(req, evaluations, bundle.scopes, group_caps=tuple(group_caps), blocks=tuple(blocks),
                            net_value_by_key=net_by_key, exclude_keys=frozenset(excluded))
    if blocks:
        problem = problem.model_copy(update={"candidates": ()})

    ref = next((r for r in rules if r.kind is RuleKind.REFERENCE_DELIVERY), None)
    td = next((r for r in rules if r.kind is RuleKind.TEST_DESIGN), None)
    design = None
    if td is not None:
        p = td.params
        design = ExperimentDesign(
            arms=p.arms or 2, media_per_arm_usd=p.media_per_arm_usd, setup_fee_usd=p.setup_fee_usd or 0.0,
            other_fees_usd=p.other_fees_usd or 0.0, start_date=p.start_date, delivery_days=p.delivery_days,
            review_days=p.review_days, deadline=p.test_deadline, required_per_arm=p.required_per_arm)
    st = next((r for r in rules if r.kind is RuleKind.STRESS_TEST), None)
    cond = tuple(sorted({a for r in rules if r.kind is RuleKind.CONDITIONAL_TEST for a in r.params.ad_ids}))

    return CompiledCase(
        constraints=constraints, min_confirmed=min_confirmed, evaluations=evaluations, problem=problem,
        excluded_keys=frozenset(excluded),
        reference_delivery_id=None if ref is None else ref.params.delivery_id,
        reference_visible=None if ref is None else ref.params.delivery_id in bundle.catalog.delivery_ids,
        experiment_design=design,
        stress_mode=None if st is None else st.params.stress_mode, stress_k=None if st is None else st.params.stress_k,
        conditional_test_ad_ids=cond, requested_outputs=tuple(spec.requested_outputs), notes=notes,
    )
