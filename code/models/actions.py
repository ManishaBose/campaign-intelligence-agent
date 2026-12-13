"""The agent's closed action vocabulary: call a tool, submit a finding, or finalize (ARCHITECTURE 5.7)."""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional, Union

from pydantic import Field

from models.request import Frozen


class RestrictionKind(str, Enum):
    """The only findings that can change the problem: remove an ad (optionally in one scope) from funding."""

    EXCLUDE_AD = "exclude_ad"
    EXCLUDE_AD_IN_SCOPE = "exclude_ad_in_scope"


class CallTool(Frozen):
    type: Literal["call_tool"] = "call_tool"
    tool: str
    arguments: dict[str, Any] = {}


class SubmitFinding(Frozen):
    """A claim backed by a literal quote from a case text. Accepted findings re-version the pack."""

    type: Literal["submit_finding"] = "submit_finding"
    restriction_kind: RestrictionKind
    ad_id: str
    scope_id: Optional[str] = None
    source: Literal["question", "brief", "limit_reason"]
    source_id: str = ""      # brief heading or limit_id; empty for the question
    quote: str = Field(min_length=8)
    rationale: str = ""


class Finalize(Frozen):
    """Judgement content only; numbers come from the canonical solve referenced by `solver_result_handle`."""

    type: Literal["finalize"] = "finalize"
    solver_result_handle: str
    dispositions: dict[str, str] = {}   # "scope|ad" -> agent's disposition label, checked against the pack
    rationale: str = ""
    cited_handles: tuple[str, ...] = ()
    test_recommendation: Optional[str] = None


Action = Union[CallTool, SubmitFinding, Finalize]
