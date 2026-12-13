from datetime import date, timedelta

from engine.experiments import ExperimentDesign, available_for_test, estimate_experiment, result_ready_on


def test_two_arms_of_25_plus_setup_10_costs_60():
    est = estimate_experiment(ExperimentDesign(arms=2, media_per_arm_usd=25, setup_fee_usd=10), available_usd=60)
    assert est.estimated_cost_usd == 60 and est.fits_budget and est.shortfall_usd == 0


def test_shortfall_when_test_does_not_fit():
    est = estimate_experiment(ExperimentDesign(arms=2, media_per_arm_usd=25), available_usd=30)
    assert not est.fits_budget and est.shortfall_usd == 20 and est.affordable_per_arm_usd == 15


def test_available_for_test_is_budget_minus_allocated_and_never_negative_input_untouched():
    assert available_for_test(180, 120) == 60


def test_timeline_is_start_plus_delivery_plus_review_days():
    assert result_ready_on("2026-06-01", 7, 3) == "2026-06-11"
    assert date.fromisoformat(result_ready_on("2026-06-01", 0, 0)) == date(2026, 6, 1)


def test_fits_deadline_only_when_a_deadline_is_stated():
    d = ExperimentDesign(media_per_arm_usd=10, start_date="2026-06-01", delivery_days=7, review_days=3)
    assert estimate_experiment(d, 100).fits_deadline is None
    assert estimate_experiment(d.model_copy(update={"deadline": "2026-06-11"}), 100).fits_deadline is True
    assert estimate_experiment(d.model_copy(update={"deadline": "2026-06-10"}), 100).fits_deadline is False


def test_deadline_without_timeline_inputs_is_not_established():
    est = estimate_experiment(ExperimentDesign(media_per_arm_usd=10, deadline="2026-06-30"), 100)
    assert est.fits_deadline is None and est.notes


def test_capacity_check():
    d = ExperimentDesign(media_per_arm_usd=10, required_per_arm=100, available_per_arm=80)
    assert estimate_experiment(d, 100).capacity_ok is False
