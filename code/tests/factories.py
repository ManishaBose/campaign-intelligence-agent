"""Builders for small synthetic evidence used by engine unit tests."""
from __future__ import annotations

from models.evidence import (
    ABArm, Ad, Delivery, IdCatalog, LimitRow, OutcomeReport, RawEvidenceBundle, Scope,
    SecondaryReport,
)
from models.request import BriefSection, CampaignBrief, CaseContext, MarketingRequest

EVENT = "first_fulfilled_order"
METRIC = "return_rate"


def request(**kw) -> MarketingRequest:
    base = dict(
        case_id="case_x", campaign_id="campaign_x", question="q", as_of="2026-06-01",
        decision_deadline=None, budget_usd=180.0, objective="cost_per_outcome", success_event=EVENT,
        outcome_value_usd=None, incentive_cost_usd=None, secondary_metric=METRIC,
        secondary_operator="<=", secondary_limit_pct=8.0,
    )
    base.update(kw)
    return MarketingRequest(**base)


def scope(scope_id="s1", eligible=True, cap=None, case_id="case_x") -> Scope:
    return Scope(scope_id=scope_id, case_id=case_id, country="US", region=None, audience="a", platform="p",
                 channel="c", device=None, os=None, language=None, age_band=None, eligible=eligible,
                 max_spend_usd=cap)


def ad(ad_id="ad_1", source="campaign", campaign="campaign_x") -> Ad:
    return Ad(ad_id=ad_id, campaign_id=campaign, ad_copy="copy", cta="cta", media_path="",
              ad_source=source, brand="B")


def delivery(delivery_id, scope_id="s1", ad_id="ad_1", spend=100.0, date="2026-05-01") -> Delivery:
    return Delivery(delivery_id=delivery_id, scope_id=scope_id, ad_id=ad_id, delivery_date=date,
                    impressions=1000, clicks=100, interactions=None, video_starts=None, spend_usd=spend)


def outcome(report_id, delivery_id, count, reported_on="2026-05-10", event=EVENT, settles_on=None,
            definition=None, stage="outcome") -> OutcomeReport:
    return OutcomeReport(report_id=report_id, delivery_id=delivery_id, event=event, stage=stage, count=count,
                         reported_on=reported_on, settles_on=settles_on, measurement_definition=definition)


def secondary(report_id, delivery_id, num, den, reported_on="2026-05-10", settles_on=None, window=7,
              metric=METRIC) -> SecondaryReport:
    return SecondaryReport(report_id=report_id, delivery_id=delivery_id, metric=metric, numerator=num,
                           denominator=den, window_days=window, reported_on=reported_on, settles_on=settles_on)


def limit(limit_id, scope_id="s1", ad_id="ad_1", max_spend=None, capacity=None, effective="2026-05-01",
          reported="2026-05-01", reason="Current signed spend clearance for this placement.",
          as_of="2026-06-01") -> LimitRow:
    return LimitRow(limit_id=limit_id, scope_id=scope_id, ad_id=ad_id, max_spend_usd=max_spend,
                    remaining_capacity=capacity, effective_on=effective, reported_on=reported, reason=reason,
                    is_effective=effective <= as_of)


def ab_arm(comparison_id, arm_id, delivery_id, assignment="Subjects were assigned to mutually exclusive arms.",
           changed="video attached", held="audience", reported_on="2026-05-20") -> ABArm:
    return ABArm(comparison_id=comparison_id, arm_id=arm_id, delivery_id=delivery_id,
                 assignment_method=assignment, changed_element=changed, held_fixed=held, reported_on=reported_on)


def bundle(req=None, scopes=(), ads=(), deliveries=(), outcomes=(), secondaries=(), limits=(), ab=()) -> RawEvidenceBundle:
    req = req or request()
    brief = CampaignBrief(campaign_id=req.campaign_id, title="t", sections=(BriefSection(heading="h", body="b"),),
                          raw_text="t")
    catalog = IdCatalog(
        scope_ids=frozenset(s.scope_id for s in scopes), ad_ids=frozenset(a.ad_id for a in ads),
        delivery_ids=frozenset(d.delivery_id for d in deliveries),
        outcome_report_ids=frozenset(o.report_id for o in outcomes),
        secondary_report_ids=frozenset(s.report_id for s in secondaries),
        limit_ids=frozenset(l.limit_id for l in limits), segment_report_ids=frozenset(),
        comparison_ids=frozenset(a.comparison_id for a in ab),
    )
    return RawEvidenceBundle(
        context=CaseContext(request=req, brief=brief), scopes=tuple(scopes), ads=tuple(ads),
        deliveries=tuple(deliveries), outcome_reports=tuple(outcomes), secondary_reports=tuple(secondaries),
        limits=tuple(limits), segments=(), ab_arms=tuple(ab), catalog=catalog,
    )
