"""Stage 6: agent loop with a scripted model (no network), assembler, validator, grounding."""
from __future__ import annotations

import json

import pytest

import config
from agent.llm_client import ToolTurn
from agent.orchestrator import run_case
from data.database import Database
from data.repository import open_case
from data.request_loader import load_requests
from engine.baseline import compile_without_spec
from output.assembler import assemble, conservative_row, num
from output.fallback import deterministic_finalize
from output.grounding import NumberLedger, drop_ungrounded_sentences
from output.validator import validate_row
from tools.toolbox import CaseToolbox


class ScriptedLLM:
    """Replays prepared turns; a callable turn receives the messages so far (to read the real canonical handle)."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.seen = []

    def complete_tools(self, *, messages, tools, **kw):
        self.seen.append(list(messages))
        t = self.turns.pop(0) if self.turns else ToolTurn("", [], "stop", 0, 0, False)
        return t(messages) if callable(t) else t


def call(name, args, cid="c1"):
    return ToolTurn("", [(cid, name, json.dumps(args))], "tool_calls", 10, 5, False)


@pytest.fixture(scope="module")
def case():
    req = load_requests(config.SAMPLE_REQUESTS_CSV)[0]
    repo = open_case(Database(), req)
    bundle = repo.build_raw_bundle()
    peers = repo.peer_bundle()
    compiled = compile_without_spec(bundle)
    return req, bundle, peers, compiled


def final_args(tb, rationale="Funds the canonical placements.", **extra):
    f = deterministic_finalize(tb.pack)
    return {"solver_result_handle": f.solver_result_handle, "dispositions": f.dispositions, "rationale": rationale,
            **extra}


def test_happy_path_matches_canonical(case):
    req, bundle, peers, compiled = case
    tb = CaseToolbox(bundle, peers, compiled)
    llm = ScriptedLLM([call("finalize", final_args(tb))])
    res = run_case(req, None, llm)  # no interpreter -> spec-less, so degraded by design
    assert res.status == "degraded" and res.validation is not None and not res.validation.hard
    assert res.steps == 1 and res.row.allocations == [
        {"ad_variant_id": a.ad_id, "scope": {"scope_id": a.scope_id}, "allocation_usd": num(a.allocation_usd)}
        for a in tb.pack.canonical.allocations]


def test_duplicate_read_call_is_refused(case):
    req, *_ = case
    cand = None
    llm = ScriptedLLM([call("get_peer_benchmark", {}, "a"), call("get_peer_benchmark", {}, "b")])
    res = run_case(req, None, llm)
    tool_msgs = [m for m in llm.seen[-1] if m["role"] == "tool"]
    assert json.loads(tool_msgs[0]["content"])["ok"] is True
    assert json.loads(tool_msgs[1]["content"])["error"]["code"] == "duplicate_call"
    assert res.status == "degraded"  # script ran dry -> deterministic fallback, still a valid plan
    assert not res.validation.hard


def test_step_limit_falls_back_to_valid_plan(case):
    req, *_ = case
    llm = ScriptedLLM([call("get_peer_benchmark", {"ad_id": "nope"}, str(i)) for i in range(30)])
    res = run_case(req, None, llm)
    assert res.status == "degraded" and any("max_steps" in r or "max_tool_calls" in r for r in res.reasons)
    assert not res.validation.hard


def test_coverage_error_is_fed_back_then_accepted(case):
    req, bundle, peers, compiled = case
    tb = CaseToolbox(bundle, peers, compiled)
    good = final_args(tb)
    partial = {**good, "dispositions": dict(list(good["dispositions"].items())[:1])}
    if len(good["dispositions"]) < 2:
        pytest.skip("case has a single candidate")
    llm = ScriptedLLM([call("finalize", partial, "p"), call("finalize", good, "q")])
    res = run_case(req, None, llm)
    first = json.loads([m for m in llm.seen[1] if m["role"] == "tool"][0]["content"])
    assert first["error"]["code"] == "coverage_incomplete" and res.steps == 2 and not res.validation.hard


def test_ungrounded_number_gets_corrected_or_scrubbed(case):
    req, bundle, peers, compiled = case
    tb = CaseToolbox(bundle, peers, compiled)
    bad = final_args(tb, "Everything is fine. The expected lift is 4137.77 percent.")
    llm = ScriptedLLM([call("finalize", bad, str(i)) for i in range(4)])
    res = run_case(req, None, llm)
    assert "4137.77" not in res.row.rationale and "Everything is fine." in res.row.rationale
    assert res.dropped_sentences and res.status == "degraded"


def test_bad_json_arguments_are_typed_errors(case):
    req, *_ = case
    llm = ScriptedLLM([ToolTurn("", [("x", "finalize", "{not json")], "tool_calls", 1, 1, False)])
    run_case(req, None, llm)
    body = json.loads([m for m in llm.seen[1] if m["role"] == "tool"][0]["content"])
    assert body["ok"] is False and body["error"]["code"] == "invalid_argument"


def test_validator_catches_tampering(case):
    _, bundle, peers, compiled = case
    tb = CaseToolbox(bundle, peers, compiled)
    row = assemble(tb.pack, bundle, compiled, deterministic_finalize(tb.pack))
    assert validate_row(row, tb.pack, compiled, bundle, peers).ok
    row.unallocated_budget_usd += 1
    assert any("budget" in h for h in validate_row(row, tb.pack, compiled, bundle, peers).hard)
    row.unallocated_budget_usd -= 1
    row.evidence_refs.append({"source_id": "ghost_1", "detail": "x"})
    assert any("ghost_1" in h for h in validate_row(row, tb.pack, compiled, bundle, peers).hard)


def test_conservative_row_funds_nothing():
    row = conservative_row("case_x", 120.0, "no data")
    rec = row.to_record()
    assert rec["allocations_json"] == "[]" and rec["unallocated_budget_usd"] == "120"


def test_number_formatting():
    assert num(65.0) == 65 and num(2.345) == 2.35 and num(None) is None


def test_grounding_percent_fraction_and_scrub():
    led = NumberLedger()
    led.add_obj({"rate": 0.08, "spend": 106.0})
    assert not led.ungrounded(["The rate is 8% on $106."])
    kept, dropped = drop_ungrounded_sentences("Spend was $106. Lift reached 55%.", led)
    assert kept == "Spend was $106." and dropped == ["Lift reached 55%."]
