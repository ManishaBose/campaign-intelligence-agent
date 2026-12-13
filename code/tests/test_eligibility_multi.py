import pytest

from engine.eligibility import Disposition, SecondaryConstraint, combine_constraints, evaluate_candidates
from tests import factories as f

RETURN = SecondaryConstraint(metric="return_rate", operator="<=", limit_pct=8)
ROUTING = SecondaryConstraint(metric="live_misroute_rate", operator="<=", limit_pct=0)


def one_ad(secondaries):
    return f.bundle(
        scopes=[f.scope("s1")], ads=[f.ad("ad_a")], deliveries=[f.delivery("d_a", ad_id="ad_a", spend=100)],
        outcomes=[f.outcome("o1", "d_a", 10)], secondaries=secondaries,
    )


def sec(metric, num, den, **kw):
    return f.secondary(f"r_{metric}", "d_a", num, den, metric=metric, **kw)


def evaluate(secondaries, constraints):
    (e,) = evaluate_candidates(one_ad(secondaries), constraints=constraints)
    return e


def test_passes_only_when_every_constraint_passes():
    e = evaluate([sec("return_rate", 5, 100), sec("live_misroute_rate", 0, 50)], [RETURN, ROUTING])
    assert e.fundable and e.meets_limit is True and len(e.constraint_results) == 2


def test_one_failing_constraint_fails_the_candidate():
    e = evaluate([sec("return_rate", 5, 100), sec("live_misroute_rate", 1, 50)], [RETURN, ROUTING])
    assert e.disposition is Disposition.SECONDARY_FAILS and e.meets_limit is False
    assert [c.meets_limit for c in e.constraint_results] == [True, False]


def test_unestablished_constraint_blocks_funding_even_if_other_passes():
    e = evaluate([sec("return_rate", 5, 100)], [RETURN, ROUTING])  # routing metric has no report
    assert e.disposition is Disposition.SECONDARY_UNAVAILABLE and e.meets_limit is None


def test_pending_constraint_reports_pending():
    e = evaluate([sec("return_rate", 5, 100), sec("live_misroute_rate", None, 50, settles_on="2026-06-09")], [RETURN, ROUTING])
    assert e.disposition is Disposition.SECONDARY_PENDING and not e.fundable


def test_definite_failure_outranks_pending_or_missing():
    e = evaluate([sec("return_rate", 20, 100)], [RETURN, ROUTING])
    assert e.disposition is Disposition.SECONDARY_FAILS and e.meets_limit is False


def test_single_constraint_list_matches_legacy_parameters():
    b = one_ad([sec("return_rate", 5, 100)])
    legacy = evaluate_candidates(b)
    listed = evaluate_candidates(b, constraints=[RETURN])
    assert [(x.disposition, x.meets_limit, x.pooled) for x in legacy] == [(x.disposition, x.meets_limit, x.pooled) for x in listed]


def test_empty_constraints_means_no_secondary_gate():
    (e,) = evaluate_candidates(one_ad([]), constraints=[])
    assert e.fundable and e.meets_limit is True


def test_constraints_and_legacy_parameters_are_mutually_exclusive():
    with pytest.raises(ValueError):
        evaluate_candidates(one_ad([]), constraints=[RETURN], limit_pct=5)


def test_combine_constraints_truth_table():
    from engine.eligibility import ConstraintResult as C

    def c(m):
        return C(metric="m", operator="<=", limit_pct=1, numerator=None, denominator=None, rate_pct=None, status="x", meets_limit=m)
    assert combine_constraints([c(True), c(True)]) is True
    assert combine_constraints([c(True), c(None)]) is None
    assert combine_constraints([c(None), c(False)]) is False
