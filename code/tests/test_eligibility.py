import pytest

from engine.eligibility import Disposition, SecondaryConstraint, evaluate_candidates, meets_limit
from engine.limits import resolve_limits
from tests import factories as f


def build(*, outcomes, secondaries, scopes=None, limits=(), deliveries=None, req=None, ads=None):
    return f.bundle(
        req=req,
        scopes=scopes or [f.scope("s1")],
        ads=ads or [f.ad("ad_a"), f.ad("ad_b"), f.ad("ad_c")],
        deliveries=deliveries or [f.delivery("d_a", ad_id="ad_a", spend=40), f.delivery("d_b", ad_id="ad_b", spend=60),
                                  f.delivery("d_c", ad_id="ad_c", spend=90)],
        outcomes=outcomes, secondaries=secondaries, limits=limits,
    )


def test_meets_limit_operator_and_exact_boundary():
    assert meets_limit(2, 25, "<=", 8) is True      # exactly 8% passes "<="
    assert meets_limit(3, 25, "<=", 8) is False
    assert meets_limit(1, 3, "<=", 33.4) is True
    assert meets_limit(1, 3, "<=", 33.3) is False   # 33.33...% must not be rounded into a pass
    assert meets_limit(8, 10, ">=", 80) is True
    assert meets_limit(None, 10, "<=", 8) is None
    assert meets_limit(0, 0, "<=", 8) is None


def test_ad_a_b_c_example_constrained_not_ranked():
    """Ad A is cheapest ($4) but fails the 8% return limit; B ($6, 5%) is the best eligible; C ($9, 7%) passes."""
    b = build(
        outcomes=[f.outcome("o1", "d_a", 10), f.outcome("o2", "d_b", 10), f.outcome("o3", "d_c", 10)],
        secondaries=[f.secondary("s1", "d_a", 15, 100), f.secondary("s2", "d_b", 5, 100), f.secondary("s3", "d_c", 7, 100)],
    )
    ev = {e.ad_id: e for e in evaluate_candidates(b)}
    assert ev["ad_a"].pooled.cost_per_outcome == 4 and ev["ad_a"].disposition is Disposition.SECONDARY_FAILS
    assert ev["ad_b"].fundable and ev["ad_c"].fundable
    best = min((e for e in ev.values() if e.fundable), key=lambda e: e.pooled.cost_per_outcome)
    assert best.ad_id == "ad_b"


def test_pending_secondary_is_not_fundable_and_meets_limit_is_null():
    b = build(outcomes=[f.outcome("o1", "d_a", 10)],
              secondaries=[f.secondary("s1", "d_a", None, 20, settles_on="2026-06-08")],
              deliveries=[f.delivery("d_a", ad_id="ad_a")])
    (e,) = evaluate_candidates(b)
    assert e.meets_limit is None and e.disposition is Disposition.SECONDARY_PENDING and not e.fundable


def test_ineligible_scope_and_missing_reports():
    b = build(outcomes=[f.outcome("o1", "d_a", 10)], secondaries=[f.secondary("s1", "d_a", 0, 25)],
              scopes=[f.scope("s1", eligible=False)], deliveries=[f.delivery("d_a", ad_id="ad_a")])
    (e,) = evaluate_candidates(b)
    assert e.disposition is Disposition.SCOPE_INELIGIBLE
    b2 = build(outcomes=[], secondaries=[], deliveries=[f.delivery("d_a", ad_id="ad_a")])
    (e2,) = evaluate_candidates(b2)
    assert e2.disposition is Disposition.PRIMARY_UNAVAILABLE and e2.pooled.secondary_status == "unavailable"


def test_event_and_metric_names_must_match_exactly():
    b = build(outcomes=[f.outcome("o1", "d_a", 10, event="installs")],
              secondaries=[f.secondary("s1", "d_a", 0, 25, metric="eligible_return_rate")],
              deliveries=[f.delivery("d_a", ad_id="ad_a")])
    (e,) = evaluate_candidates(b)
    assert e.pooled.outcome_status == "unavailable" and e.pooled.secondary_status == "unavailable"


def test_zero_outcomes_not_fundable():
    b = build(outcomes=[f.outcome("o1", "d_a", 0)], secondaries=[f.secondary("s1", "d_a", 0, 25)],
              deliveries=[f.delivery("d_a", ad_id="ad_a")])
    (e,) = evaluate_candidates(b)
    assert e.disposition is Disposition.PRIMARY_ZERO_OUTCOMES


def test_peer_ad_is_never_fundable():
    b = build(outcomes=[f.outcome("o1", "d_a", 10)], secondaries=[f.secondary("s1", "d_a", 0, 25)],
              ads=[f.ad("ad_a", source="peer")], deliveries=[f.delivery("d_a", ad_id="ad_a")])
    (e,) = evaluate_candidates(b)
    assert e.disposition is Disposition.NOT_CLIENT_AD


def test_closed_capacity_blocks_funding():
    lim = [f.limit("l1", ad_id="ad_a", max_spend=50, capacity=0)]
    b = build(outcomes=[f.outcome("o1", "d_a", 10)], secondaries=[f.secondary("s1", "d_a", 0, 25)],
              deliveries=[f.delivery("d_a", ad_id="ad_a")], limits=lim)
    (e,) = evaluate_candidates(b)
    assert e.disposition is Disposition.CAPACITY_CLOSED


def test_min_confirmed_gate_blocks_unproven_and_pending():
    b = build(outcomes=[f.outcome("o1", "d_a", 9), f.outcome("o2", "d_b", None, settles_on="2026-06-09")],
              secondaries=[f.secondary("s1", "d_a", 0, 25), f.secondary("s2", "d_b", 0, 25)],
              deliveries=[f.delivery("d_a", ad_id="ad_a"), f.delivery("d_b", ad_id="ad_b")])
    ev = {e.ad_id: e for e in evaluate_candidates(b, min_confirmed=15)}
    assert ev["ad_a"].disposition is Disposition.BELOW_MIN_CONFIRMED
    assert ev["ad_b"].disposition is Disposition.PRIMARY_PENDING
    assert {e.ad_id for e in evaluate_candidates(b, min_confirmed=9) if e.fundable} == {"ad_a"}


def test_same_ad_can_pass_in_one_scope_and_fail_in_another():
    b = f.bundle(
        scopes=[f.scope("s1"), f.scope("s2")], ads=[f.ad("ad_a")],
        deliveries=[f.delivery("d1", scope_id="s1", ad_id="ad_a"), f.delivery("d2", scope_id="s2", ad_id="ad_a")],
        outcomes=[f.outcome("o1", "d1", 10), f.outcome("o2", "d2", 10)],
        secondaries=[f.secondary("s1", "d1", 1, 25), f.secondary("s2", "d2", 5, 25)],
    )
    ev = {e.scope_id: e for e in evaluate_candidates(b)}
    assert ev["s1"].fundable and not ev["s2"].fundable


def test_future_limit_rows_do_not_leak_into_resolution():
    rows = [f.limit("l1", max_spend=55, effective="2026-05-01"),
            f.limit("l2", max_spend=999, effective="2026-06-10", reported="2026-05-20")]
    r = resolve_limits(rows, "2026-06-01")[("s1", "ad_1")]
    assert r.max_spend_usd == 55 and r.not_yet_effective_ids == ("l2",)
