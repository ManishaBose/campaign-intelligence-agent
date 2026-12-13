"""The agent's only window onto a case. Every tool is idempotent and reads the case-bound pack; none takes as_of,
case_id or a budget (the case binding lives here, not in the model's hands)."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Callable, Optional
from creative.extract_media import split_media_paths
from creative.schema import CaptionStore
from engine.allocation import solve_alternative
from engine.experiments import ExperimentDesign, available_for_test, estimate_experiment
from engine.pack import build_pack, canonical_problem, citable_handles
from engine.snapshots import select_outcome_snapshot, select_secondary_snapshot
from models.actions import Finalize, RestrictionKind, SubmitFinding
from models.evidence import PeerEvidence, RawEvidenceBundle
from models.pack import AcceptedRestriction, EvaluatedEvidencePack
from models.tool_results import ErrorCode, ToolResponse, fail, ok
from spec.compiler import CompiledCase
from spec.sources import SourceTexts, norm

AGENT_LABELS = ("fund", "do_not_fund", "needs_evidence")
PROHIBITION = re.compile(r"\b(not|never|no longer|exclude\w*|pause\w*|paused|stop\w*|prohibit\w*|forbid\w*|ban\w*|"
                         r"retire\w*|withdraw\w*|remove\w*|off[- ]limits|cannot|can't|without)\b", re.I)

# name -> (required argument names, optional argument names); the contract table in IMPLEMENTATION_PLAN.md mirrors this.
TOOL_SIGNATURES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "get_candidate": (("scope_id", "ad_id"), ()),
    "inspect_delivery_evidence": (("delivery_id",), ()),
    "get_comparison": (("comparison_id",), ()),
    "get_video_segments": (("delivery_id",), ()),
    "get_creative_facts": (("ad_id",), ()),
    "get_peer_benchmark": ((), ("ad_id",)),
    "solve_scenario": (("exclude",), ("note",)),
    "estimate_experiment": ((), ("media_per_arm_usd", "arms", "setup_fee_usd", "other_fees_usd", "delivery_days",
                                  "review_days", "start_date", "deadline", "required_per_arm")),
}


def _dump(m) -> dict:
    return json.loads(m.model_dump_json())


class CaseToolbox:
    def __init__(self, bundle: RawEvidenceBundle, peers: PeerEvidence, compiled: CompiledCase,
                 captions: Optional[CaptionStore] = None):
        self.captions = captions if captions is not None else CaptionStore.load()
        self.bundle = bundle
        self.peers = peers
        self.compiled = compiled
        self.sources = SourceTexts.from_bundle(bundle)
        self.citable = citable_handles(bundle, peers)
        self.restrictions: list[AcceptedRestriction] = []
        self._finding_ids: dict[str, AcceptedRestriction] = {}
        self.pack: EvaluatedEvidencePack = build_pack(bundle, peers, compiled)

    # -- dispatch -------------------------------------------------------------------
    def call(self, tool: str, arguments: Optional[dict] = None) -> ToolResponse:
        arguments = dict(arguments or {})
        fn: Optional[Callable[..., ToolResponse]] = getattr(self, f"_t_{tool}", None)
        sig = TOOL_SIGNATURES.get(tool)
        if fn is None or sig is None:
            return fail(tool, ErrorCode.UNKNOWN_TOOL, f"unknown tool {tool!r}", pack_version=self.pack.version,
                        available=sorted(TOOL_SIGNATURES))
        required, optional = sig
        missing = [a for a in required if a not in arguments]
        extra = [a for a in arguments if a not in required and a not in optional]
        if missing or extra:
            return fail(tool, ErrorCode.INVALID_ARGUMENT, "arguments do not match the tool signature",
                        pack_version=self.pack.version, missing=missing, unexpected=extra)
        try:
            return fn(**arguments)
        except (TypeError, ValueError) as exc:
            return fail(tool, ErrorCode.INVALID_ARGUMENT, str(exc), pack_version=self.pack.version)

    def _unknown(self, tool: str, kind: str, value: Any) -> ToolResponse:
        return fail(tool, ErrorCode.UNKNOWN_ID, f"{kind} {value!r} is not visible for this case",
                    pack_version=self.pack.version, kind=kind, value=str(value))

    # -- read tools -----------------------------------------------------------------
    def _t_get_candidate(self, scope_id: str, ad_id: str) -> ToolResponse:
        rec = self.pack.candidate(scope_id, ad_id)
        if rec is None:
            return self._unknown("get_candidate", "candidate", f"{scope_id}|{ad_id}")
        return ok("get_candidate", _dump(rec), rec.evidence_handles, self.pack.version)

    def _t_inspect_delivery_evidence(self, delivery_id: str) -> ToolResponse:
        t = "inspect_delivery_evidence"
        if delivery_id not in self.bundle.catalog.delivery_ids:
            return self._unknown(t, "delivery_id", delivery_id)
        b = self.bundle
        event = b.context.request.success_event
        outcomes = [r for r in b.outcome_reports if r.delivery_id == delivery_id]
        secondaries = [r for r in b.secondary_reports if r.delivery_id == delivery_id]
        metrics = sorted({r.metric for r in secondaries})
        chosen_o = select_outcome_snapshot(b.outcome_reports, delivery_id, event, b.context.as_of)
        chosen_s = {m: select_secondary_snapshot(b.secondary_reports, delivery_id, m, b.context.as_of) for m in metrics}
        d = next(x for x in b.deliveries if x.delivery_id == delivery_id)
        data = {
            "delivery": _dump(d),
            "outcome_reports": [_dump(r) for r in outcomes],
            "secondary_reports": [_dump(r) for r in secondaries],
            "selected_outcome": None if chosen_o is None else _dump(chosen_o),
            "selected_secondary": {m: None if s is None else _dump(s) for m, s in chosen_s.items()},
        }
        handles = {delivery_id, d.ad_id, d.scope_id, *(r.report_id for r in outcomes), *(r.report_id for r in secondaries)}
        return ok(t, data, handles, self.pack.version)

    def _t_get_comparison(self, comparison_id: str) -> ToolResponse:
        rec = next((c for c in self.pack.comparisons if c.analysis.comparison_id == comparison_id), None)
        if rec is None:
            return self._unknown("get_comparison", "comparison_id", comparison_id)
        return ok("get_comparison", _dump(rec), rec.evidence_handles, self.pack.version)

    def _t_get_video_segments(self, delivery_id: str) -> ToolResponse:
        t = "get_video_segments"
        tab = next((s for s in self.pack.segment_tables if s.delivery_id == delivery_id), None)
        if tab is None:
            if delivery_id not in self.bundle.catalog.delivery_ids:
                return self._unknown(t, "delivery_id", delivery_id)
            return fail(t, ErrorCode.NOT_AVAILABLE, "no video segment report for this delivery",
                        pack_version=self.pack.version)
        data = _dump(tab)
        data["definitions"] = {"retention_pct": "playbacks_at_end / playbacks_at_start * 100",
                               "cta_per_100_starts": "cta_clicks / playbacks_at_start * 100"}
        return ok(t, data, tab.evidence_handles, self.pack.version)

    def _t_get_creative_facts(self, ad_id: str) -> ToolResponse:
        t = "get_creative_facts"
        ad = next((a for a in self.bundle.ads if a.ad_id == ad_id), None)
        if ad is None:
            return self._unknown(t, "ad_id", ad_id)
        paths = split_media_paths(ad.media_path)
        data = {"ad_id": ad.ad_id, "ad_copy": ad.ad_copy, "cta": ad.cta, "media_paths": paths,
                "assets": [], "caption_status": "not_available",
                "note": "captions describe visible content only; they are lower-trust evidence than briefs and limits"}
        if not paths:
            data["caption_status"] = "no_media"
        elif self.captions is not None:
            got = self.captions.for_ad(ad.ad_id, paths)
            data["assets"] = got["assets"]
            data["caption_status"] = "complete" if not got["missing"] else "partial"
        return ok(t, data, {ad.ad_id}, self.pack.version)

    def _t_get_peer_benchmark(self, ad_id: Optional[str] = None) -> ToolResponse:
        t = "get_peer_benchmark"
        rows = [p for p in self.pack.peers if ad_id is None or p.ad_id == ad_id]
        if ad_id is not None and not rows:
            return self._unknown(t, "peer_ad_id", ad_id)
        handles = {h for p in rows for h in p.evidence_handles}
        return ok(t, {"peers": [_dump(p) for p in rows],
                      "note": "benchmarks only; peers are never fundable"}, handles, self.pack.version)

    # -- scenario tools -------------------------------------------------------------
    def _t_solve_scenario(self, exclude: list, note: str = "") -> ToolResponse:
        t = "solve_scenario"
        keys = []
        for item in exclude:
            if not isinstance(item, dict) or "scope_id" not in item or "ad_id" not in item:
                return fail(t, ErrorCode.INVALID_ARGUMENT, "exclude items need scope_id and ad_id",
                            pack_version=self.pack.version)
            if self.pack.candidate(item["scope_id"], item["ad_id"]) is None:
                return self._unknown(t, "candidate", f"{item['scope_id']}|{item['ad_id']}")
            keys.append((item["scope_id"], item["ad_id"]))
        res = solve_alternative(canonical_problem(self.compiled, self.restrictions), exclude=tuple(sorted(keys)),
                                note=note or "counterfactual")
        base = self.pack.canonical
        data = _dump(res)
        data["canonical_expected_outcomes"] = base.expected_outcomes
        data["delta_expected_outcomes"] = res.expected_outcomes - base.expected_outcomes
        data["warning"] = "counterfactual only; it cannot be finalized"
        handles = {h for k in keys for h in k} | {a.scope_id for a in res.allocations} | {a.ad_id for a in res.allocations}
        return ok(t, data, handles, self.pack.version)

    def _t_estimate_experiment(self, **overrides) -> ToolResponse:
        t = "estimate_experiment"
        base = self.compiled.experiment_design
        fields = {**(base.model_dump() if base is not None else {}), **overrides}
        if "media_per_arm_usd" not in fields:
            return fail(t, ErrorCode.INVALID_ARGUMENT,
                        "no test design in the requirements; supply media_per_arm_usd", pack_version=self.pack.version)
        design = ExperimentDesign(**fields)
        avail = available_for_test(self.pack.budget_usd, self.pack.canonical.allocated_usd)
        est = estimate_experiment(design, avail)
        data = _dump(est)
        data["design"] = _dump(design)
        data["available_basis"] = "request budget minus the canonical allocation"
        return ok(t, data, set(), self.pack.version)

    # -- judgement tools ------------------------------------------------------------
    def submit_finding(self, f: SubmitFinding) -> ToolResponse:
        t = "submit_finding"
        v = self.pack.version
        if f.ad_id not in self.bundle.catalog.ad_ids:
            return self._unknown(t, "ad_id", f.ad_id)
        if f.scope_id is not None and f.scope_id not in self.bundle.catalog.scope_ids:
            return self._unknown(t, "scope_id", f.scope_id)
        if f.restriction_kind is RestrictionKind.EXCLUDE_AD_IN_SCOPE and f.scope_id is None:
            return fail(t, ErrorCode.INVALID_ARGUMENT, "exclude_ad_in_scope needs scope_id", pack_version=v)
        texts = self.sources.texts_for(f.source, f.source_id)
        if not texts:
            return fail(t, ErrorCode.FINDING_REJECTED, "source does not exist for this case", pack_version=v,
                        source=f.source, source_id=f.source_id)
        q = norm(f.quote)
        if not any(q in norm(x) for x in texts):
            return fail(t, ErrorCode.FINDING_REJECTED, "quote does not occur literally in the cited source",
                        pack_version=v)
        if not PROHIBITION.search(f.quote):
            return fail(t, ErrorCode.FINDING_REJECTED,
                        "the quote is not an explicit prohibition; findings may only remove an ad the text forbids "
                        "running. Limits, operators and evidence rules are already applied by the engine.",
                        pack_version=v)
        fid = hashlib.sha256(f"{f.restriction_kind.value}|{f.ad_id}|{f.scope_id}|{f.source}|{f.source_id}|{q}".encode()
                             ).hexdigest()[:12]
        if fid in self._finding_ids:  # idempotent: resubmitting changes nothing
            return ok(t, {"finding_id": fid, "accepted": True, "duplicate": True}, {f.ad_id}, v)
        r = AcceptedRestriction(finding_id=fid, restriction_kind=f.restriction_kind.value, ad_id=f.ad_id,
                                scope_id=f.scope_id if f.restriction_kind is RestrictionKind.EXCLUDE_AD_IN_SCOPE else None,
                                source=f.source, source_id=f.source_id, quote=f.quote)
        self._finding_ids[fid] = r
        self.restrictions.append(r)
        self.pack = build_pack(self.bundle, self.peers, self.compiled, version=v + 1, restrictions=self.restrictions)
        return ok(t, {"finding_id": fid, "accepted": True, "duplicate": False, "new_pack_version": self.pack.version,
                      "canonical_handle": self.pack.canonical.handle}, {f.ad_id}, self.pack.version)

    def finalize(self, f: Finalize) -> ToolResponse:
        t = "finalize"
        v = self.pack.version
        canon = self.pack.canonical
        if f.solver_result_handle != canon.handle:
            return fail(t, ErrorCode.PLAN_INVALID,
                        "handle is not the canonical solve of the current pack version (alternatives cannot be final)",
                        pack_version=v, canonical_handle=canon.handle)
        unknown = [h for h in f.cited_handles if h not in self.citable]
        if unknown:
            return fail(t, ErrorCode.UNKNOWN_ID, "cited handles outside the visible catalog", pack_version=v,
                        unknown=unknown)
        keys = {f"{c.scope_id}|{c.ad_id}": c for c in self.pack.candidates}
        absent = sorted(k for k in keys if k not in f.dispositions)
        if absent:
            return fail(t, ErrorCode.COVERAGE_INCOMPLETE, "every candidate needs a disposition", pack_version=v,
                        missing=absent)
        bad = {k: lab for k, lab in f.dispositions.items() if k not in keys or lab not in AGENT_LABELS}
        if bad:
            return fail(t, ErrorCode.INVALID_ARGUMENT, "dispositions must name pack candidates with a closed label",
                        pack_version=v, invalid=bad, labels=list(AGENT_LABELS))
        conflicts = [k for k, c in keys.items()
                     if (f.dispositions[k] == "fund") != (c.canonical_allocation_usd > 0)]
        if conflicts:
            return fail(t, ErrorCode.PLAN_INVALID, "dispositions contradict the canonical allocation", pack_version=v,
                        conflicts=sorted(conflicts))
        data = {"allocations": [_dump(a) for a in canon.allocations], "allocated_usd": canon.allocated_usd,
                "unallocated_usd": canon.unallocated_usd, "dispositions": f.dispositions,
                "pack_version": v, "canonical_handle": canon.handle}
        return ok(t, data, {h for h in f.cited_handles}, v)
