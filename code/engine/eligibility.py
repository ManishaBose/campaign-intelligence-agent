"""Candidate evaluation and eligibility (pure functions).

A candidate is one (scope, ad) pair. Judging by ad_id alone is wrong: the same ad can pass in one scope
and fail in another. Evidence for a candidate is pooled across its deliveries inside the case.
"""
from __future__ import annotations

from collections import defaultdict
from enum import Enum
from fractions import Fraction
from typing import Optional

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


class CandidateEvaluation(Frozen):
    scope_id: str
    ad_id: str
    pooled: PooledMetrics
    meets_limit: Optional[bool]
    disposition: Disposition
    reasons: tuple[str, ...]
    resolved_limit: Optional[ResolvedLimit] = None

    @property
    def fundable(self) -> bool:
        return self.disposition is Disposition.ELIGIBLE

    @property
    def key(self) -> tuple[str, str]:
        return (self.scope_id, self.ad_id)


def evaluate_candidates(
    bundle: RawEvidenceBundle,
    *,
    success_event: Optional[str] = None,
    secondary_metric: Optional[str] = None,
    operator: Optional[str] = None,
    limit_pct: Optional[float] = None,
    min_confirmed: Optional[int] = None,
    resolved_limits: Optional[dict] = None,
) -> list[CandidateEvaluation]:
    """Evaluate every (scope, ad) with at least one delivery. Defaults come from the request."""
    req = bundle.context.request
    success_event = success_event or req.success_event
    secondary_metric = secondary_metric or req.secondary_metric
    operator = operator or req.secondary_operator
    limit_pct = req.secondary_limit_pct if limit_pct is None else limit_pct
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
        s_snaps = {
            d.delivery_id: select_secondary_snapshot(bundle.secondary_reports, d.delivery_id, secondary_metric, as_of)
            for d in deliveries
        }
        pooled = pool_candidate(deliveries, o_snaps, s_snaps)
        meets = (
            meets_limit(pooled.secondary_numerator, pooled.secondary_denominator, operator, limit_pct)
            if pooled.secondary_status == "confirmed" else None
        )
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

        if meets is False:
            reasons.append((Disposition.SECONDARY_FAILS, "secondary metric violates the limit"))
        elif pooled.secondary_status == "pending":
            reasons.append((Disposition.SECONDARY_PENDING, "secondary result has not settled by the cutoff"))
        elif meets is None:
            reasons.append((Disposition.SECONDARY_UNAVAILABLE, "secondary metric cannot be established"))

        if min_confirmed is not None and (pooled.outcomes is None or pooled.outcomes < min_confirmed):
            reasons.append((Disposition.BELOW_MIN_CONFIRMED, f"fewer than {min_confirmed} confirmed outcomes"))

        disposition = reasons[0][0] if reasons else Disposition.ELIGIBLE
        results.append(CandidateEvaluation(
            scope_id=scope_id, ad_id=ad_id, pooled=pooled, meets_limit=meets, disposition=disposition,
            reasons=tuple(f"{d.value}: {t}" for d, t in reasons), resolved_limit=limit,
        ))
    return results
