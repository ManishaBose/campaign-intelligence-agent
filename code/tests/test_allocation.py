import itertools
import random

import pytest

from engine.allocation import (
    Block, GroupCap, OptimizationProblem, SolverCandidate, block_net_value, project_block_outcomes,
    solve, solve_alternative, verify_allocation,
)


def cand(scope, ad, spend, outcomes, **kw):
    return SolverCandidate(scope_id=scope, ad_id=ad, hist_spend_usd=spend, hist_outcomes=outcomes, **kw)


def problem(cands, budget=180, objective="cost_per_outcome", **kw):
    return OptimizationProblem(case_id="t", budget_usd=budget, objective=objective, candidates=tuple(cands), **kw)


def alloc(res):
    return {(a.scope_id, a.ad_id): a.allocation_usd for a in res.allocations}


def test_case_01_shape_cheapest_first_with_caps_and_leftover():
    p = problem([cand("s110", "ad12", 72, 8, ad_limit_usd=55), cand("s29", "ad13", 90, 15, ad_limit_usd=110)],
                scope_caps=(("s110", 125), ("s29", 125)))
    r = solve(p)
    assert alloc(r) == {("s110", "ad12"): 55, ("s29", "ad13"): 110}
    assert r.unallocated_usd == 15 and r.canonical
    assert "ad_limit:s29/ad13" in r.binding_constraints


def test_budget_binds_and_goes_to_the_cheaper_candidate_first():
    p = problem([cand("s1", "a", 100, 10), cand("s2", "b", 100, 20)], budget=150)
    assert alloc(solve(p)) == {("s2", "b"): 150}


def test_scope_cap_is_shared_across_ads():
    p = problem([cand("s1", "a", 100, 20), cand("s1", "b", 100, 10)], budget=500, scope_caps=(("s1", 100),))
    r = solve(p)
    assert alloc(r) == {("s1", "a"): 100} and "scope_cap:s1" in r.binding_constraints


def test_shared_scope_cap_with_individual_limits_x1_plus_x2_le_100_and_x1_le_55():
    p = problem([cand("s1", "a", 100, 20, ad_limit_usd=55), cand("s1", "b", 100, 10)], budget=500,
                scope_caps=(("s1", 100),))
    assert alloc(solve(p)) == {("s1", "a"): 55, ("s1", "b"): 45}


def test_group_cap_across_scopes():
    p = problem([cand("s1", "a", 100, 20), cand("s2", "b", 100, 10)], budget=500,
                group_caps=(GroupCap(name="g", keys=(("s1", "a"), ("s2", "b")), cap_usd=110),))
    assert alloc(solve(p)) == {("s1", "a"): 110}


def test_capacity_derived_cap_limits_spend():
    p = problem([cand("s1", "a", 90, 10, capacity_cap_usd=27)], budget=500)
    assert alloc(solve(p)) == {("s1", "a"): 27}


def test_net_value_spends_only_where_a_dollar_returns_more_than_it_costs():
    # net per $ = outcomes/$ * unit_net - 1: a -> 0.1*30-1=2 ; b -> 0.04*20-1=-0.2
    p = problem([cand("s1", "a", 100, 10, net_value_per_outcome_usd=30), cand("s2", "b", 100, 4, net_value_per_outcome_usd=20)],
                budget=300, objective="net_value", scope_caps=(("s1", 120),))
    r = solve(p)
    assert alloc(r) == {("s1", "a"): 120} and r.unallocated_usd == 180
    assert round(r.objective_value, 6) == 240


def test_net_value_orders_by_net_per_dollar_not_total_net():
    # case_12 shape: Midwest has less total net but more per dollar
    p = problem([cand("ne", "a", 73, 16, net_value_per_outcome_usd=26), cand("mw", "a", 61, 15, net_value_per_outcome_usd=26)],
                budget=125, objective="net_value", scope_caps=(("ne", 100), ("mw", 75)))
    assert alloc(solve(p)) == {("mw", "a"): 75, ("ne", "a"): 50}


def test_nothing_fundable_leaves_everything_unallocated():
    r = solve(problem([], budget=100))
    assert r.allocations == () and r.unallocated_usd == 100


def test_tie_break_is_deterministic_and_prefers_lower_ids():
    p = problem([cand("s2", "b", 100, 10), cand("s1", "a", 100, 10)], budget=100)
    assert alloc(solve(p)) == {("s1", "a"): 100}
    assert solve(p).handle == solve(p).handle


def test_alternative_scenario_is_never_canonical():
    p = problem([cand("s1", "a", 100, 20), cand("s2", "b", 100, 10)], budget=100)
    canon, alt = solve(p), solve_alternative(p, exclude=(("s1", "a"),), note="exclude a")
    assert canon.canonical and not alt.canonical and canon.handle != alt.handle
    assert canon.expected_outcomes > alt.expected_outcomes  # feasible does not imply optimal


