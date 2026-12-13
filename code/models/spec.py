"""Requirement specification: the validated, closed-vocabulary interpretation of the natural-language requirements.

The LLM produces a `RequirementSpec`; Python validates every rule against its cited source text and the case's
ID catalog, then compiles it into an `OptimizationProblem`. The model never writes the numerical problem.

Field names deliberately avoid `title`, `default` and `description` because the strict-schema converter strips
those keys from schema nodes.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from models.request import Frozen


class RuleKind(str, Enum):
    OUTCOME_DEFINITION = "outcome_definition"
    REFERENCE_DELIVERY = "reference_delivery"
    MIN_CONFIRMED_OUTCOMES = "min_confirmed_outcomes"
    GROUP_CAP = "group_cap"
    CONTRIBUTION_TERMS = "contribution_terms"
    RESERVATION_ALTERNATIVES = "reservation_alternatives"
    SECONDARY_CONSTRAINT = "secondary_constraint"
    EXCLUDE_CANDIDATES = "exclude_candidates"
    STRESS_TEST = "stress_test"
    TEST_DESIGN = "test_design"
    CONDITIONAL_TEST = "conditional_test"
    CREATIVE_EDIT_FEASIBILITY = "creative_edit_feasibility"
    DISTRACTOR_CLAIM = "distractor_claim"


# Kinds that change who may be funded or how much: a wrong or missing rule changes the decision.
ESSENTIAL_KINDS = frozenset({
    RuleKind.MIN_CONFIRMED_OUTCOMES, RuleKind.GROUP_CAP, RuleKind.CONTRIBUTION_TERMS,
    RuleKind.RESERVATION_ALTERNATIVES, RuleKind.SECONDARY_CONSTRAINT, RuleKind.EXCLUDE_CANDIDATES,
})

Source = Literal["question", "brief", "limit_reason", "measurement_def", "assignment_method"]
Role = Literal["rule", "ask", "informational", "distractor"]
Operator = Literal["<=", ">="]
StressMode = Literal["additional_failures", "worst_case_unresolved"]
Condition = Literal["settled_count_zero"]


class RequestedOutput(str, Enum):
    ROLLOUT_ALLOCATION = "rollout_allocation"
    COMPLETED_COMPARISON_REVIEW = "completed_comparison_review"
    PROPOSE_TEST = "propose_test"
    CREATIVE_RECOMMENDATION = "creative_recommendation"
    PEER_BENCHMARK = "peer_benchmark"
    STRESS_TEST = "stress_test"
    METRIC_REPORT = "metric_report"
    EXPLAIN_ONLY = "explain_only"


class Evidence(Frozen):
    source: Source
    source_id: str  # "question", a brief heading, a limit_id, a report_id or a comparison_id
    quote: str  # must occur literally in the cited source


class CapVersion(Frozen):
    effective_on: str  # ISO date
    amount_usd: float


class AdValue(Frozen):
    ad_id: str
    amount_usd: float


class RuleParams(Frozen):
    """Flat superset of per-kind parameters; unused fields stay null / empty. Python validates by kind."""

    n: Optional[int] = None  # min_confirmed_outcomes
    delivery_id: Optional[str] = None  # reference_delivery
    ad_ids: list[str] = []  # group_cap, exclude_candidates, conditional_test, contribution_terms
    scope_ids: list[str] = []  # exclude_candidates (and optional group_cap scope restriction)
    markets: list[str] = []  # exclude_candidates by market/city/audience NAME as written in the text; Python resolves to scopes
    cap_versions: list[CapVersion] = []  # group_cap
    ad_values: list[AdValue] = []  # contribution_terms stated in the question (USD per qualifying outcome)
    metric: Optional[str] = None  # secondary_constraint: exact metric name from the catalog
    operator: Optional[Operator] = None
    limit_pct: Optional[float] = None
    at_most_one: Optional[bool] = None  # reservation_alternatives
    indivisible: Optional[bool] = None
    leave_unallocated_if_nonpositive: Optional[bool] = None
    stress_mode: Optional[StressMode] = None  # stress_test
    stress_k: Optional[int] = None
    condition: Optional[Condition] = None  # conditional_test
    arms: Optional[int] = None  # test_design
    media_per_arm_usd: Optional[float] = None
    setup_fee_usd: Optional[float] = None
    other_fees_usd: Optional[float] = None
    delivery_days: Optional[int] = None
    review_days: Optional[int] = None
    start_date: Optional[str] = None
    test_deadline: Optional[str] = None
    required_per_arm: Optional[int] = None
    summary: Optional[str] = None  # one-line paraphrase for kinds without parameters


class Rule(Frozen):
    rule_id: str
    kind: RuleKind
    evidence: list[Evidence]
    params: RuleParams


class SentenceRole(Frozen):
    index: int
    role: Role
    rule_ids: list[str]


class RequirementSpec(Frozen):
    rules: list[Rule]
    sentence_map: list[SentenceRole]
    requested_outputs: list[RequestedOutput]
    unresolved: list[str]  # phrases or references the interpreter could not ground


REQUIRED_PARAMS: dict[RuleKind, tuple[str, ...]] = {
    RuleKind.MIN_CONFIRMED_OUTCOMES: ("n",),
    RuleKind.REFERENCE_DELIVERY: ("delivery_id",),
    RuleKind.GROUP_CAP: ("ad_ids", "cap_versions"),
    RuleKind.SECONDARY_CONSTRAINT: ("metric", "operator", "limit_pct"),
    RuleKind.EXCLUDE_CANDIDATES: (),  # at least one of ad_ids / scope_ids, checked by the validator
    RuleKind.STRESS_TEST: ("stress_mode",),
    RuleKind.CONDITIONAL_TEST: ("condition",),
    RuleKind.TEST_DESIGN: ("media_per_arm_usd",),
    RuleKind.RESERVATION_ALTERNATIVES: ("at_most_one", "indivisible"),
}
