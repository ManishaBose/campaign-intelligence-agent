import json
from types import SimpleNamespace

import pytest

from agent.cache import DiskCache
from agent.llm_client import LLMClient, LLMInfrastructureError
from agent.usage import UsageTracker
from engine import stress
from models.spec import RequirementSpec
from spec.compiler import compile_spec
from spec.interpreter import Interpreter
from spec.sources import SourceTexts, split_sentences
from spec.validator import validate_spec
from tests import factories as f

QUESTION = ("Plan the budget. Require at least 15 confirmed outcomes before funding an unproven option. "
            "The shared cap covers ad_1 and ad_2 together. The shared cap published and effective on 2026-05-01 was $90. "
            "Boston is closed for this buy.")


def make_bundle(question=QUESTION):
    req = f.request(question=question, budget_usd=180.0)
    return f.bundle(
        req=req, scopes=[f.scope("s1"), f.scope("s2")], ads=[f.ad("ad_1"), f.ad("ad_2")],
        deliveries=[f.delivery("d1", "s1", "ad_1", 100), f.delivery("d2", "s2", "ad_2", 100)],
        outcomes=[f.outcome("o1", "d1", 20), f.outcome("o2", "d2", 20)],
        secondaries=[f.secondary("x1", "d1", 4, 100), f.secondary("x2", "d2", 4, 100)],
    )


def ev(source_id, quote, source="question"):
    return {"source": source, "source_id": source_id, "quote": quote}


def params(**kw):
    base = dict(n=None, delivery_id=None, ad_ids=[], scope_ids=[], markets=[], cap_versions=[], ad_values=[], metric=None,
                operator=None, limit_pct=None, at_most_one=None, indivisible=None, leave_unallocated_if_nonpositive=None,
                stress_mode=None, stress_k=None, condition=None, arms=None, media_per_arm_usd=None, setup_fee_usd=None,
                other_fees_usd=None, delivery_days=None, review_days=None, start_date=None, test_deadline=None,
                required_per_arm=None, summary=None)
    base.update(kw)
    return base


def good_spec():
    s = split_sentences(QUESTION)
    return {
        "rules": [
            {"rule_id": "r1", "kind": "min_confirmed_outcomes", "params": params(n=15),
             "evidence": [ev("question", "Require at least 15 confirmed outcomes")]},
            {"rule_id": "r2", "kind": "group_cap", "params": params(
                ad_ids=["ad_1", "ad_2"], cap_versions=[{"effective_on": "2026-05-01", "amount_usd": 90.0}]),
             "evidence": [ev("question", "The shared cap covers ad_1 and ad_2 together."),
                          ev("question", "effective on 2026-05-01 was $90")]},
            {"rule_id": "r3", "kind": "exclude_candidates", "params": params(markets=["Boston"]),
             "evidence": [ev("question", "Boston is closed for this buy")]},
        ],
        "sentence_map": [
            {"index": 0, "role": "ask", "rule_ids": []}, {"index": 1, "role": "rule", "rule_ids": ["r1"]},
            {"index": 2, "role": "rule", "rule_ids": ["r2"]}, {"index": 3, "role": "rule", "rule_ids": ["r2"]},
            {"index": 4, "role": "rule", "rule_ids": ["r3"]},
        ],
        "requested_outputs": ["rollout_allocation"], "unresolved": [],
    } if len(s) == 5 else None


def validate(d):
    b = make_bundle()
    return validate_spec(RequirementSpec.model_validate(d), SourceTexts.from_bundle(b), b.catalog)


def test_sentence_split_matches_fixture():
    assert len(split_sentences(QUESTION)) == 5


def test_valid_spec_passes():
    assert validate(good_spec()).ok


def test_quote_must_occur_in_source():
    d = good_spec()
    d["rules"][0]["evidence"][0]["quote"] = "Require at least 30 confirmed outcomes"
    codes = {e.code for e in validate(d).errors}
    assert "quote_not_in_source" in codes


def test_unmapped_sentence_and_hallucinated_id_and_number():
    d = good_spec()
    d["sentence_map"].pop()
    d["rules"][1]["params"]["ad_ids"] = ["ad_1", "ad_99"]
    d["rules"][0]["params"]["n"] = 12
    codes = {e.code for e in validate(d).errors}
    assert {"unmapped_sentence", "unknown_id", "param_not_in_evidence", "id_not_grounded"} <= codes


def test_essential_cue_sentence_must_map_to_a_rule():
    d = good_spec()
    d["rules"] = [r for r in d["rules"] if r["rule_id"] != "r1"]
    d["sentence_map"][1] = {"index": 1, "role": "informational", "rule_ids": []}
    assert any(e.code == "cue_sentence_unmapped" for e in validate(d).errors)


def test_request_level_secondary_is_not_a_rule():
    d = good_spec()
    d["rules"].append({"rule_id": "r9", "kind": "secondary_constraint",
                       "params": params(metric=f.METRIC, operator="<=", limit_pct=8.0),
                       "evidence": [ev("question", "Plan the budget")]})
    d["sentence_map"][0] = {"index": 0, "role": "rule", "rule_ids": ["r9"]}
    assert any(e.code == "restates_request_field" for e in validate(d).errors)


