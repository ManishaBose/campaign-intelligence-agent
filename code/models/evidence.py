"""Typed rows returned by the case-bound repository, and the raw evidence bundle."""
from __future__ import annotations

from typing import Literal, Optional

from models.request import CaseContext, Frozen


class Scope(Frozen):
    scope_id: str
    case_id: Optional[str]
    country: str
    region: Optional[str]
    audience: str
    platform: str
    channel: str
    device: Optional[str]
    os: Optional[str]
    language: Optional[str]
    age_band: Optional[str]
    eligible: Optional[bool]
    max_spend_usd: Optional[float]


class Ad(Frozen):
    ad_id: str
    campaign_id: str
    ad_copy: Optional[str]
    cta: Optional[str]
    media_path: str
    ad_source: Literal["campaign", "peer"]
    brand: str


class Delivery(Frozen):
    delivery_id: str
    scope_id: str
    ad_id: str
    delivery_date: str
    impressions: int
    clicks: int
    interactions: Optional[int]
    video_starts: Optional[int]
    spend_usd: float


class OutcomeReport(Frozen):
    report_id: str
    delivery_id: str
    event: str
    stage: Literal["funnel", "outcome"]
    count: Optional[int]
    reported_on: str
    settles_on: Optional[str]
    measurement_definition: Optional[str]


class SecondaryReport(Frozen):
    report_id: str
    delivery_id: str
    metric: str
    numerator: Optional[int]
    denominator: Optional[int]
    window_days: int
    reported_on: str
    settles_on: Optional[str]


class LimitRow(Frozen):
    limit_id: str
    scope_id: str
    ad_id: str
    max_spend_usd: Optional[float]
    remaining_capacity: Optional[int]
    effective_on: str
    reported_on: str
    reason: str
    # Visible means reported_on <= as_of; applicable additionally needs effective_on <= as_of.
    is_effective: bool


class SegmentRow(Frozen):
    segment_report_id: str
    delivery_id: str
    segment_start_ms: int
    segment_end_ms: int
    playbacks_at_start: int
    playbacks_at_end: int
    cta_clicks: Optional[int]
    reported_on: str


class ABArm(Frozen):
    comparison_id: str
    arm_id: str
    delivery_id: str
    assignment_method: str
    changed_element: str
    held_fixed: str
    reported_on: str


class IdCatalog(Frozen):
    """Every identifier that is legitimately citable for this case at its cutoff."""

    scope_ids: frozenset[str]
    ad_ids: frozenset[str]
    delivery_ids: frozenset[str]
    outcome_report_ids: frozenset[str]
    secondary_report_ids: frozenset[str]
    limit_ids: frozenset[str]
    segment_report_ids: frozenset[str]
    comparison_ids: frozenset[str]

    def all_ids(self) -> frozenset[str]:
        return (
            self.scope_ids | self.ad_ids | self.delivery_ids | self.outcome_report_ids
            | self.secondary_report_ids | self.limit_ids | self.segment_report_ids
            | self.comparison_ids
        )


class PeerEvidence(Frozen):
    """Benchmark-only evidence from similar companies' ads (never fundable), cutoff-filtered like everything else."""

    ads: tuple[Ad, ...] = ()
    scopes: tuple[Scope, ...] = ()
    deliveries: tuple[Delivery, ...] = ()
    outcome_reports: tuple[OutcomeReport, ...] = ()
    secondary_reports: tuple[SecondaryReport, ...] = ()


class RawEvidenceBundle(Frozen):
    """Immutable, cutoff-enforced evidence for one case; contains no interpretation."""

    context: CaseContext
    scopes: tuple[Scope, ...]
    ads: tuple[Ad, ...]
    deliveries: tuple[Delivery, ...]
    outcome_reports: tuple[OutcomeReport, ...]
    secondary_reports: tuple[SecondaryReport, ...]
    limits: tuple[LimitRow, ...]
    segments: tuple[SegmentRow, ...]
    ab_arms: tuple[ABArm, ...]
    catalog: IdCatalog
