"""Candidate evaluation and eligibility (pure functions).

A candidate is one (scope, ad) pair. Judging by ad_id alone is wrong: the same ad can pass in one scope
and fail in another. Evidence for a candidate is pooled across its deliveries inside the case.
"""
from __future__ import annotations

from collections import defaultdict
from enum import Enum
from fractions import Fraction
from typing import Optional, Sequence
from engine.limits import ResolvedLimit, resolve_limits
from engine.metrics import PooledMetrics, pool_candidate
from engine.snapshots import select_outcome_snapshot, select_secondary_snapshot
from models.evidence import RawEvidenceBundle
from models.request import Frozen


class Disposition(str, Enum):
    ELIGIBLE = "eligible"
    NOT_CLIENT_AD = "not_client_ad"
    SCOPE_INELIGIBLE = "scope_ineligible"
    CAPACITY_CLOSED = "capacity_closed"
    PRIMARY_PENDING = "primary_pending"
    PRIMARY_UNAVAILABLE = "primary_unavailable"
    PRIMARY_ZERO_OUTCOMES = "primary_zero_outcomes"
    SECONDARY_FAILS = "secondary_fails"
    SECONDARY_PENDING = "secondary_pending"
    SECONDARY_UNAVAILABLE = "secondary_unavailable"
    BELOW_MIN_CONFIRMED = "below_min_confirmed"


def meets_limit(numerator: Optional[int], denominator: Optional[int], operator: str, limit_pct: float) -> Optional[bool]:
    """Exact comparison of 100*num/den against the limit. None when the rate is not established."""
    if numerator is None or not denominator:
        return None
    rate = Fraction(100 * numerator, denominator)
    limit = Fraction(str(limit_pct))
    if operator == "<=":
        return rate <= limit
    if operator == ">=":
        return rate >= limit
    raise ValueError(f"unsupported operator {operator!r}")


class SecondaryConstraint(Frozen):
    """One secondary requirement: exact metric name, comparison operator and threshold in percent."""
    metric: str
    operator: str
    limit_pct: float


class ConstraintResult(Frozen):
    metric: str
    operator: str
    limit_pct: float
    numerator: Optional[int]
    denominator: Optional[int]
    rate_pct: Optional[float]
    status: str
    meets_limit: Optional[bool]
    report_ids: tuple[str, ...] = ()
    settles_on: Optional[str] = None


class CandidateEvaluation(Frozen):
    scope_id: str
    ad_id: str
    pooled: PooledMetrics
    meets_limit: Optional[bool]
    disposition: Disposition
    reasons: tuple[str, ...]
    resolved_limit: Optional[ResolvedLimit] = None
    constraint_results: tuple[ConstraintResult, ...] = ()

    @property
    def fundable(self) -> bool:
        return self.disposition is Disposition.ELIGIBLE

    @property
    def key(self) -> tuple[str, str]:
        return (self.scope_id, self.ad_id)


def combine_constraints(results: Sequence[ConstraintResult]) -> Optional[bool]:
    """All-must-pass: any definite failure fails; otherwise any unestablished result leaves it unestablished."""
    if any(r.meets_limit is False for r in results):
        return False
    if any(r.meets_limit is None for r in results):
        return None
    return True