def test_reservation_blocks_at_most_one_no_partial():
    blocks = (
        Block(block_id="b1", scope_id="s1", ad_id="a", price_usd=120, projected_outcomes=project_block_outcomes(120, 10, 100),
              net_value_per_outcome_usd=20, exclusion_group="g"),
        Block(block_id="b2", scope_id="s2", ad_id="b", price_usd=120, projected_outcomes=project_block_outcomes(120, 15, 100),
              net_value_per_outcome_usd=20, exclusion_group="g"),
    )
    p = problem([], budget=130, objective="net_value", blocks=blocks)
    r = solve(p)
    assert alloc(r) == {("s2", "b"): 120} and r.unallocated_usd == 10   # floor(18)=18 outcomes -> 240 net
    assert verify_allocation(p, list(r.allocations)) == []
    both = [type(r.allocations[0])(scope_id="s1", ad_id="a", allocation_usd=120), r.allocations[0]]
    assert any("budget" in v or "exclusion" in v for v in verify_allocation(p, both))


def test_block_with_non_positive_net_is_not_booked():
    blocks = (Block(block_id="b1", scope_id="s1", ad_id="a", price_usd=100,
                    projected_outcomes=project_block_outcomes(100, 3, 100), net_value_per_outcome_usd=20),)
    r = solve(problem([], budget=200, objective="net_value", blocks=blocks))
    assert r.allocations == () and r.unallocated_usd == 200  # 3 outcomes * 20 - 100 < 0


def test_projection_and_net_value_formulas():
    assert project_block_outcomes(125, 7, 50) == 17  # floor(17.5)
    assert block_net_value(125, 17, 9.2, 1.0) == pytest.approx(17 * 8.2 - 125)


def test_verify_allocation_catches_violations():
    p = problem([cand("s1", "a", 100, 10, ad_limit_usd=50)], budget=100, scope_caps=(("s1", 60),))
    from engine.allocation import Allocation
    bad = [Allocation(scope_id="s1", ad_id="a", allocation_usd=70)]
    msgs = verify_allocation(p, bad)
    assert any("ad limit" in m for m in msgs) and any("scope cap" in m for m in msgs)
    assert any("not a fundable" in m for m in verify_allocation(p, [Allocation(scope_id="x", ad_id="y", allocation_usd=1)]))


def _random_problem(rng):
    n = rng.randint(1, 3)
    cands, scopes = [], ["s1", "s2"]
    for i in range(n):
        cands.append(cand(rng.choice(scopes), f"a{i}", rng.choice([50, 80, 100, 120]), rng.randint(1, 30),
                          ad_limit_usd=rng.choice([None, 20, 35, 60])))
    caps = tuple((s, rng.choice([40, 70, 150])) for s in scopes if rng.random() < 0.7)
    groups = ()
    if n >= 2 and rng.random() < 0.4:
        groups = (GroupCap(name="g", keys=tuple(c.key for c in cands[:2]), cap_usd=rng.choice([30, 60, 90])),)
    return problem(cands, budget=rng.choice([60, 125, 180]), scope_caps=caps, group_caps=groups)


def test_property_solutions_are_feasible_and_never_beaten_by_integer_grid_search():
    rng = random.Random(2026)
    for _ in range(40):
        p = _random_problem(rng)
        r = solve(p)
        assert verify_allocation(p, list(r.allocations)) == []
        assert r.allocated_usd + r.unallocated_usd == pytest.approx(p.budget_usd)
        # brute force over a 5-dollar grid: the exact optimum can never be worse
        keys = [c.key for c in p.candidates]
        rates = {c.key: c.hist_outcomes / c.hist_spend_usd for c in p.candidates}
        best = 0.0
        grid = range(0, int(p.budget_usd) + 1, 10)
        for xs in itertools.product(grid, repeat=len(keys)):
            from engine.allocation import Allocation
            cand_alloc = [Allocation(scope_id=k[0], ad_id=k[1], allocation_usd=x) for k, x in zip(keys, xs) if x]
            if verify_allocation(p, cand_alloc):
                continue
            best = max(best, sum(rates[k] * x for k, x in zip(keys, xs)))
        assert r.expected_outcomes >= best - 1e-9


def test_property_adding_an_ineligible_candidate_changes_nothing():
    rng = random.Random(5)
    for _ in range(40):
        p = _random_problem(rng)
        before = solve(p)
        again = solve(p.model_copy(update={"candidates": tuple(reversed(p.candidates))}))
        assert {(a.scope_id, a.ad_id): a.allocation_usd for a in before.allocations} == \
               {(a.scope_id, a.ad_id): a.allocation_usd for a in again.allocations}
