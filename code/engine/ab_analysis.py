"""A/B comparison analysis (pure functions).

Structure: comparison_id -> arms (arm_id) -> deliveries. Each arm may span several deliveries. A delivery
whose assignment_method text signals contamination (audience expansion, household overlap, unlinked
rosters, repeat shoppers, unsigned cross-list reconciliation) is excluded from pooling and flagged.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Iterable, Literal, Optional

from engine.eligibility import meets_limit
from engine.metrics import PooledMetrics, pool_candidate
from engine.snapshots import select_outcome_snapshot, select_secondary_snapshot
from models.request import Frozen

_CONTAMINATED = re.compile(
    r"audience expansion|cannot clear|household overlap|repeat shoppers|unlinked roster|"
    r"cannot be joined|not been signed|never used the first-install|already exposed|open countertop",
    re.I,
)
_CLEAN = re.compile(
    r"mutually exclusive|disjoint subjects|distinct eligible keys|randomi[sz]ed|at random|"
    r"one eligible assignment per subject",
    re.I,
)
_CONFOUND = re.compile(r"also reports a|also changes|in addition to the", re.I)

Validity = Literal["clean", "contaminated", "unknown"]


class DeliveryAssignment(Frozen):
    delivery_id: str
    validity: Validity
    flags: tuple[str, ...] = ()


class ArmResult(Frozen):
    arm_id: str
    delivery_ids: tuple[str, ...]
    included_delivery_ids: tuple[str, ...]
    excluded: tuple[DeliveryAssignment, ...]
    pooled: Optional[PooledMetrics]
    meets_limit: Optional[bool]


class ComparisonAnalysis(Frozen):
    comparison_id: str
    arms: tuple[ArmResult, ...]
    varied: tuple[str, ...]
    held_fixed: tuple[str, ...]
    isolated_variable: bool
    flags: tuple[str, ...]


def assess_assignment(delivery_id: str, assignment_method: str) -> DeliveryAssignment:
    if _CONTAMINATED.search(assignment_method):
        return DeliveryAssignment(delivery_id=delivery_id, validity="contaminated",
                                  flags=("assignment text signals overlap, expansion or unlinked roster",))
    if _CLEAN.search(assignment_method):
        return DeliveryAssignment(delivery_id=delivery_id, validity="clean")
    return DeliveryAssignment(delivery_id=delivery_id, validity="unknown", flags=("assignment method not stated",))


def analyze_comparison(
    comparison_id: str,
    ab_arms: Iterable,
    deliveries: Iterable,
    outcome_reports: Iterable,
    secondary_reports: Iterable,
    *,
    as_of: str,
    success_event: str,
    secondary_metric: str,
    operator: str,
    limit_pct: float,
) -> ComparisonAnalysis:
    rows = [a for a in ab_arms if a.comparison_id == comparison_id and a.reported_on <= as_of]
    d_by_id = {d.delivery_id: d for d in deliveries}
    outcome_reports = list(outcome_reports)
    secondary_reports = list(secondary_reports)
    by_arm: dict[str, list] = defaultdict(list)
    for r in rows:
        by_arm[r.arm_id].append(r)
    arms: list[ArmResult] = []
    flags: list[str] = []
    for arm_id in sorted(by_arm):
        arm_rows = by_arm[arm_id]
        assigned = [assess_assignment(r.delivery_id, r.assignment_method) for r in arm_rows]
        usable = [a for a in assigned if a.validity != "contaminated" and a.delivery_id in d_by_id]
        excluded = tuple(a for a in assigned if a.validity == "contaminated")
        if excluded:
            flags.append(f"{arm_id}: excluded contaminated deliveries {[a.delivery_id for a in excluded]}")
        pooled = None
        verdict = None
        if usable:
            ds = [d_by_id[a.delivery_id] for a in usable]
            o = {d.delivery_id: select_outcome_snapshot(outcome_reports, d.delivery_id, success_event, as_of) for d in ds}
            s = {d.delivery_id: select_secondary_snapshot(secondary_reports, d.delivery_id, secondary_metric, as_of) for d in ds}
            pooled = pool_candidate(ds, o, s)
            if pooled.secondary_status == "confirmed":
                verdict = meets_limit(pooled.secondary_numerator, pooled.secondary_denominator, operator, limit_pct)
        arms.append(ArmResult(
            arm_id=arm_id, delivery_ids=tuple(sorted(r.delivery_id for r in arm_rows)),
            included_delivery_ids=tuple(sorted(a.delivery_id for a in usable)),
            excluded=excluded, pooled=pooled, meets_limit=verdict,
        ))
    changed = tuple(dict.fromkeys(r.changed_element for r in sorted(rows, key=lambda r: (r.arm_id, r.delivery_id))))
    held = tuple(dict.fromkeys(r.held_fixed for r in sorted(rows, key=lambda r: (r.arm_id, r.delivery_id))))
    confounded = any(_CONFOUND.search(c) for c in changed)
    if confounded:
        flags.append("changed_element reports an additional difference; the variable is not isolated")
    return ComparisonAnalysis(
        comparison_id=comparison_id, arms=tuple(arms), varied=changed, held_fixed=held,
        isolated_variable=not confounded, flags=tuple(flags),
    )
