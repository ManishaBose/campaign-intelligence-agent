import random

from engine.metrics import (
    combine_status, conversion_rate_pct, cost_per_outcome, cpc, cpm, ctr_pct, outcomes_per_100,
    pool_candidate, primary_value, rate_pct, unallocated_budget,
)
from engine.snapshots import select_outcome_snapshot, select_secondary_snapshot
from tests.factories import delivery, outcome, secondary


def test_formulas_from_the_brief():
    assert ctr_pct(2000, 100000) == 2
    assert cpc(500, 2000) == 0.25
    assert cpm(500, 100000) == 5
    assert conversion_rate_pct(50, 2000) == 2.5
    assert cost_per_outcome(500, 50) == 10
    assert rate_pct(4, 50) == 8
    assert outcomes_per_100(50, 500) == 10
    assert unallocated_budget(1000, [900]) == 100


def test_undefined_is_none_and_measured_zero_is_zero():
    assert cost_per_outcome(100, 0) is None
    assert rate_pct(0, 25) == 0
    assert rate_pct(0, 0) is None
    assert ctr_pct(0, 100) == 0


def test_pooled_cost_is_total_spend_over_total_outcomes_not_mean_of_ratios():
    ds = [delivery("d1", spend=100), delivery("d2", spend=200)]
    o = {"d1": select_outcome_snapshot([outcome("r1", "d1", 20)], "d1", "first_fulfilled_order", "2026-06-01"),
         "d2": select_outcome_snapshot([outcome("r2", "d2", 10)], "d2", "first_fulfilled_order", "2026-06-01")}
    s = {"d1": select_secondary_snapshot([secondary("s1", "d1", 1, 10)], "d1", "return_rate", "2026-06-01"),
         "d2": select_secondary_snapshot([secondary("s2", "d2", 3, 30)], "d2", "return_rate", "2026-06-01")}
    p = pool_candidate(ds, o, s)
    assert p.cost_per_outcome == 10.0  # 300/30; the mean of 5 and 20 would be 12.5
    assert p.secondary_numerator == 4 and p.secondary_denominator == 40
    assert p.secondary_rate_pct == 10.0
    assert p.outcome_status == "confirmed"


def test_pending_component_makes_the_pool_pending_with_no_value():
    ds = [delivery("d1"), delivery("d2")]
    o = {"d1": select_outcome_snapshot([outcome("r1", "d1", 5)], "d1", "first_fulfilled_order", "2026-06-01"),
         "d2": select_outcome_snapshot([outcome("r2", "d2", None, settles_on="2026-06-08")], "d2",
                                       "first_fulfilled_order", "2026-06-01")}
    p = pool_candidate(ds, o, {})
    assert p.outcome_status == "pending" and p.outcomes is None and p.cost_per_outcome is None
    assert p.outcome_settles_on == "2026-06-08"


def test_confirmed_zero_outcomes_keeps_zero_but_cost_is_undefined():
    d = delivery("d1")
    o = {"d1": select_outcome_snapshot([outcome("r1", "d1", 0)], "d1", "first_fulfilled_order", "2026-06-01")}
    p = pool_candidate([d], o, {})
    assert p.outcomes == 0 and p.cost_per_outcome is None and p.outcome_status == "confirmed"


def test_combine_status_precedence():
    assert combine_status(["confirmed", "pending", "unavailable"]) == "pending"
    assert combine_status(["confirmed", "unavailable"]) == "unavailable"
    assert combine_status(["confirmed", "partial_window"]) == "partial_window"
    assert combine_status([]) == "unavailable"


def test_primary_value_by_objective():
    assert primary_value("cost_per_outcome", 58, 19).value == 58 / 19
    assert primary_value("max_confirmed_outcomes", 64, 17).value == 17
    assert primary_value("net_value", 58, 19, 26).value == 436  # case_12 worked sample
    assert primary_value("net_value", 58, None, 26).value is None


def test_future_rows_never_change_a_selection():
    rng = random.Random(7)
    base = [outcome("r1", "d1", 10, reported_on="2026-05-10"),
            outcome("r2", "d1", 8, reported_on="2026-05-20", definition="Signed review replacing the cumulative snapshot.")]
    before = select_outcome_snapshot(base, "d1", "first_fulfilled_order", "2026-06-01")
    for i in range(50):
        extra = outcome(f"f{i}", "d1", rng.randint(0, 99), reported_on=f"2026-06-{rng.randint(2, 28):02d}")
        after = select_outcome_snapshot(base + [extra], "d1", "first_fulfilled_order", "2026-06-01")
        assert after == before
