"""EvaluatedEvidencePack: raw evidence interpreted under the validated requirements (ARCHITECTURE 5.4).

Everything here is computed by Python. Every record carries `evidence_handles` (IDs that exist in the case's
IdCatalog) so any claim built on it can be cited and checked.
"""
from __future__ import annotations

from typing import Optional

from engine.allocation import SolverResult
from engine.ab_analysis import ComparisonAnalysis
from engine.eligibility import ConstraintResult
from models.request import Frozen

# Engine dispositions plus the two that only exist once requirements/findings are applied.
EXCLUDED_BY_RULE = "excluded_by_rule"
FINDING_RESTRICTED = "finding_restricted"


class CandidateRecord(Frozen):
    scope_id: str
    ad_id: str
    disposition: str
    reasons: tuple[str, ...]
    fundable: bool
    delivery_ids: tuple[str, ...]
    spend_usd: float
    impressions: int
    clicks: int
    ctr_pct: Optional[float]
    cpc_usd: Optional[float]
    cpm_usd: Optional[float]
    outcomes: Optional[int]
    outcome_status: str
    cost_per_outcome_usd: Optional[float]
    outcomes_per_100_usd: Optional[float]
    net_value_per_outcome_usd: Optional[float]
    constraints: tuple[ConstraintResult, ...]
    meets_limit: Optional[bool]
    limit_id: Optional[str]
    ad_limit_usd: Optional[float]
    remaining_capacity: Optional[int]
    scope_cap_usd: Optional[float]
    group_caps: tuple[str, ...]
    canonical_allocation_usd: float
    evidence_handles: tuple[str, ...]

    @property
    def key(self) -> tuple[str, str]:
        return (self.scope_id, self.ad_id)


class CriterionResult(Frozen):
    name: str
    ok: bool
    detail: str


class PeerBenchmark(Frozen):
    ad_id: str
    scope_id: str
    comparable: bool
    criteria: tuple[CriterionResult, ...]
    spend_usd: float
    outcomes: Optional[int]
    outcome_status: str
    cost_per_outcome_usd: Optional[float]
    secondary_rate_pct: Optional[float]
    secondary_window_days: tuple[int, ...]
    evidence_handles: tuple[str, ...]


class ComparisonRecord(Frozen):
    analysis: ComparisonAnalysis
    ad_ids: tuple[str, ...]
    scope_ids: tuple[str, ...]
    evidence_handles: tuple[str, ...]


class SegmentView(Frozen):
    segment_report_id: str
    start_ms: int
    end_ms: int
    playbacks_at_start: int
    playbacks_at_end: int
    retention_pct: Optional[float]  # playbacks_at_end / playbacks_at_start
    cta_clicks: Optional[int]
    cta_per_100_starts: Optional[float]  # cta_clicks / playbacks_at_start * 100


class SegmentTable(Frozen):
    delivery_id: str
    ad_id: str
    scope_id: str
    segments: tuple[SegmentView, ...]
    evidence_handles: tuple[str, ...]


class ReferenceAssessment(Frozen):
    delivery_id: str
    visible: bool
    scope_id: Optional[str]
    ad_id: Optional[str]
    disposition: Optional[str]
    reasons: tuple[str, ...]
    note: str


class AcceptedRestriction(Frozen):
    finding_id: str
    restriction_kind: str
    ad_id: str
    scope_id: Optional[str]
    source: str
    source_id: str
    quote: str


class EvaluatedEvidencePack(Frozen):
    version: int
    case_id: str
    as_of: str
    objective: str
    budget_usd: float
    constraints: tuple[dict, ...]
    min_confirmed: Optional[int]
    candidates: tuple[CandidateRecord, ...]
    peers: tuple[PeerBenchmark, ...]
    comparisons: tuple[ComparisonRecord, ...]
    segment_tables: tuple[SegmentTable, ...]
    reference: Optional[ReferenceAssessment]
    canonical: SolverResult
    restrictions: tuple[AcceptedRestriction, ...] = ()
    notes: tuple[str, ...] = ()

    def candidate(self, scope_id: str, ad_id: str) -> Optional[CandidateRecord]:
        return next((c for c in self.candidates if c.scope_id == scope_id and c.ad_id == ad_id), None)

    def handles(self) -> frozenset[str]:
        out: set[str] = set()
        for group in (self.candidates, self.peers, self.comparisons, self.segment_tables):
            for r in group:
                out |= set(r.evidence_handles)
        return frozenset(out)