def evaluate_candidates(
    bundle: RawEvidenceBundle,
    *,
    success_event: Optional[str] = None,
    secondary_metric: Optional[str] = None,
    operator: Optional[str] = None,
    limit_pct: Optional[float] = None,
    constraints: Optional[Sequence[SecondaryConstraint]] = None,
    min_confirmed: Optional[int] = None,
    resolved_limits: Optional[dict] = None,
) -> list[CandidateEvaluation]:
    """Evaluate every (scope, ad) with at least one delivery. Defaults come from the request.

    `constraints` replaces the single-metric parameters; supplying both is ambiguous and rejected.
    An empty list means no secondary gate.
    """
    req = bundle.context.request
    success_event = success_event or req.success_event
    if constraints is not None:
        if secondary_metric is not None or operator is not None or limit_pct is not None:
            raise ValueError("pass either `constraints` or the single-metric parameters, not both")
        constraints = list(constraints)
    else:
        constraints = [SecondaryConstraint(
            metric=secondary_metric or req.secondary_metric,
            operator=operator or req.secondary_operator,
            limit_pct=req.secondary_limit_pct if limit_pct is None else limit_pct,
        )]
    # the first constraint (or the request's metric when none) drives the headline pooled secondary fields
    headline_metric = constraints[0].metric if constraints else req.secondary_metric
    as_of = bundle.context.as_of
    if resolved_limits is None:
        resolved_limits = resolve_limits(bundle.limits, as_of)

    scopes = {s.scope_id: s for s in bundle.scopes}
    ads = {a.ad_id: a for a in bundle.ads}
    groups: dict[tuple[str, str], list] = defaultdict(list)
    for d in bundle.deliveries:
        groups[(d.scope_id, d.ad_id)].append(d)

    results: list[CandidateEvaluation] = []
    for key in sorted(groups):
        scope_id, ad_id = key
        deliveries = groups[key]
        o_snaps = {
            d.delivery_id: select_outcome_snapshot(bundle.outcome_reports, d.delivery_id, success_event, as_of)
            for d in deliveries
        }

        def pool_for(metric: str) -> PooledMetrics:
            s_snaps = {
                d.delivery_id: select_secondary_snapshot(bundle.secondary_reports, d.delivery_id, metric, as_of)
                for d in deliveries
            }
            return pool_candidate(deliveries, o_snaps, s_snaps)

        pooled = pool_for(headline_metric)
        c_results: list[ConstraintResult] = []
        for c in constraints:
            p = pooled if c.metric == headline_metric else pool_for(c.metric)
            m = (
                meets_limit(p.secondary_numerator, p.secondary_denominator, c.operator, c.limit_pct)
                if p.secondary_status == "confirmed" else None
            )
            c_results.append(ConstraintResult(
                metric=c.metric, operator=c.operator, limit_pct=c.limit_pct,
                numerator=p.secondary_numerator, denominator=p.secondary_denominator, rate_pct=p.secondary_rate_pct,
                status=p.secondary_status, meets_limit=m, report_ids=p.secondary_report_ids,
                settles_on=p.secondary_settles_on,
            ))
        meets = combine_constraints(c_results)
        limit = resolved_limits.get(key)
        reasons: list[tuple[Disposition, str]] = []

        ad = ads.get(ad_id)
        if ad is None or ad.ad_source != "campaign" or ad.campaign_id != req.campaign_id:
            reasons.append((Disposition.NOT_CLIENT_AD, "ad is not a client-owned ad of this campaign"))
        scope = scopes.get(scope_id)
        if scope is None or not scope.eligible:
            reasons.append((Disposition.SCOPE_INELIGIBLE, "scope is not eligible for this request"))
        if limit is not None and limit.closed:
            reasons.append((Disposition.CAPACITY_CLOSED, f"limit {limit.limit_id} closes this placement"))

        if pooled.outcome_status == "pending":
            reasons.append((Disposition.PRIMARY_PENDING, "primary outcome has not settled by the cutoff"))
        elif pooled.outcome_status in ("unavailable", "projected") or pooled.outcomes is None:
            reasons.append((Disposition.PRIMARY_UNAVAILABLE, "no usable primary outcome count at the cutoff"))
        elif pooled.outcomes == 0:
            reasons.append((Disposition.PRIMARY_ZERO_OUTCOMES, "zero qualifying outcomes; cost per outcome undefined"))

        # a definite failure outranks unsettled constraints, which outrank unavailable ones
        for cr in c_results:
            if cr.meets_limit is False:
                reasons.append((Disposition.SECONDARY_FAILS, f"{cr.metric} violates {cr.operator} {cr.limit_pct}"))
        for cr in c_results:
            if cr.meets_limit is None and cr.status == "pending":
                reasons.append((Disposition.SECONDARY_PENDING, f"{cr.metric} has not settled by the cutoff"))
        for cr in c_results:
            if cr.meets_limit is None and cr.status != "pending":
                reasons.append((Disposition.SECONDARY_UNAVAILABLE, f"{cr.metric} cannot be established"))

        if min_confirmed is not None and (pooled.outcomes is None or pooled.outcomes < min_confirmed):
            reasons.append((Disposition.BELOW_MIN_CONFIRMED, f"fewer than {min_confirmed} confirmed outcomes"))

        disposition = reasons[0][0] if reasons else Disposition.ELIGIBLE
        results.append(CandidateEvaluation(
            scope_id=scope_id, ad_id=ad_id, pooled=pooled, meets_limit=meets, disposition=disposition,
            reasons=tuple(f"{d.value}: {t}" for d, t in reasons), resolved_limit=limit,
            constraint_results=tuple(c_results),
        ))
    return results
