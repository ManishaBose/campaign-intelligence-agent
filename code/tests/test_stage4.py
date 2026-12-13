"""Stage 4: pack, peers, tool contracts, finding loop, finalize coverage."""
from __future__ import annotations

import pytest

from engine.baseline import compile_without_spec, structural_check
from engine.pack import build_pack
from models.actions import Finalize, RestrictionKind, SubmitFinding
from models.evidence import PeerEvidence
from models.tool_results import ErrorCode
from tests import factories as f
from tools.toolbox import TOOL_SIGNATURES, CaseToolbox


def _bundle():
    # ad_1 return 5% (passes), ad_2 return 20% (fails), ad_3 passes with a worse cost
    scopes = [f.scope("s1", cap=None)]
    ads = [f.ad("ad_1"), f.ad("ad_2"), f.ad("ad_3")]
    ds = [f.delivery("d1", ad_id="ad_1", spend=100), f.delivery("d2", ad_id="ad_2", spend=100),
          f.delivery("d3", ad_id="ad_3", spend=100)]
    outs = [f.outcome("o1", "d1", 20), f.outcome("o2", "d2", 50), f.outcome("o3", "d3", 10)]
    secs = [f.secondary("r1", "d1", 1, 20), f.secondary("r2", "d2", 10, 50), f.secondary("r3", "d3", 0, 10)]
    req = f.request(question="Do not use Ad Three in this market. Maximize efficiency.")
    return f.bundle(req=req, scopes=scopes, ads=ads, deliveries=ds, outcomes=outs, secondaries=secs)


def _box():
    b = _bundle()
    return CaseToolbox(b, PeerEvidence(), compile_without_spec(b))


def test_pack_dispositions_and_baseline_valid():
    box = _box()
    p = box.pack
    assert p.candidate("s1", "ad_2").disposition == "secondary_fails"
    assert p.candidate("s1", "ad_1").fundable
    assert sum(a.allocation_usd for a in p.canonical.allocations) <= p.budget_usd
    assert structural_check(p, compile_without_spec(_bundle())) == []
    assert p.candidate("s1", "ad_1").cost_per_outcome_usd == 5.0


def test_every_handle_resolves_in_catalog():
    box = _box()
    assert box.pack.handles() <= box.bundle.catalog.all_ids()


def test_unknown_id_is_typed_error():
    r = _box().call("get_candidate", {"scope_id": "s1", "ad_id": "nope"})
    assert not r.ok and r.error.code is ErrorCode.UNKNOWN_ID


def test_signature_rejects_case_bound_arguments():
    r = _box().call("get_candidate", {"scope_id": "s1", "ad_id": "ad_1", "as_of": "2026-01-01"})
    assert r.error.code is ErrorCode.INVALID_ARGUMENT and r.error.details["unexpected"] == ["as_of"]
    assert not any(a in ("as_of", "case_id", "budget_usd") for req, opt in TOOL_SIGNATURES.values() for a in req + opt)


def test_calls_are_idempotent():
    box = _box()
    a = box.call("get_candidate", {"scope_id": "s1", "ad_id": "ad_1"})
    b = box.call("get_candidate", {"scope_id": "s1", "ad_id": "ad_1"})
    assert a == b
    s1 = box.call("solve_scenario", {"exclude": [{"scope_id": "s1", "ad_id": "ad_1"}]})
    s2 = box.call("solve_scenario", {"exclude": [{"scope_id": "s1", "ad_id": "ad_1"}]})
    assert s1 == s2


def test_solve_scenario_is_never_finalizable():
    box = _box()
    alt = box.call("solve_scenario", {"exclude": [{"scope_id": "s1", "ad_id": "ad_1"}]})
    assert alt.ok and alt.data["canonical"] is False
    labels = {f"{c.scope_id}|{c.ad_id}": "do_not_fund" for c in box.pack.candidates}
    r = box.finalize(Finalize(solver_result_handle=alt.data["handle"], dispositions=labels))
    assert r.error.code is ErrorCode.PLAN_INVALID


def _labels(box):
    return {f"{c.scope_id}|{c.ad_id}": ("fund" if c.canonical_allocation_usd > 0 else "do_not_fund")
            for c in box.pack.candidates}


def test_finalize_requires_every_candidate_disposition():
    box = _box()
    labels = _labels(box)
    labels.pop("s1|ad_3")
    r = box.finalize(Finalize(solver_result_handle=box.pack.canonical.handle, dispositions=labels))
    assert r.error.code is ErrorCode.COVERAGE_INCOMPLETE and r.error.details["missing"] == ["s1|ad_3"]


def test_finalize_ok_and_contradiction_refused():
    box = _box()
    good = box.finalize(Finalize(solver_result_handle=box.pack.canonical.handle, dispositions=_labels(box)))
    assert good.ok and good.data["allocated_usd"] == box.pack.canonical.allocated_usd
    wrong = {**_labels(box), "s1|ad_2": "fund"}
    r = box.finalize(Finalize(solver_result_handle=box.pack.canonical.handle, dispositions=wrong))
    assert r.error.code is ErrorCode.PLAN_INVALID


def test_finding_with_literal_quote_reversions_pack():
    box = _box()
    before = box.pack.canonical.handle
    fd = SubmitFinding(restriction_kind=RestrictionKind.EXCLUDE_AD, ad_id="ad_1", source="question",
                       source_id="", quote="Do not use Ad Three in this market")
    r = box.submit_finding(fd)
    assert r.ok and r.data["new_pack_version"] == 2
    assert box.pack.candidate("s1", "ad_1").disposition == "finding_restricted"
    assert box.pack.canonical.handle != before and box.pack.canonical.canonical
    assert box.submit_finding(fd).data["duplicate"] is True and box.pack.version == 2
    stale = box.finalize(Finalize(solver_result_handle=before, dispositions=_labels(box)))
    assert stale.error.code is ErrorCode.PLAN_INVALID


def test_finding_with_invented_quote_rejected():
    box = _box()
    r = box.submit_finding(SubmitFinding(restriction_kind=RestrictionKind.EXCLUDE_AD, ad_id="ad_1",
                                         source="question", quote="Ad One is banned by legal"))
    assert r.error.code is ErrorCode.FINDING_REJECTED and box.pack.version == 1


def test_experiment_uses_unallocated_budget_and_needs_design():
    box = _box()
    r = box.call("estimate_experiment", {"media_per_arm_usd": 25, "setup_fee_usd": 10})
    assert r.ok and r.data["estimated_cost_usd"] == 60.0
    assert r.data["available_for_test_usd"] == round(box.pack.budget_usd - box.pack.canonical.allocated_usd, 2)
    assert box.call("estimate_experiment", {}).error.code is ErrorCode.INVALID_ARGUMENT


def test_unknown_tool_and_creative_facts():
    box = _box()
    assert box.call("launch_campaign").error.code is ErrorCode.UNKNOWN_TOOL
    c = box.call("get_creative_facts", {"ad_id": "ad_1"})
    assert c.ok and c.data["caption_status"] == "no_media" and c.data["assets"] == []


def test_pack_version_changes_only_via_build_pack_args():
    b = _bundle()
    c = compile_without_spec(b)
    assert build_pack(b, PeerEvidence(), c) == build_pack(b, PeerEvidence(), c)
