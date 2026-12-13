"""Snapshot selection for cumulative reports (pure functions, no I/O).

Rules (see ARCHITECTURE 2.3):
- Only rows with reported_on <= as_of are considered (defence in depth; the repository already filters).
- For one (delivery, event) the latest *authoritative* visible snapshot wins. Snapshots are cumulative
  or replacing, never additive, so counts are never summed across snapshots.
- A non-authoritative export (operational dashboard, placeholder, planning deck, provisional) never
  supersedes an authoritative report, even when it is published later.
- count NULL with settles_on set is a pending result; count NULL otherwise is unavailable.
"""
from __future__ import annotations

import re
from enum import Enum
from typing import Iterable, Literal, Optional

from models.request import Frozen

MetricStatus = Literal["confirmed", "pending", "unavailable", "partial_window", "projected"]

_NON_AUTHORITATIVE = re.compile(
    r"^\s*(operational dashboard|dashboard placeholder|planning deck|provisional)", re.I
)
_REPLACING = re.compile(r"replacing the cumulative snapshot", re.I)
_PARTIAL = re.compile(r"partial export|final day is (?:a )?(?:partial|incomplete)|incomplete", re.I)


class SnapshotKind(str, Enum):
    AUTHORITATIVE = "authoritative"
    REPLACEMENT = "replacement"
    NON_AUTHORITATIVE = "non_authoritative"


def classify_definition(text: Optional[str]) -> SnapshotKind:
    text = text or ""
    if _NON_AUTHORITATIVE.search(text):
        return SnapshotKind.NON_AUTHORITATIVE
    if _REPLACING.search(text):
        return SnapshotKind.REPLACEMENT
    return SnapshotKind.AUTHORITATIVE


def is_partial_window(text: Optional[str]) -> bool:
    return bool(_PARTIAL.search(text or ""))


class Snapshot(Frozen):
    report_id: str
    delivery_id: str
    event: str
    count: Optional[int]
    status: MetricStatus
    reported_on: str
    settles_on: Optional[str]
    kind: SnapshotKind
    # Earlier visible reports for the same (delivery, event) that this snapshot supersedes or outranks.
    superseded_report_ids: tuple[str, ...] = ()
    ignored_non_authoritative_ids: tuple[str, ...] = ()
    note: Optional[str] = None


class SecondarySnapshot(Frozen):
    report_id: str
    delivery_id: str
    metric: str
    numerator: Optional[int]
    denominator: Optional[int]
    window_days: int
    status: MetricStatus
    reported_on: str
    settles_on: Optional[str]
    superseded_report_ids: tuple[str, ...] = ()


def _outcome_status(count: Optional[int], settles_on: Optional[str], definition: Optional[str],
                    kind: SnapshotKind) -> tuple[MetricStatus, Optional[str]]:
    if kind is SnapshotKind.NON_AUTHORITATIVE:
        return "unavailable", "only a non-authoritative export is visible; its count is not usable"
    if count is None:
        if settles_on:
            return "pending", f"result settles on {settles_on}"
        return "unavailable", "no count and no settlement date"
    if is_partial_window(definition):
        return "partial_window", "measurement window is only partly covered"
    return "confirmed", None


def select_outcome_snapshot(reports: Iterable, delivery_id: str, event: str, as_of: str) -> Optional[Snapshot]:
    """Latest authoritative visible snapshot for (delivery, event), or None if no row is visible."""
    visible = [
        r for r in reports
        if r.delivery_id == delivery_id and r.event == event and r.reported_on <= as_of
    ]
    if not visible:
        return None
    visible.sort(key=lambda r: (r.reported_on, r.report_id))
    authoritative = [r for r in visible if classify_definition(r.measurement_definition) is not SnapshotKind.NON_AUTHORITATIVE]
    pool = authoritative or visible
    chosen = pool[-1]
    kind = classify_definition(chosen.measurement_definition)
    status, note = _outcome_status(chosen.count, chosen.settles_on, chosen.measurement_definition, kind)
    ignored = tuple(
        r.report_id for r in visible
        if classify_definition(r.measurement_definition) is SnapshotKind.NON_AUTHORITATIVE
        and r.report_id != chosen.report_id
    )
    return Snapshot(
        report_id=chosen.report_id, delivery_id=delivery_id, event=event, count=chosen.count,
        status=status, reported_on=chosen.reported_on, settles_on=chosen.settles_on, kind=kind,
        superseded_report_ids=tuple(r.report_id for r in pool if r.report_id != chosen.report_id),
        ignored_non_authoritative_ids=ignored, note=note,
    )


def select_secondary_snapshot(reports: Iterable, delivery_id: str, metric: str, as_of: str) -> Optional[SecondarySnapshot]:
    visible = [
        r for r in reports
        if r.delivery_id == delivery_id and r.metric == metric and r.reported_on <= as_of
    ]
    if not visible:
        return None
    visible.sort(key=lambda r: (r.reported_on, r.report_id))
    chosen = visible[-1]
    if chosen.numerator is None:
        status: MetricStatus = "pending" if chosen.settles_on else "unavailable"
    elif not chosen.denominator:
        status = "unavailable"  # a rate over an empty reviewed population is undefined
    else:
        status = "confirmed"
    return SecondarySnapshot(
        report_id=chosen.report_id, delivery_id=delivery_id, metric=metric,
        numerator=chosen.numerator, denominator=chosen.denominator, window_days=chosen.window_days,
        status=status, reported_on=chosen.reported_on, settles_on=chosen.settles_on,
        superseded_report_ids=tuple(r.report_id for r in visible[:-1]),
    )
