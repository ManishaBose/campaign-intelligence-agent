"""Experiment cost, budget fit and timeline arithmetic (pure functions).

- cost = arms * media floor per arm + one-time setup fee + other fees;
- available_for_test = request budget minus rollout allocation (NOT deducted from unallocated_budget_usd);
- timeline: the start date is day zero; the result is ready after the full delivery days and then the full
  review days: ready = start + delivery_days + review_days. It fits only if ready <= deadline;
- fits_deadline is reported only when a deadline is stated AND the timeline inputs are known (else None).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from models.request import Frozen


class ExperimentDesign(Frozen):
    arms: int = 2
    media_per_arm_usd: float
    setup_fee_usd: float = 0.0
    other_fees_usd: float = 0.0
    start_date: Optional[str] = None
    delivery_days: Optional[int] = None
    review_days: Optional[int] = None
    deadline: Optional[str] = None
    required_per_arm: Optional[int] = None
    available_per_arm: Optional[int] = None


class ExperimentEstimate(Frozen):
    estimated_cost_usd: float
    available_for_test_usd: float
    fits_budget: bool
    shortfall_usd: float
    affordable_per_arm_usd: float
    room_above_minimum_usd: float
    result_ready_on: Optional[str]
    fits_deadline: Optional[bool]
    capacity_ok: Optional[bool]
    notes: tuple[str, ...] = ()


def available_for_test(budget_usd: float, allocated_usd: float) -> float:
    return round(budget_usd - allocated_usd, 2)


def result_ready_on(start_date: str, delivery_days: int, review_days: int) -> str:
    return (date.fromisoformat(start_date) + timedelta(days=delivery_days + review_days)).isoformat()


def estimate_experiment(design: ExperimentDesign, available_usd: float) -> ExperimentEstimate:
    cost = round(design.arms * design.media_per_arm_usd + design.setup_fee_usd + design.other_fees_usd, 2)
    fits = cost <= available_usd
    fixed = design.setup_fee_usd + design.other_fees_usd
    affordable = max(0.0, round((available_usd - fixed) / design.arms, 2)) if design.arms else 0.0
    notes: list[str] = []
    ready = None
    fits_deadline: Optional[bool] = None
    if design.start_date and design.delivery_days is not None and design.review_days is not None:
        ready = result_ready_on(design.start_date, design.delivery_days, design.review_days)
        if design.deadline:
            fits_deadline = ready <= design.deadline
    elif design.deadline:
        notes.append("deadline stated but timeline inputs are incomplete; fits_deadline not established")
    capacity_ok = None
    if design.required_per_arm is not None and design.available_per_arm is not None:
        capacity_ok = design.available_per_arm >= design.required_per_arm
    return ExperimentEstimate(
        estimated_cost_usd=cost, available_for_test_usd=round(available_usd, 2), fits_budget=fits,
        shortfall_usd=round(max(0.0, cost - available_usd), 2),
        affordable_per_arm_usd=affordable,
        room_above_minimum_usd=round(available_usd - cost, 2),
        result_ready_on=ready, fits_deadline=fits_deadline, capacity_ok=capacity_ok, notes=tuple(notes),
    )
