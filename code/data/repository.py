"""Case-bound repository: the only door to evidence. Enforces cutoff, ownership and isolation.

Rules enforced here (never delegated to callers or the LLM):
- reports are visible only if reported_on <= as_of;
- limits are visible if reported_on <= as_of, and flagged applicable only if effective_on <= as_of;
- client evidence comes only from the case's own scopes (case_scopes.case_id == case_id) and
  campaign-owned ads; peer ads are reachable only through peer_evidence().
"""
from __future__ import annotations

from typing import Iterable

from data.database import Database
from models.evidence import (
    ABArm, Ad, Delivery, IdCatalog, LimitRow, OutcomeReport, PeerEvidence, RawEvidenceBundle, Scope,
    SecondaryReport, SegmentRow,
)
from models.request import CaseContext


def _marks(n: int) -> str:
    return ",".join("?" * n)


class Repository:
    def __init__(self, db: Database, ctx: CaseContext):
        self._db = db
        self.ctx = ctx
        self._as_of = ctx.as_of
        self._case_id = ctx.case_id

    # -- scopes / ads / deliveries -------------------------------------------------
    def scopes(self) -> tuple[Scope, ...]:
        rows = self._db.query(
            "SELECT * FROM case_scopes.case_scopes WHERE case_id = ? ORDER BY scope_id", (self._case_id,)
        )
        return tuple(
            Scope(**{**dict(r), "eligible": None if r["eligible"] is None else bool(r["eligible"])})
            for r in rows
        )

    def deliveries(self) -> tuple[Delivery, ...]:
        rows = self._db.query(
            """SELECT d.* FROM delivery_report.delivery_report d
               JOIN case_scopes.case_scopes s ON s.scope_id = d.scope_id
               JOIN ads.ads a ON a.ad_id = d.ad_id
               WHERE s.case_id = ? AND a.campaign_id = ? AND a.ad_source = 'campaign'
                 AND d.delivery_date <= ?
               ORDER BY d.delivery_id""",
            (self._case_id, self.ctx.campaign_id, self._as_of),
        )
        return tuple(Delivery(**dict(r)) for r in rows)

    def ads(self, ad_ids: Iterable[str] | None = None) -> tuple[Ad, ...]:
        rows = self._db.query(
            "SELECT * FROM ads.ads WHERE campaign_id = ? AND ad_source = 'campaign' ORDER BY ad_id",
            (self.ctx.campaign_id,),
        )
        wanted = None if ad_ids is None else set(ad_ids)
        return tuple(Ad(**dict(r)) for r in rows if wanted is None or r["ad_id"] in wanted)

    # -- delivery-keyed evidence ---------------------------------------------------
    def _by_deliveries(self, sql_tpl: str, delivery_ids: list[str]) -> list:
        if not delivery_ids:
            return []
        return self._db.query(sql_tpl.format(m=_marks(len(delivery_ids))), (*delivery_ids, self._as_of))

    def outcome_reports(self, delivery_ids: list[str]) -> tuple[OutcomeReport, ...]:
        rows = self._by_deliveries(
            "SELECT * FROM outcome_reports.outcome_reports WHERE delivery_id IN ({m}) AND reported_on <= ?"
            " ORDER BY delivery_id, event, reported_on, report_id",
            delivery_ids,
        )
        return tuple(OutcomeReport(**dict(r)) for r in rows)

    def secondary_reports(self, delivery_ids: list[str]) -> tuple[SecondaryReport, ...]:
        rows = self._by_deliveries(
            "SELECT * FROM secondary_reports.secondary_reports WHERE delivery_id IN ({m}) AND reported_on <= ?"
            " ORDER BY delivery_id, metric, reported_on, report_id",
            delivery_ids,
        )
        return tuple(SecondaryReport(**dict(r)) for r in rows)

    def segments(self, delivery_ids: list[str]) -> tuple[SegmentRow, ...]:
        rows = self._by_deliveries(
            "SELECT * FROM video_segment_metrics.video_segment_metrics WHERE delivery_id IN ({m})"
            " AND reported_on <= ? ORDER BY delivery_id, segment_start_ms, segment_report_id",
            delivery_ids,
        )
        return tuple(SegmentRow(**dict(r)) for r in rows)

    def ab_arms(self, delivery_ids: list[str]) -> tuple[ABArm, ...]:
        rows = self._by_deliveries(
            "SELECT * FROM ab_tests.ab_tests WHERE delivery_id IN ({m}) AND reported_on <= ?"
            " ORDER BY comparison_id, arm_id, delivery_id",
            delivery_ids,
        )
        return tuple(ABArm(**dict(r)) for r in rows)

    # -- limits ----------------------------------------------------------------------
    def limits(self, scope_ids: list[str]) -> tuple[LimitRow, ...]:
        if not scope_ids:
            return ()
        ad_ids = [a.ad_id for a in self.ads()]
        if not ad_ids:
            return ()
        rows = self._db.query(
            f"SELECT * FROM ad_limits.ad_limits WHERE scope_id IN ({_marks(len(scope_ids))})"
            f" AND ad_id IN ({_marks(len(ad_ids))}) AND reported_on <= ?"
            " ORDER BY scope_id, ad_id, effective_on, reported_on, limit_id",
            (*scope_ids, *ad_ids, self._as_of),
        )
        return tuple(
            LimitRow(**{**dict(r), "is_effective": r["effective_on"] <= self._as_of}) for r in rows
        )

    # -- peers (separate, explicit) --------------------------------------------------
    def peer_evidence(self) -> tuple[tuple[Ad, ...], tuple[Delivery, ...], tuple[OutcomeReport, ...]]:
        """Benchmark-only data: peer ads for this campaign, run in non-case scopes. Never fundable."""
        ad_rows = self._db.query(
            "SELECT * FROM ads.ads WHERE campaign_id = ? AND ad_source = 'peer' ORDER BY ad_id",
            (self.ctx.campaign_id,),
        )
        peer_ads = tuple(Ad(**dict(r)) for r in ad_rows)
        if not peer_ads:
            return (), (), ()
        ids = [a.ad_id for a in peer_ads]
        d_rows = self._db.query(
            f"""SELECT d.* FROM delivery_report.delivery_report d
                JOIN case_scopes.case_scopes s ON s.scope_id = d.scope_id
                WHERE s.case_id IS NULL AND d.ad_id IN ({_marks(len(ids))}) AND d.delivery_date <= ?
                ORDER BY d.delivery_id""",
            (*ids, self._as_of),
        )
        deliveries = tuple(Delivery(**dict(r)) for r in d_rows)
        outcomes = self.outcome_reports([d.delivery_id for d in deliveries])
        return peer_ads, deliveries, outcomes

    # -- assembly --------------------------------------------------------------------
    def peer_bundle(self) -> PeerEvidence:
        ads, deliveries, outcomes = self.peer_evidence()
        if not deliveries:
            return PeerEvidence(ads=ads)
        scope_ids = sorted({d.scope_id for d in deliveries})
        rows = self._db.query(
            f"SELECT * FROM case_scopes.case_scopes WHERE case_id IS NULL AND scope_id IN ({_marks(len(scope_ids))})"
            " ORDER BY scope_id", tuple(scope_ids))
        scopes = tuple(Scope(**{**dict(r), "eligible": None}) for r in rows)
        return PeerEvidence(ads=ads, scopes=scopes, deliveries=deliveries, outcome_reports=outcomes,
                            secondary_reports=self.secondary_reports([d.delivery_id for d in deliveries]))
    def build_raw_bundle(self) -> RawEvidenceBundle:
        scopes = self.scopes()
        deliveries = self.deliveries()
        d_ids = [d.delivery_id for d in deliveries]
        ads = self.ads()
        outcomes = self.outcome_reports(d_ids)
        secondary = self.secondary_reports(d_ids)
        segments = self.segments(d_ids)
        ab_arms = self.ab_arms(d_ids)
        limits = self.limits([s.scope_id for s in scopes])
        catalog = IdCatalog(
            scope_ids=frozenset(s.scope_id for s in scopes),
            ad_ids=frozenset(a.ad_id for a in ads),
            delivery_ids=frozenset(d_ids),
            outcome_report_ids=frozenset(r.report_id for r in outcomes),
            secondary_report_ids=frozenset(r.report_id for r in secondary),
            limit_ids=frozenset(r.limit_id for r in limits),
            segment_report_ids=frozenset(r.segment_report_id for r in segments),
            comparison_ids=frozenset(a.comparison_id for a in ab_arms),
        )
        return RawEvidenceBundle(
            context=self.ctx, scopes=scopes, ads=ads, deliveries=deliveries,
            outcome_reports=outcomes, secondary_reports=secondary, limits=limits,
            segments=segments, ab_arms=ab_arms, catalog=catalog,
        )


def open_case(db: Database, request, briefs_dir=None) -> Repository:
    from data.brief_loader import get_brief

    brief = get_brief(request.campaign_id) if briefs_dir is None else get_brief(request.campaign_id, briefs_dir)
    return Repository(db, CaseContext(request=request, brief=brief))
