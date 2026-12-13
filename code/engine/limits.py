"""Limit resolution: versions, applicability, closure, and cap arithmetic (pure functions).

A limit row is *applicable* iff reported_on <= as_of and effective_on <= as_of. Among applicable rows for
one (scope, ad) the winner is: not provisional/superseded text, then latest effective_on, then latest
reported_on, then limit_id. Rows whose text says "not approved" are never used.
"""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Iterable, Optional

from models.request import Frozen

_NOT_APPROVED = re.compile(r"not approved", re.I)
_PROVISIONAL = re.compile(
    r"provisional|preliminary|superseded by|supersedes it|earlier .*quote|working draft", re.I
)
_BLOCK_PRICE = re.compile(r"\$(\d+(?:\.\d+)?)\s+total", re.I)
_FULL_BOOKING = re.compile(r"full \$(\d+(?:\.\d+)?)\s+booking", re.I)
_CONTRIBUTION = re.compile(r"contribution (?:is )?\$(\d+(?:\.\d+)?)(?: per qualifying order)?", re.I)
_NO_PARTIAL = re.compile(r"no partial", re.I)


class ResolvedLimit(Frozen):
    scope_id: str
    ad_id: str
    limit_id: str
    max_spend_usd: Optional[float]
    remaining_capacity: Optional[int]
    effective_on: str
    reported_on: str
    reason: str
    closed: bool
    superseded_ids: tuple[str, ...] = ()
    ignored_ids: tuple[str, ...] = ()
    not_yet_effective_ids: tuple[str, ...] = ()


def is_provisional_text(reason: str) -> bool:
    return bool(_PROVISIONAL.search(reason))


def is_not_approved_text(reason: str) -> bool:
    return bool(_NOT_APPROVED.search(reason))


def resolve_limits(rows: Iterable, as_of: str) -> dict[tuple[str, str], ResolvedLimit]:
    by_key: dict[tuple[str, str], list] = {}
    for r in rows:
        if r.reported_on > as_of:
            continue
        by_key.setdefault((r.scope_id, r.ad_id), []).append(r)
    out: dict[tuple[str, str], ResolvedLimit] = {}
    for key, group in by_key.items():
        future = tuple(sorted(r.limit_id for r in group if r.effective_on > as_of))
        applicable = [r for r in group if r.effective_on <= as_of]
        ignored = tuple(sorted(r.limit_id for r in applicable if is_not_approved_text(r.reason)))
        usable = [r for r in applicable if not is_not_approved_text(r.reason)]
        if not usable:
            continue
        usable.sort(key=lambda r: (not is_provisional_text(r.reason), r.effective_on, r.reported_on, r.limit_id))
        win = usable[-1]
        closed = (win.remaining_capacity == 0) or (win.max_spend_usd == 0)
        out[key] = ResolvedLimit(
            scope_id=key[0], ad_id=key[1], limit_id=win.limit_id, max_spend_usd=win.max_spend_usd,
            remaining_capacity=win.remaining_capacity, effective_on=win.effective_on,
            reported_on=win.reported_on, reason=win.reason, closed=closed,
            superseded_ids=tuple(sorted(r.limit_id for r in usable if r.limit_id != win.limit_id)),
            ignored_ids=ignored, not_yet_effective_ids=future,
        )
    return out


def capacity_spend_cap(remaining_capacity: Optional[int], cost_per_outcome: Optional[float]) -> Optional[Fraction]:
    """Dollar equivalent of a unit capacity: units * historical cost per outcome. None if undefined."""
    if remaining_capacity is None or cost_per_outcome is None:
        return None
    return Fraction(remaining_capacity) * Fraction(cost_per_outcome).limit_denominator(10**6)


class ScopeCapVersion(Frozen):
    effective_on: str
    amount_usd: float


def effective_group_cap(versions: Iterable[ScopeCapVersion], as_of: str) -> Optional[float]:
    """Cross-scope group caps are versioned by date; the latest version effective at as_of applies."""
    live = [v for v in versions if v.effective_on <= as_of]
    if not live:
        return None
    return max(live, key=lambda v: v.effective_on).amount_usd


class LimitTerms(Frozen):
    block_price_usd: Optional[float] = None
    contribution_per_outcome_usd: Optional[float] = None
    indivisible: bool = False
    not_approved: bool = False


def parse_limit_terms(reason: str) -> LimitTerms:
    """Extract unambiguous numeric terms from a limit's free text (cross-check for the LLM spec)."""
    price = _BLOCK_PRICE.search(reason) or _FULL_BOOKING.search(reason)
    contrib = _CONTRIBUTION.search(reason)
    return LimitTerms(
        block_price_usd=float(price.group(1)) if price else None,
        contribution_per_outcome_usd=float(contrib.group(1)) if contrib else None,
        indivisible=bool(_NO_PARTIAL.search(reason) or "indivisible" in reason.lower()),
        not_approved=is_not_approved_text(reason),
    )
