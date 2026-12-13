"""Immutable request-level facts (CaseContext). Interpretation of the question lives elsewhere."""
from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, field_validator

Objective = Literal["cost_per_outcome", "net_value", "max_confirmed_outcomes"]
Operator = Literal["<=", ">="]


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class MarketingRequest(Frozen):
    case_id: str
    campaign_id: str
    question: str
    as_of: str
    decision_deadline: Optional[str] = None
    budget_usd: float
    objective: Objective
    success_event: str
    outcome_value_usd: Optional[float] = None
    incentive_cost_usd: Optional[float] = None
    secondary_metric: str
    secondary_operator: Operator
    secondary_limit_pct: float

    @field_validator("as_of", "decision_deadline")
    @classmethod
    def _iso_date(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            date.fromisoformat(v)
        return v

    @field_validator("budget_usd")
    @classmethod
    def _non_negative_budget(cls, v: float) -> float:
        if v < 0:
            raise ValueError("budget_usd must be non-negative")
        return v


class BriefSection(Frozen):
    heading: str
    body: str


class CampaignBrief(Frozen):
    campaign_id: str
    title: str
    sections: tuple[BriefSection, ...]
    raw_text: str


class CaseContext(Frozen):
    """Everything known for certain about a case before any interpretation."""

    request: MarketingRequest
    brief: CampaignBrief

    @property
    def case_id(self) -> str:
        return self.request.case_id

    @property
    def as_of(self) -> str:
        return self.request.as_of

    @property
    def campaign_id(self) -> str:
        return self.request.campaign_id
