from engine.limits import (
    ScopeCapVersion, capacity_spend_cap, effective_group_cap, parse_limit_terms, resolve_limits,
)
from tests import factories as f

AS_OF = "2026-06-01"


def resolve(rows):
    return resolve_limits(rows, AS_OF).get(("s1", "ad_1"))


def test_latest_effective_signed_version_wins_over_provisional():
    r = resolve([
        f.limit("l1", max_spend=40, effective="2026-04-01", reason="Earlier provisional allocation limit."),
        f.limit("l2", max_spend=55, effective="2026-05-01", reason="Current signed spend clearance for this placement."),
        f.limit("l3", max_spend=90, effective="2026-07-01", reason="Next allocation window after the current booking closes."),
    ])
    assert r.limit_id == "l2" and r.max_spend_usd == 55
    assert r.superseded_ids == ("l1",) and r.not_yet_effective_ids == ("l3",)


def test_provisional_text_is_demoted_even_if_later():
    r = resolve([
        f.limit("l1", max_spend=70, effective="2026-05-01", reason="Signed placement clearance for the current rollout."),
        f.limit("l2", max_spend=20, effective="2026-05-20", reason="Provisional clearance before the placement review."),
    ])
    assert r.limit_id == "l1"


def test_not_approved_revisions_are_ignored():
    r = resolve([
        f.limit("l1", max_spend=60, reason="Signed account finance terms. Contribution is $9.20 per qualifying order."),
        f.limit("l2", max_spend=60, effective="2026-05-25", reported="2026-05-25",
                reason="Next-cycle finance revision: contribution $11 before incentive. Not approved for the current booking."),
    ])
    assert r.limit_id == "l1" and r.ignored_ids == ("l2",)


def test_capacity_zero_closes_the_placement():
    assert resolve([f.limit("l1", max_spend=50, capacity=0)]).closed
    assert not resolve([f.limit("l1", max_spend=55, capacity=12)]).closed


def test_reported_after_cutoff_is_invisible():
    assert resolve([f.limit("l1", max_spend=50, effective="2026-05-01", reported="2026-06-02")]) is None


def test_capacity_converts_to_dollars_at_historical_cost():
    assert float(capacity_spend_cap(12, 9.0)) == 108.0
    assert capacity_spend_cap(None, 9.0) is None and capacity_spend_cap(12, None) is None


def test_group_cap_version_in_force_at_the_cutoff():
    versions = [ScopeCapVersion(effective_on="2026-09-29", amount_usd=133), ScopeCapVersion(effective_on="2026-10-05", amount_usd=110)]
    assert effective_group_cap(versions, "2026-10-01") == 133
    assert effective_group_cap(versions, "2026-10-05") == 110
    assert effective_group_cap(versions, "2026-09-01") is None


def test_parse_limit_terms():
    t = parse_limit_terms("Signed indivisible booking for the next flight: $120 total, one market and ad. No partial placement.")
    assert t.block_price_usd == 120 and t.indivisible
    t2 = parse_limit_terms("Signed account finance terms for this full $120 booking. Contribution is $9.20 per qualifying order, after costs.")
    assert t2.block_price_usd == 120 and t2.contribution_per_outcome_usd == 9.2
    assert parse_limit_terms("Next-cycle finance revision: contribution $11 before incentive. Not approved for the current booking.").not_approved
