from engine.ab_analysis import analyze_comparison, assess_assignment
from tests import factories as f

KW = dict(as_of="2026-06-01", success_event="first_fulfilled_order", secondary_metric="return_rate",
          operator="<=", limit_pct=8)


def run(arms, deliveries, outcomes, secondaries, **kw):
    return analyze_comparison("cmp", arms, deliveries, outcomes, secondaries, **{**KW, **kw})


def test_clean_assignments_pool_each_arm():
    arms = [f.ab_arm("cmp", "A", "d1"), f.ab_arm("cmp", "A", "d2"), f.ab_arm("cmp", "B", "d3")]
    ds = [f.delivery("d1", spend=40), f.delivery("d2", spend=60), f.delivery("d3", spend=100)]
    outs = [f.outcome("o1", "d1", 5), f.outcome("o2", "d2", 15), f.outcome("o3", "d3", 10)]
    secs = [f.secondary("s1", "d1", 1, 10), f.secondary("s2", "d2", 1, 30), f.secondary("s3", "d3", 5, 10)]
    res = {a.arm_id: a for a in run(arms, ds, outs, secs).arms}
    assert res["A"].pooled.cost_per_outcome == 5 and res["A"].pooled.secondary_rate_pct == 5  # pooled 2/40, not mean
    assert res["A"].meets_limit is True and res["B"].meets_limit is False


def test_contaminated_delivery_is_excluded_and_flagged():
    bad = "Automatic audience expansion could not clear overlap between arms."
    arms = [f.ab_arm("cmp", "A", "d1"), f.ab_arm("cmp", "A", "d2", assignment=bad)]
    ds = [f.delivery("d1", spend=50), f.delivery("d2", spend=50)]
    outs = [f.outcome("o1", "d1", 5), f.outcome("o2", "d2", 50)]
    secs = [f.secondary("s1", "d1", 0, 10), f.secondary("s2", "d2", 0, 10)]
    out = run(arms, ds, outs, secs)
    (arm,) = out.arms
    assert arm.included_delivery_ids == ("d1",) and arm.pooled.cost_per_outcome == 10
    assert [e.delivery_id for e in arm.excluded] == ["d2"] and out.flags


def test_additional_difference_in_changed_element_breaks_isolation():
    arms = [f.ab_arm("cmp", "A", "d1", changed="video; the treatment also reports a different landing page")]
    out = run(arms, [f.delivery("d1")], [], [])
    assert not out.isolated_variable


def test_clean_cues_are_valid():
    assert assess_assignment("d", "Subjects were randomized at random into disjoint subjects.").validity != "contaminated"
    assert assess_assignment("d", "Repeat shoppers were already exposed.").validity == "contaminated"


def test_rows_after_cutoff_are_ignored():
    arms = [f.ab_arm("cmp", "A", "d1", reported_on="2026-07-01")]
    assert run(arms, [f.delivery("d1")], [], []).arms == ()