def test_compiler_applies_cap_version_gate_and_market_exclusion():
    b = make_bundle()
    b = b.model_copy(update={"scopes": (f.scope("s1").model_copy(update={"region": "Boston"}), f.scope("s2"))})
    out = compile_spec(RequirementSpec.model_validate(good_spec()), b)
    assert out.min_confirmed == 15
    assert out.excluded_keys == {("s1", "ad_1")}
    assert [e.key for e in out.evaluations if e.fundable and e.key not in out.excluded_keys] == [("s2", "ad_2")]
    assert [(c.scope_id, c.ad_id) for c in out.problem.candidates] == [("s2", "ad_2")]
    assert [(g.keys, g.cap_usd) for g in out.problem.group_caps] == [((("s2", "ad_2"),), 90.0)]
    from engine.allocation import solve, verify_allocation
    res = solve(out.problem)
    assert res.allocated_usd == 90.0 and verify_allocation(out.problem, list(res.allocations)) == []


def test_stress_arithmetic_fixed_cohort():
    assert stress.rate_with_additional(0, 100, 2) == 2.0
    assert stress.max_additional_failures(0, 100, 2.0) == 2
    assert stress.max_additional_failures(3, 100, 2.0) is None
    assert stress.unresolved_bounds(0, 100, 2) == (0.0, 2.0)
    r = stress.stress(7, 100, "<=", 8.0, 1)
    assert r.stressed_rate_pct == 8.0 and r.stressed_meets_limit is True and r.max_additional_failures == 1


# --- LLM client and interpreter with a scripted transport ---------------------------------------------------------

class Boom(Exception):
    status_code = 429


def reply(payload):
    msg = SimpleNamespace(content=json.dumps(payload), refusal=None)
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, prompt_tokens_details=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")], usage=usage)


class Scripted:
    def __init__(self, *items):
        self.items, self.calls = list(items), []

    def __call__(self, **kw):
        self.calls.append(kw)
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return reply(item)


def client(transport, tmp_path):
    return LLMClient(UsageTracker(run_id="t", path=tmp_path / "u.jsonl") if False else UsageTracker(run_id="t"),
                     transport=transport, cache=DiskCache(tmp_path, "llm"), sleep=lambda s: None)


def test_client_retries_then_caches(tmp_path):
    t = Scripted(Boom(), {"ok": 1})
    c = client(t, tmp_path)
    kw = dict(messages=[{"role": "user", "content": "x"}], schema_name="S", schema={"type": "object"})
    assert c.complete_json(**kw).parsed == {"ok": 1}
    assert len(t.calls) == 2
    assert c.complete_json(**kw).cache_hit and len(t.calls) == 2


def test_client_gives_up_after_max_retries(tmp_path):
    c = client(Scripted(*[Boom() for _ in range(10)]), tmp_path)
    with pytest.raises(LLMInfrastructureError):
        c.complete_json(messages=[{"role": "user", "content": "y"}], schema_name="S", schema={"type": "object"})


def test_interpreter_correction_round_then_agreement(tmp_path):
    bad = good_spec()
    bad["rules"][0]["evidence"][0]["quote"] = "Require at least 15 confirmed outcomes before booking"  # not in source
    t = Scripted(bad, good_spec(), good_spec())  # primary invalid -> corrected; second parse valid
    res = Interpreter(client(t, tmp_path)).interpret(make_bundle())
    assert res.status == "complete" and res.corrections_used == 1 and res.spec is not None
    assert "quote_not_in_source" in json.dumps(t.calls[1]["messages"])  # validator feedback reached the model


def test_interpreter_fails_closed_on_unfixable_cue_miss(tmp_path):
    bad = good_spec()
    bad["rules"] = bad["rules"][1:]
    bad["sentence_map"][1] = {"index": 1, "role": "informational", "rule_ids": []}
    bad["sentence_map"][2]["rule_ids"] = ["r2"]
    res = Interpreter(client(Scripted(bad, bad), tmp_path)).interpret(make_bundle())
    assert res.status == "failed" and res.spec is None


def test_interpreter_drops_ungrounded_rule_then_arbitrates_against_second_parse(tmp_path):
    bad = good_spec()
    bad["rules"][2]["evidence"][0]["quote"] = "Seattle is closed"
    t = Scripted(bad, bad, good_spec(), good_spec())  # primary, correction, second opinion, third vote (agrees with the second)
    res = Interpreter(client(t, tmp_path)).interpret(make_bundle())
    assert res.status == "degraded" and res.spec is not None
    assert [r.rule_id for r in res.spec.rules] == ["r1", "r2", "xB0"]
    assert res.disagreements and res.report.ok

def test_template_classifier_caches_by_normalized_template(tmp_path):
    from spec.templates_cache import TemplateClassifier
    t = Scripted({"category": "indivisible_block"})
    c = client(t, tmp_path)
    tc = TemplateClassifier(c, DiskCache(tmp_path, "tmpl"))
    a = tc.classify_limit("Signed block of $40 for ad_1 in scope_2.")
    b = tc.classify_limit("Signed block of $55 for ad_9 in scope_7.")
    assert a == b == "indivisible_block"
    assert len(t.calls) == 1 and tc.hit_rate == 0.5
