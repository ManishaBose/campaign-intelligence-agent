"""Peer benchmark comparability. Peers inform what is plausible; they are never fundable and never the evidence of record."""
from __future__ import annotations

from collections import defaultdict

from engine.metrics import pool_candidate
from engine.snapshots import select_outcome_snapshot, select_secondary_snapshot
from models.evidence import PeerEvidence, RawEvidenceBundle
from models.pack import CriterionResult, PeerBenchmark


def _norm(s: str | None) -> str:
    return " ".join((s or "").lower().split())


def build_peer_benchmarks(bundle: RawEvidenceBundle, peers: PeerEvidence, client_windows: set[int],
                          *, secondary_metric: str) -> tuple[PeerBenchmark, ...]:
    """One record per peer (scope, ad). Comparable only if goal, audience, measurement window and settlement all match."""
    req = bundle.context.request
    as_of = bundle.context.as_of
    client_audiences = {(_norm(s.audience), _norm(s.country)) for s in bundle.scopes}
    scopes = {s.scope_id: s for s in peers.scopes}
    groups: dict[tuple[str, str], list] = defaultdict(list)
    for d in peers.deliveries:
        groups[(d.scope_id, d.ad_id)].append(d)

    out: list[PeerBenchmark] = []
    for (scope_id, ad_id) in sorted(groups):
        ds = groups[(scope_id, ad_id)]
        o = {d.delivery_id: select_outcome_snapshot(peers.outcome_reports, d.delivery_id, req.success_event, as_of)
             for d in ds}
        s = {d.delivery_id: select_secondary_snapshot(peers.secondary_reports, d.delivery_id, secondary_metric, as_of)
             for d in ds}
        p = pool_candidate(ds, o, s)
        scope = scopes.get(scope_id)

        has_goal = p.outcomes is not None and p.outcome_status != "unavailable"
        aud_ok = scope is not None and (_norm(scope.audience), _norm(scope.country)) in client_audiences
        window_ok = bool(set(p.secondary_window_days) & client_windows) if client_windows else bool(p.secondary_window_days)
        settled = p.outcome_status == "confirmed"
        criteria = (
            CriterionResult(name="goal", ok=has_goal,
                            detail=f"reports {req.success_event}" if has_goal else f"no {req.success_event} outcome"),
            CriterionResult(name="audience", ok=aud_ok,
                            detail="audience and country match a client scope" if aud_ok else "audience or country differs"),
            CriterionResult(name="measurement_window", ok=window_ok,
                            detail=f"peer windows {sorted(p.secondary_window_days)} vs client {sorted(client_windows)}"),
            CriterionResult(name="settled", ok=settled, detail=f"outcome status {p.outcome_status}"),
        )
        handles = tuple(sorted({scope_id, ad_id, *p.delivery_ids, *p.outcome_report_ids, *p.secondary_report_ids}))
        out.append(PeerBenchmark(
            ad_id=ad_id, scope_id=scope_id, comparable=all(c.ok for c in criteria), criteria=criteria,
            spend_usd=p.spend_usd, outcomes=p.outcomes, outcome_status=p.outcome_status,
            cost_per_outcome_usd=p.cost_per_outcome, secondary_rate_pct=p.secondary_rate_pct,
            secondary_window_days=tuple(p.secondary_window_days), evidence_handles=handles))
    return tuple(out)
