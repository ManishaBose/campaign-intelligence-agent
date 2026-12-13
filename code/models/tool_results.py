"""Typed tool results and machine-readable errors. Nothing here carries as_of, case_id or a budget."""
from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from models.request import Frozen


class ErrorCode(str, Enum):
    UNKNOWN_ID = "unknown_id"                  # the ID is not in this case's visible catalog
    UNKNOWN_TOOL = "unknown_tool"
    INVALID_ARGUMENT = "invalid_argument"
    NOT_AVAILABLE = "not_available"            # data legitimately absent (e.g. captions before Stage 5)
    FORBIDDEN = "forbidden"                    # e.g. fund a peer, finalize a non-canonical plan
    FINDING_REJECTED = "finding_rejected"      # quote not found in its source, or unsupported kind
    COVERAGE_INCOMPLETE = "coverage_incomplete"
    PLAN_INVALID = "plan_invalid"
    DUPLICATE_CALL = "duplicate_call"          # identical call repeated; the earlier result is still valid
    BUDGET_EXHAUSTED = "budget_exhausted"      # agent step/token budget, raised by the loop not the tools


class ToolError(Frozen):
    code: ErrorCode
    message: str
    retryable: bool = False
    details: dict[str, Any] = {}


class ToolResponse(Frozen):
    ok: bool
    tool: str
    data: Optional[dict[str, Any]] = None
    error: Optional[ToolError] = None
    evidence_handles: tuple[str, ...] = ()
    pack_version: Optional[int] = None


def ok(tool: str, data: dict, handles, pack_version: int) -> ToolResponse:
    return ToolResponse(ok=True, tool=tool, data=data, evidence_handles=tuple(sorted(set(handles))),
                        pack_version=pack_version)


def fail(tool: str, code: ErrorCode, message: str, *, retryable: bool = False, pack_version: Optional[int] = None,
         **details) -> ToolResponse:
    return ToolResponse(ok=False, tool=tool, error=ToolError(code=code, message=message, retryable=retryable,
                                                             details=details), pack_version=pack_version)
