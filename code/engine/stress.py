"""Stress arithmetic for a rate with a fixed cohort: additional failures, tolerable failures, unresolved bounds."""
from __future__ import annotations

from fractions import Fraction
from typing import Optional

from models.request import Frozen


class StressResult(Frozen):
    base_rate_pct: Optional[float]
    stressed_rate_pct: Optional[float]
    stressed_meets_limit: Optional[bool]
    max_additional_failures: Optional[int]  # None when the base already fails or the cohort is empty


def _meets(rate: Fraction, operator: str, limit_pct: float) -> bool:
    return rate <= Fraction(str(limit_pct)) if operator == "<=" else rate >= Fraction(str(limit_pct))


def _pct(num: int, den: int) -> Fraction:
    return Fraction(num * 100, den)


def rate_with_additional(numerator: int, denominator: int, k: int) -> float:
    """k additional events in the same cohort: the denominator does not grow."""
    return round(float(_pct(numerator + k, denominator)), 2)


def max_additional_failures(numerator: int, denominator: int, limit_pct: float) -> Optional[int]:
    """Largest k with (numerator + k) / denominator * 100 <= limit_pct (upper-limit metrics only)."""
    if denominator <= 0 or not _meets(_pct(numerator, denominator), "<=", limit_pct):
        return None
    k = int(Fraction(str(limit_pct)) * denominator / 100) - numerator
    return max(k, 0)


def unresolved_bounds(adjudicated_failures: int, cohort: int, unresolved: int) -> tuple[float, float]:
    """(best, worst) failure rate over a fixed cohort when `unresolved` items may each add at most one failure."""
    return rate_with_additional(adjudicated_failures, cohort, 0), rate_with_additional(adjudicated_failures, cohort, unresolved)


def stress(numerator: int, denominator: int, operator: str, limit_pct: float, k: int) -> StressResult:
    if denominator <= 0:
        return StressResult(base_rate_pct=None, stressed_rate_pct=None, stressed_meets_limit=None, max_additional_failures=None)
    stressed = _pct(numerator + k, denominator)
    return StressResult(
        base_rate_pct=round(float(_pct(numerator, denominator)), 2),
        stressed_rate_pct=round(float(stressed), 2),
        stressed_meets_limit=_meets(stressed, operator, limit_pct),
        max_additional_failures=max_additional_failures(numerator, denominator, limit_pct) if operator == "<=" else None,
    )
