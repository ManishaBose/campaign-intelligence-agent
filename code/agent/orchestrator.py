"""The bounded decision agent (ARCHITECTURE 6.6-6.8, 8).

One case = one conversation with native tool calling. The agent contributes judgement only; every number in the plan
is assembled from the canonical solve. Anything that goes wrong degrades to the deterministic plan, never to a guess:

  complete  agent finalized, spec validated, all requested outputs present
  degraded  a limit/LLM error/spec failure/missing output forced a deterministic or partial result (still valid)
  failed    evidence could not be built or the plan cannot be validated -> conservative row (fund nothing)
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import config
from agent.llm_client import LLMClient, LLMError
from agent.state import AgentState
from agent.tool_registry import ToolRegistry
from data.database import Database
from data.repository import open_case
from engine.baseline import compile_without_spec
from models.actions import ComparisonNote, CreativeRec, Finalize
from models.evidence import RawEvidenceBundle
from models.pack import EvaluatedEvidencePack
from models.spec import RequestedOutput
from models.tool_results import ErrorCode, ToolResponse, fail
from output.assembler import PlanRow, assemble, conservative_row, num
from output.fallback import deterministic_finalize
from output.grounding import NumberLedger, drop_ungrounded_sentences
from output.validator import Validation, validate_row
from spec.compiler import CompiledCase, compile_spec
from tools.toolbox import CaseToolbox

SYSTEM_PROMPT = (Path(__file__).parent / "prompts" / "system.md").read_text(encoding="utf-8")
MAX_CORRECTIONS = 2
MAX_TOOL_MESSAGE_CHARS = 14000


@dataclass
class CaseResult:
    case_id: str
    status: str                      # complete | degraded | failed
    row: PlanRow
    reasons: list[str] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)
    steps: int = 0
    tool_calls: int = 0
    tokens: int = 0
    dropped_sentences: list[str] = field(default_factory=list)
    validation: Optional[Validation] = None

    @property
    def record(self) -> dict[str, str]:
        return self.row.to_record()


# -- case overview ---------------------------------------------------------------------------------------------
def build_overview(bundle: RawEvidenceBundle, pack: EvaluatedEvidencePack, compiled: CompiledCase) -> str:
    req = bundle.context.request
    brief = bundle.context.brief
    out = [f"# Case {req.case_id} (pack version {pack.version})", "", "## Question", req.question, "",
           f"## Brief: {brief.title}"]
    out += [f"### {s.heading}\n{s.body}" for s in brief.sections]
    out += ["", "## Request",
            f"budget ${num(pack.budget_usd)}; objective {pack.objective}; success event {req.success_event}; "
            f"secondary {req.secondary_metric} {req.secondary_operator.value if hasattr(req.secondary_operator, 'value') else req.secondary_operator} "
            f"{req.secondary_limit_pct}%; as_of {pack.as_of}; deadline {req.decision_deadline or 'none stated'}"]
    if pack.min_confirmed is not None:
        out.append(f"minimum confirmed outcomes required: {pack.min_confirmed}")
    out.append("")
    out.append("## Constraints evaluated\n" + json.dumps(list(pack.constraints), default=str))
    out.append("")
    out.append("## Candidates (key = scope_id|ad_id)")
    for c in pack.candidates:
        cons = "; ".join(f"{r.model_dump(mode='json', exclude_none=True)}" for r in c.constraints)
        out.append(
            f"- {c.scope_id}|{c.ad_id}: deliveries={list(c.delivery_ids)} disposition={c.disposition} fundable={c.fundable} reasons={list(c.reasons)} "
            f"spend=${num(c.spend_usd)} outcomes={c.outcomes} ({c.outcome_status}) "
            f"cost_per_outcome={num(c.cost_per_outcome_usd)} meets_limit={c.meets_limit} limit_id={c.limit_id} "
            f"ad_limit_usd={num(c.ad_limit_usd)} remaining_capacity={c.remaining_capacity} "
            f"scope_cap_usd={num(c.scope_cap_usd)} group_caps={list(c.group_caps)} "
            f"CANONICAL_ALLOCATION=${num(c.canonical_allocation_usd)} constraints=[{cons}]")
    out.append(f"\nCanonical plan: allocated ${num(pack.canonical.allocated_usd)}, unallocated "
               f"${num(pack.canonical.unallocated_usd)}; solver_result_handle={pack.canonical.handle}")
    if pack.notes or compiled.notes:
        out.append("Notes: " + " | ".join([*pack.notes, *compiled.notes]))
    if pack.comparisons:
        out.append("\n## Recorded comparisons")
        for r in pack.comparisons:
            out.append(f"- {r.analysis.comparison_id}: ads {list(r.ad_ids)} scopes {list(r.scope_ids)}")
    if pack.peers:
        out.append(f"\nPeers: {len(pack.peers)} benchmark records, {sum(p.comparable for p in pack.peers)} comparable "
                   "(use get_peer_benchmark).")
    if pack.reference is not None:
        out.append(f"\nReference delivery: {pack.reference.delivery_id} ({pack.reference.note})")
    if pack.segment_tables:
        out.append("\nVideo deliveries with segment data: " + ", ".join(t.delivery_id for t in pack.segment_tables))
    out.append("\n## Requested outputs\n" + (", ".join(o.value for o in compiled.requested_outputs) or "rollout_allocation"))
    if RequestedOutput.PROPOSE_TEST in compiled.requested_outputs and compiled.experiment_design is not None:
        out.append(f"Test design stated in requirements: {compiled.experiment_design}")
    return "\n".join(out)


# -- grounding helpers -----------------------------------------------------------------------------------------
def _texts(f: Finalize) -> list[str]:
    t = [f.rationale, f.test_recommendation or ""]
    for r in f.creative_recommendations:
        t += [r.element, r.proposed_change, r.reference or "", r.reason]
    for n in f.comparisons:
        t += [n.finding, n.decision_rule, *n.arms, *n.varied, *n.held_fixed]
    return [x for x in t if x]


def _scrub(f: Finalize, ledger: NumberLedger) -> tuple[Finalize, list[str]]:
    dropped: list[str] = []

    def fix(text: str) -> str:
        if not text:
            return text
        kept, gone = drop_ungrounded_sentences(text, ledger)
        dropped.extend(gone)
        return kept

    recs = tuple(r.model_copy(update={"element": fix(r.element), "proposed_change": fix(r.proposed_change),
                                      "reference": fix(r.reference) if r.reference else r.reference,
                                      "reason": fix(r.reason)}) for r in f.creative_recommendations)
    comps = tuple(n.model_copy(update={"finding": fix(n.finding), "decision_rule": fix(n.decision_rule)})
                  for n in f.comparisons)
    return f.model_copy(update={"rationale": fix(f.rationale), "creative_recommendations": recs,
                                "comparisons": comps}), dropped


# -- the agent -------------------------------------------------------------------------------------------------
class Agent:
    def __init__(self, llm: LLMClient, toolbox: CaseToolbox, bundle: RawEvidenceBundle, peers, compiled: CompiledCase,
                 model: Optional[str] = None):
        self.llm, self.toolbox, self.bundle, self.peers, self.compiled = llm, toolbox, bundle, peers, compiled
        self.model = model
        self.registry = ToolRegistry(toolbox)
        self.state = AgentState(case_id=bundle.context.case_id)
        self.final: Optional[Finalize] = None
        self.row: Optional[PlanRow] = None
        self.validation: Optional[Validation] = None
        self.dropped: list[str] = []
        self.stop_reason: Optional[str] = None

    def run(self) -> bool:
        """True when the agent produced an accepted finalize; otherwise `stop_reason` says why."""
        st = self.state
        overview = build_overview(self.bundle, self.toolbox.pack, self.compiled)
        st.ledger.add_text(overview)
        st.ledger.add_text(self.bundle.context.brief.raw_text)
        st.ledger.add_text(self.bundle.context.request.question)
        st.messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": overview}]
        st.log("start", overview_chars=len(overview))
        nudged = False
        while True:
            hit = st.exhausted()
            if hit:
                self.stop_reason = hit
                return False
            try:
                turn = self.llm.complete_tools(messages=st.messages, tools=self.registry.tools, model=self.model,
                                               case_id=st.case_id, purpose="agent_step")
            except LLMError as exc:
                self.stop_reason = f"llm_error: {str(exc)[:120]}"
                return False
            st.steps += 1
            st.tokens += turn.prompt_tokens + turn.completion_tokens
            st.messages.append(turn.assistant_message())
            st.log("model", content=turn.content[:500], calls=[(n, a[:300]) for _, n, a in turn.calls],
                   tokens=[turn.prompt_tokens, turn.completion_tokens], cache_hit=turn.cache_hit)
            if not turn.calls:
                if nudged:
                    self.stop_reason = "no_tool_call"
                    return False
                nudged = True
                st.messages.append({"role": "user", "content": "Reply with a tool call. Call `finalize` when ready."})
                continue
            for call_id, name, raw in turn.calls:
                st.tool_calls += 1
                resp = self._dispatch(name, raw)
                body = resp.model_dump_json(exclude_none=True)
                if len(body) > MAX_TOOL_MESSAGE_CHARS:
                    body = body[:MAX_TOOL_MESSAGE_CHARS] + '..."truncated"'
                st.messages.append({"role": "tool", "tool_call_id": call_id, "content": body})
                st.log("tool", name=name, ok=resp.ok, error=resp.error.code.value if resp.error else None,
                       detail=str(resp.error.details)[:600] if resp.error else None)
                if name == "finalize" and resp.ok:
                    return True

    def _dispatch(self, name: str, raw: str) -> ToolResponse:
        st, tb = self.state, self.toolbox
        if st.is_duplicate(name, raw, tb.pack.version):
            return fail(name, ErrorCode.DUPLICATE_CALL, "identical call already made; its earlier result is still valid",
                        pack_version=tb.pack.version)
        if name == "finalize":
            return self._finalize(raw)
        resp = self.registry.execute(name, raw)
        if resp.ok and resp.data is not None:
            st.ledger.add_obj(resp.data)
            if name == "submit_finding":
                st.findings.append(str(resp.data.get("finding_id")))
                st.ledger.add_text(build_overview(self.bundle, tb.pack, self.compiled))
        return resp

    def _finalize(self, raw: str) -> ToolResponse:
        st, tb = self.state, self.toolbox
        parsed = self.registry.parse_finalize(raw)
        if isinstance(parsed, ToolResponse):
            return parsed
        resp = tb.finalize(parsed)
        if not resp.ok:
            return resp
        problems: list[str] = []
        bad = st.ledger.ungrounded(_texts(parsed))
        if bad:
            problems.append(f"numbers not found in any tool result or the case overview: {bad}. "
                            "Remove them or obtain them from a tool.")
        row = assemble(tb.pack, self.bundle, self.compiled, parsed)
        val = validate_row(row, tb.pack, self.compiled, self.bundle, self.peers)
        problems += val.hard
        problems += [f"requested output has no content: {m}" for m in val.missing]
        if problems and st.correction_rounds < MAX_CORRECTIONS:
            st.correction_rounds += 1
            return fail("finalize", ErrorCode.PLAN_INVALID, "the plan was not accepted; fix and call finalize again",
                        pack_version=tb.pack.version, problems=problems[:10], round=st.correction_rounds)
        # corrections exhausted: scrub what can be scrubbed and accept the rest as degraded
        if bad:
            parsed, dropped = _scrub(parsed, st.ledger)
            self.dropped += dropped
            row = assemble(tb.pack, self.bundle, self.compiled, parsed)
            val = validate_row(row, tb.pack, self.compiled, self.bundle, self.peers)
        if val.hard:
            self.stop_reason = "plan_invalid_after_corrections: " + "; ".join(val.hard[:3])
            return fail("finalize", ErrorCode.PLAN_INVALID, "plan could not be repaired", pack_version=tb.pack.version)
        self.final, self.row, self.validation = parsed, row, val
        return resp


# -- one case end to end ---------------------------------------------------------------------------------------
def _deterministic(toolbox: CaseToolbox, bundle, peers, compiled) -> tuple[PlanRow, Validation]:
    row = assemble(toolbox.pack, bundle, compiled, deterministic_finalize(toolbox.pack))
    return row, validate_row(row, toolbox.pack, compiled, bundle, peers)


def run_case(req, interp, llm: Optional[LLMClient], use_agent: bool = True, model: Optional[str] = None) -> CaseResult:
    reasons: list[str] = []
    try:
        repo = open_case(Database(), req)
        bundle = repo.build_raw_bundle()
        peers = repo.peer_bundle()
        compiled = None
        if interp is not None:
            res = interp.interpret(bundle)
            if res.spec is not None and res.status != "failed":
                compiled = compile_spec(res.spec, bundle)
                if res.status != "ok" and res.status != "complete":
                    reasons.append(f"interpreter status {res.status}")
            else:
                reasons.append("requirement spec failed validation; request-level limit only")
        else:
            reasons.append("no interpreter")
        if compiled is None:
            compiled = compile_without_spec(bundle)
        spec_ok = not reasons
        toolbox = CaseToolbox(bundle, peers, compiled)
    except Exception as exc:  # evidence retrieval failure: fund nothing, say why
        return CaseResult(req.case_id, "failed", conservative_row(req.case_id, req.budget_usd, f"{type(exc).__name__}"),
                          reasons=[f"evidence_error: {type(exc).__name__}: {str(exc)[:200]}"])

    agent = None
    if use_agent and llm is not None:
        agent = Agent(llm, toolbox, bundle, peers, compiled, model)
        try:
            done = agent.run()
        except Exception as exc:  # a bug in the loop must not lose the case
            done, agent.stop_reason = False, f"agent_exception: {type(exc).__name__}: {str(exc)[:160]}"
        if done and agent.row is not None:
            status = "complete" if spec_ok and not agent.validation.missing and not agent.dropped else "degraded"
            if agent.validation.missing:
                reasons.append(f"missing requested output: {agent.validation.missing}")
            if agent.dropped:
                reasons.append(f"{len(agent.dropped)} ungrounded sentence(s) removed")
            return CaseResult(req.case_id, status, agent.row, reasons, agent.state.trace, agent.state.steps,
                              agent.state.tool_calls, agent.state.tokens, agent.dropped, agent.validation)
        reasons.append(f"agent stopped: {agent.stop_reason}")
    else:
        reasons.append("agent disabled")

    row, val = _deterministic(toolbox, bundle, peers, compiled)
    st = agent.state if agent else None
    if val.hard:
        reasons.append("deterministic plan failed validation: " + "; ".join(val.hard[:3]))
        return CaseResult(req.case_id, "failed", conservative_row(req.case_id, req.budget_usd, "Plan failed validation."),
                          reasons, st.trace if st else [], validation=val)
    return CaseResult(req.case_id, "degraded", row, reasons, st.trace if st else [], st.steps if st else 0,
                      st.tool_calls if st else 0, st.tokens if st else 0, [], val)
