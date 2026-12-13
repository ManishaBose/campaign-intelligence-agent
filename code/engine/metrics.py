"""Metric formulas and pooling (pure functions).

Conventions: undefined values (zero denominator) are None, never 0; a measured zero stays 0.
Rates are percentages. Pooling always sums numerators and denominators; ratios are never averaged.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional

from engine.snapshots import MetricStatus, SecondarySnapshot, Snapshot
from models.request import Frozen

USABLE_STATUSES = ("confirmed", "partial_window")


def safe_div(n: Optional[float], d: Optional[float]) -> Optional[float]:
    if n is None or d is None or d == 0:
        return None
    return n / d


def ctr_pct(clicks: Optional[int], impressions: Optional[int]) -> Optional[float]:
    v = safe_div(clicks, impressions)
    return None if v is None else v * 100


def cpc(spend: Optional[float], clicks: Optional[int]) -> Optional[float]:
    return safe_div(spend, clicks)


def cpm(spend: Optional[float], impressions: Optional[int]) -> Optional[float]:
    v = safe_div(spend, impressions)
    return None if v is None else v * 1000


def conversion_rate_pct(conversions: Optional[int], preceding: Optional[int]) -> Optional[float]:
    v = safe_div(conversions, preceding)
    return None if v is None else v * 100


def cost_per_outcome(spend: Optional[float], outcomes: Optional[int]) -> Optional[float]:
    return safe_div(spend, outcomes)


def rate_pct(numerator: Optional[int], denominator: Optional[int]) -> Optional[float]:
    v = safe_div(numerator, denominator)
    return None if v is None else v * 100


def outcomes_per_100(outcomes: Optional[int], spend: Optional[float]) -> Optional[float]:
    v = safe_div(outcomes, spend)
    return None if v is None else v * 100


def unallocated_budget(budget: float, allocations: Iterable[float]) -> float:
    return round(budget - sum(allocations), 6)


class PrimaryValue(Frozen):
    name: str
    unit: str
    value: Optional[float]


def primary_value(objective: str, spend_usd: float, outcomes: Optional[int],
                  net_value_per_outcome_usd: Optional[float] = None) -> PrimaryValue:
    """The client's primary metric for an objective, from usable (confirmed) outcomes."""
    if objective == "cost_per_outcome":
        return PrimaryValue(name=objective, unit="USD", value=cost_per_outcome(spend_usd, outcomes))
    if objective == "max_confirmed_outcomes":
        return PrimaryValue(name=objective, unit="count", value=None if outcomes is None else float(outcomes))
    if objective == "net_value":
        if outcomes is None or net_value_per_outcome_usd is None:
            return PrimaryValue(name=objective, unit="USD", value=None)
        return PrimaryValue(name=objective, unit="USD", value=outcomes * net_value_per_outcome_usd - spend_usd)
    raise ValueError(f"unknown objective {objective!r}")


def combine_status(statuses: Iterable[MetricStatus]) -> MetricStatus:
    """Worst-component rule for pooled values: pending > unavailable > partial_window > confirmed."""
    s = list(statuses)
    if not s:
        return "unavailable"
    for status in ("pending", "unavailable", "partial_window", "projected"):
        if status in s:
            return status  # type: ignore[return-value]
    return "confirmed"


class PooledMetrics(Frozen):
    delivery_ids: tuple[str, ...]
    spend_usd: float
    impressions: int
    clicks: int
    outcomes: Optional[int]
    outcome_status: MetricStatus
    cost_per_outcome: Optional[float]
    secondary_numerator: Optional[int]
    secondary_denominator: Optional[int]
    secondary_rate_pct: Optional[float]
    secondary_status: MetricStatus
    secondary_window_days: tuple[int, ...]
    outcome_report_ids: tuple[str, ...]
    secondary_report_ids: tuple[str, ...]
    outcome_settles_on: Optional[str] = None
    secondary_settles_on: Optional[str] = None


def pool_candidate(
    deliveries: list,
    outcome_snaps: Mapping[str, Optional[Snapshot]],
    secondary_snaps: Mapping[str, Optional[SecondarySnapshot]],
) -> PooledMetrics:
    """Pool every delivery of one (scope, ad) candidate by summing counts."""
    spend = sum(d.spend_usd for d in deliveries)
    o_status_parts: list[MetricStatus] = []
    s_status_parts: list[MetricStatus] = []
    outcomes: Optional[int] = 0
    num: Optional[int] = 0
    den: Optional[int] = 0
    for d in deliveries:
        o = outcome_snaps.get(d.delivery_id)
        if o is None:
            o_status_parts.append("unavailable")
            outcomes = None
        else:
            o_status_parts.append(o.status)
            if o.status in USABLE_STATUSES and o.count is not None:
                outcomes = None if outcomes is None else outcomes + o.count
            else:
                outcomes = None
        s = secondary_snaps.get(d.delivery_id)
        if s is None:
            s_status_parts.append("unavailable")
            num = den = None
        else:
            s_status_parts.append(s.status)
            if s.status == "confirmed" and s.numerator is not None and s.denominator is not None:
                if num is not None:
                    num += s.numerator
                    den += s.denominator
            else:
                num = den = None
    o_status = combine_status(o_status_parts)
    s_status = combine_status(s_status_parts)
    usable_outcomes = outcomes if o_status in USABLE_STATUSES else None
    # A confirmed zero stays 0 (measured); its cost per outcome is undefined (None).
    cpo = cost_per_outcome(spend, usable_outcomes)
    sec_rate = rate_pct(num, den) if s_status == "confirmed" else None
    if s_status == "confirmed" and sec_rate is None:
        s_status = "unavailable"
    o_snaps = [outcome_snaps[d.delivery_id] for d in deliveries if outcome_snaps.get(d.delivery_id)]
    s_snaps = [secondary_snaps[d.delivery_id] for d in deliveries if secondary_snaps.get(d.delivery_id)]
    return PooledMetrics(
        delivery_ids=tuple(d.delivery_id for d in deliveries),
        spend_usd=spend,
        impressions=sum(d.impressions for d in deliveries),
        clicks=sum(d.clicks for d in deliveries),
        outcomes=usable_outcomes,
        outcome_status=o_status,
        cost_per_outcome=cpo,
        secondary_numerator=num if s_status == "confirmed" else None,
        secondary_denominator=den if s_status == "confirmed" else None,
        secondary_rate_pct=sec_rate,
        secondary_status=s_status,
        secondary_window_days=tuple(sorted({s.window_days for s in s_snaps})),
        outcome_report_ids=tuple(o.report_id for o in o_snaps),
        secondary_report_ids=tuple(s.report_id for s in s_snaps),
        outcome_settles_on=max((o.settles_on for o in o_snaps if o.settles_on), default=None),
        secondary_settles_on=max((s.settles_on for s in s_snaps if s.settles_on), default=None),
    )
