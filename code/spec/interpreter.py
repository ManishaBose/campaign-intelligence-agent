"""LLM requirement interpreter: question + brief + constraint texts + ID catalog -> validated RequirementSpec.

Flow: parse (reasoning model) -> validate -> at most one correction round -> second independent parse (cheap model)
-> compare essential-rule fingerprints -> arbitrate disagreements -> re-validate. Any unrecoverable failure fails
closed: no spec is returned and the caller must not fund on an un-interpreted question.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Literal, Optional

from pydantic import ValidationError

import config
from agent.llm_client import LLMClient, LLMError, strict_schema
from models.evidence import RawEvidenceBundle
from models.request import Frozen
from models.spec import ESSENTIAL_KINDS, RequirementSpec, Rule, RuleKind, SentenceRole
from spec import prompts
from spec.sources import SourceTexts, norm
from spec.validator import ValidationReport, validate_spec

Status = Literal["complete", "degraded", "failed"]
# Essential kinds plus the other kinds that change the plan; all are majority-voted across independent parses.
VOTED_KINDS = ESSENTIAL_KINDS | {RuleKind.REFERENCE_DELIVERY, RuleKind.STRESS_TEST, RuleKind.TEST_DESIGN,
                                 RuleKind.CONDITIONAL_TEST}
# A different model family member parses independently; gpt-4.1-mini produced invalid specs on ~60% of probe cases.
SECOND_OPINION_MODEL = "gpt-4o"
# The prompt differs so the third parse is a fresh sample rather than a cache replay of the first.
THIRD_PARSE_SUFFIX = "\n\nThis is an independent re-parse; decide each rule from the text alone."


class _Decision(Frozen):
    rule_id: str
    keep: bool


class _Arbitration(Frozen):
    decisions: list[_Decision]


@dataclass
class InterpretResult:
    status: Status
    spec: Optional[RequirementSpec]
    report: Optional[ValidationReport]
    notes: list[str] = field(default_factory=list)
    corrections_used: int = 0
    disagreements: list[str] = field(default_factory=list)
    parses: int = 0


def build_payload(bundle: RawEvidenceBundle, src: SourceTexts) -> str:
    ctx = bundle.context
    r = ctx.request
    lines = [
        f"CASE {r.case_id}  as_of={r.as_of}",
        f"Known structured fields (context only; NOT a citable source and never a rule): objective={r.objective}, "
        f"success_event={r.success_event}, budget_usd={r.budget_usd}, "
        f"request-level secondary check={r.secondary_metric} {r.secondary_operator} {r.secondary_limit_pct}",
        "",
        "QUESTION SENTENCES (source=question, source_id=question):",
        *[f"[{i}] {s}" for i, s in enumerate(src.sentences)],
        "",
        "BRIEF SECTIONS (source=brief, source_id=heading):",
        *[f"## {h}\n{b}" for h, b in src.brief_sections.items()],
        "",
        "LIMIT REASONS (source=limit_reason, source_id=limit_id); each applies to ad_id/scope_id shown:",
    ]
    seen: set[str] = set()
    for l in bundle.limits:
        if l.reason in seen:  # identical reason text adds nothing but tokens
            continue
        seen.add(l.reason)
        lines.append(f"{l.limit_id} (ad={l.ad_id}, scope={l.scope_id}, effective_on={l.effective_on}): {l.reason}")
    lines += ["", "MEASUREMENT DEFINITIONS (source=measurement_def, source_id=report_id):"]
    seen = set()
    for rid, text in src.measurement_defs.items():
        if text not in seen:
            seen.add(text)
            lines.append(f"{rid}: {text}")
    lines += ["", "ASSIGNMENT TEXTS (source=assignment_method, source_id=comparison_id):"]
    for cid, texts in src.assignment_texts.items():
        lines.append(f"{cid}: {texts[0]} | changed: {texts[1]} | held fixed: {texts[2]}")
    cat = bundle.catalog
    lines += [
        "",
        f"ad_ids: {sorted(cat.ad_ids)}",
        f"scope_ids: {sorted(cat.scope_ids)}",
        f"metric names: {list(src.metric_names)}",
        f"delivery_ids (visible): {sorted(cat.delivery_ids)}",
    ]
    return "\n".join(lines)


def _atoms(rule: Rule) -> list[str]:
    """Order-insensitive comparison atoms; a contribution rule listing two ads equals two single-ad rules."""
    p = rule.params.model_dump(mode="json", exclude={"summary"})
    if rule.kind.value == "contribution_terms":
        atoms = [f"contribution_terms:{v['ad_id']}={v['amount_usd']:g}" for v in p["ad_values"]]
        return atoms or ["contribution_terms:limit:" + ",".join(sorted(e.source_id for e in rule.evidence if e.source == "limit_reason"))]
    for k, v in list(p.items()):
        if v in (None, [], ""):
            del p[k]
        elif isinstance(v, list) and v and isinstance(v[0], str):
            p[k] = sorted(v)
    return [f"{rule.kind.value}:{json.dumps(p, sort_keys=True)}"]


def essential_fingerprints(spec: RequirementSpec) -> dict[str, Rule]:
    return {a: r for r in spec.rules if r.kind in VOTED_KINDS for a in _atoms(r)}


class Interpreter:
    def __init__(self, client: LLMClient, *, primary_model: Optional[str] = None, secondary_model: Optional[str] = None,
                 self_consistency: bool = True):
        self.client = client
        self.primary = primary_model or config.SETTINGS.models.reasoning_model
        self.secondary = secondary_model or SECOND_OPINION_MODEL
        self.self_consistency = self_consistency
        self._schema = strict_schema(RequirementSpec)
        self._arb_schema = strict_schema(_Arbitration)

    def _parse(self, messages: list[dict], model: str, case_id: str, purpose: str) -> tuple[Optional[RequirementSpec], str, str]:
        res = self.client.complete_json(messages=messages, schema_name="RequirementSpec", schema=self._schema,
                                        model=model, case_id=case_id, purpose=purpose, max_tokens=6000)
        try:
            return RequirementSpec.model_validate(res.parsed), res.text, ""
        except ValidationError as exc:
            return None, res.text, str(exc)[:400]

    def _validated_parse(self, bundle, src, model, purpose, allow_correction=True, variant=""):
        cid = bundle.context.request.case_id
        messages = [{"role": "system", "content": prompts.SYSTEM + variant},
                    {"role": "user", "content": prompts.user_prompt(build_payload(bundle, src))}]
        spec, text, schema_err = self._parse(messages, model, cid, purpose)
        corrections = 0
        report = ValidationReport() if spec else None
        for _ in range(2):
            if spec is not None:
                report = validate_spec(spec, src, bundle.catalog)
                if report.ok:
                    return spec, report, corrections
                feedback = report.feedback()
            else:
                feedback = f"- [schema] output did not match the schema: {schema_err}"
            if corrections >= 1 or not allow_correction:
                return self._salvage(spec, report, src, bundle), report, corrections
            corrections += 1
            messages = messages + [{"role": "assistant", "content": text},
                                   {"role": "user", "content": prompts.correction_prompt(feedback)}]
            spec, text, schema_err = self._parse(messages, model, cid, purpose + "_correction")
        return self._salvage(spec, report, src, bundle), report, corrections

    @staticmethod
    def _salvage(spec: Optional[RequirementSpec], report: Optional[ValidationReport], src: SourceTexts, bundle):
        """Last resort after the correction round: drop only rules that individually fail validation.

        Safe because a dropped rule can only make the plan less restrictive for a rule that had no verifiable
        grounding, and every sentence-level check (coverage, essential cues) must still pass on the remainder.
        """
        if spec is None or report is None:
            return None
        bad = {i.rule_id for i in report.errors if i.rule_id}
        if not bad or any(i.rule_id is None for i in report.errors):
            return None
        keep = [r for r in spec.rules if r.rule_id not in bad]
        sm = [SentenceRole(index=s.index, role=s.role, rule_ids=[i for i in s.rule_ids if i not in bad]) for s in spec.sentence_map]
        sm = [SentenceRole(index=s.index, role="informational" if s.role == "rule" and not s.rule_ids else s.role, rule_ids=s.rule_ids)
              for s in sm]
        out = spec.model_copy(update={"rules": keep, "sentence_map": sm,
                                      "unresolved": spec.unresolved + [f"dropped ungrounded rule {r}" for r in sorted(bad)]})
        return out if validate_spec(out, src, bundle.catalog).ok else None

    def interpret(self, bundle: RawEvidenceBundle) -> InterpretResult:
        src = SourceTexts.from_bundle(bundle)
        cid = bundle.context.request.case_id
        try:
            spec, report, corrections = self._validated_parse(bundle, src, self.primary, "interpret")
        except LLMError as exc:
            return InterpretResult("failed", None, None, [f"interpreter call failed: {exc}"])
        result = InterpretResult("complete", spec, report, corrections_used=corrections, parses=1 + corrections)
        if spec is None:
            result.status = "failed"
            result.notes.append("primary parse invalid after one correction round")
            return result
        if any(u.startswith("dropped ungrounded rule") for u in spec.unresolved):
            result.status = "degraded"
            result.notes.append("ungrounded rules were dropped after the correction round")
        if not self.self_consistency:
            return result

        try:
            spec2, rep2, c2 = self._validated_parse(bundle, src, self.secondary, "interpret_check")
        except LLMError as exc:
            result.status = "degraded"
            result.notes.append(f"self-consistency parse unavailable: {exc}")
            return result
        result.parses += 1 + c2
        if spec2 is None:
            result.status = "degraded"
            result.notes.append("second parse invalid; essential rules not cross-checked: "
                                + (rep2.feedback()[:300] if rep2 else "schema error"))
            return result

        a, b = essential_fingerprints(spec), essential_fingerprints(spec2)
        only_a, only_b = sorted(set(a) - set(b)), sorted(set(b) - set(a))
        if not only_a and not only_b:
            return result
        result.disagreements = [f"primary-only {k}" for k in only_a] + [f"check-only {k}" for k in only_b]
        uniq = lambda rules: list({id(r): r for r in rules}.values())  # noqa: E731 - one rule may own several atoms
        rules_a, rules_b = uniq(a[k] for k in only_a), uniq(b[k] for k in only_b)
        votes = self._third_vote(bundle, src, result, rules_a, rules_b)
        return self._arbitrate(bundle, src, result, spec, rules_a, rules_b, votes)

    def _third_vote(self, bundle, src, result: InterpretResult, rules_a, rules_b) -> Optional[dict[str, bool]]:
        """Majority of three: an independent third parse breaks the tie on each disputed essential rule."""
        try:
            spec3, _rep, c3 = self._validated_parse(bundle, src, self.primary, "interpret_vote", variant=THIRD_PARSE_SUFFIX)
        except LLMError as exc:
            result.notes.append(f"third parse unavailable, using LLM arbiter: {exc}")
            return None
        result.parses += 1 + c3
        if spec3 is None:
            result.notes.append("third parse invalid, using LLM arbiter")
            return None
        c = set(essential_fingerprints(spec3))
        in_c = lambda r: all(x in c for x in _atoms(r))  # noqa: E731
        return ({f"A{i}": in_c(r) for i, r in enumerate(rules_a)} | {f"B{i}": in_c(r) for i, r in enumerate(rules_b)})

    def _arbitrate(self, bundle, src, result: InterpretResult, spec: RequirementSpec,
                   only_a: list[Rule], only_b: list[Rule], votes: Optional[dict[str, bool]] = None) -> InterpretResult:
        cid = bundle.context.request.case_id
        disputed = {f"A{i}": r for i, r in enumerate(only_a)} | {f"B{i}": r for i, r in enumerate(only_b)}
        body = "\n\n".join(
            f"{k}: kind={r.kind.value} params={json.dumps(r.params.model_dump(mode='json', exclude={'summary'}))}\n"
            f"evidence: {[e.model_dump(mode='json') for e in r.evidence]}" for k, r in disputed.items())
        if votes is not None:
            result.notes.append("majority vote of three parses")
            return self._apply(bundle, src, result, spec, disputed, only_a, votes)
        messages = [{"role": "system", "content": prompts.ARBITER_SYSTEM},
                    {"role": "user", "content": f"Question:\n{src.question}\n\nDisputed rules:\n{body}"}]
        try:
            res = self.client.complete_json(messages=messages, schema_name="Arbitration", schema=self._arb_schema,
                                            model=self.primary, case_id=cid, purpose="arbitrate")
            decisions = {d["rule_id"]: d["keep"] for d in res.parsed["decisions"]}
        except (LLMError, KeyError, TypeError) as exc:
            result.status, result.spec = "failed", None
            result.notes.append(f"arbitration failed: {exc}")
            return result
        result.parses += 1
        return self._apply(bundle, src, result, spec, disputed, only_a, decisions)

    def _apply(self, bundle, src, result, spec, disputed, only_a, decisions) -> InterpretResult:
        keep_ids = {r.rule_id for k, r in disputed.items() if k.startswith("A") and decisions.get(k, False)}
        rules = [r for r in spec.rules if r.kind not in VOTED_KINDS or r.rule_id not in
                 {x.rule_id for x in only_a} or r.rule_id in keep_ids]
        sentence_map = [SentenceRole(index=s.index, role=s.role, rule_ids=[i for i in s.rule_ids if i in {r.rule_id for r in rules}])
                        for s in spec.sentence_map]
        used = {r.rule_id for r in rules}
        for k, r in disputed.items():
            if not (k.startswith("B") and decisions.get(k, False)):
                continue
            new_id = f"x{k}"
            while new_id in used:
                new_id += "_"
            rules.append(r.model_copy(update={"rule_id": new_id}))
            used.add(new_id)
            quote = next((norm(e.quote) for e in r.evidence if e.source == "question"), "")
            for i, s in enumerate(src.sentences):
                if quote and quote in norm(s):
                    sentence_map = [SentenceRole(index=m.index, role="rule", rule_ids=m.rule_ids + [new_id]) if m.index == i else m
                                    for m in sentence_map]
        # a sentence that lost every rule becomes informational rather than a dangling "rule"
        sentence_map = [SentenceRole(index=m.index, role="informational" if m.role == "rule" and not m.rule_ids else m.role,
                                     rule_ids=m.rule_ids) for m in sentence_map]
        final = spec.model_copy(update={"rules": rules, "sentence_map": sentence_map})
        report = validate_spec(final, src, bundle.catalog)
        if not report.ok:
            result.status, result.spec, result.report = "failed", None, report
            result.notes.append("arbitrated spec failed re-validation")
            return result
        result.spec, result.report = final, report
        result.notes.append(f"{len(result.disagreements)} disagreement(s) arbitrated")
        return result
