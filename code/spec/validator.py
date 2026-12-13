"""Deterministic validation of an LLM-produced RequirementSpec.

Checks (all structural, none semantic): evidence quotes occur literally in their cited source; every referenced ID
resolves in the case catalog; numeric parameters appear in the evidence; per-kind required parameters exist; every
question sentence is accounted for; sentences that carry a rule cue are mapped to a rule of an acceptable kind.
Anything that fails is returned as structured feedback so the interpreter can run one correction round.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from models.evidence import IdCatalog
from models.spec import ESSENTIAL_KINDS, REQUIRED_PARAMS, RequirementSpec, Rule, RuleKind
from spec.sources import SourceTexts, norm

_WORD_NUMS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
_NUM = re.compile(r"(?<![\w.])\$?(\d[\d,]*(?:\.\d+)?)%?")
_WORD = re.compile(r"\b(" + "|".join(_WORD_NUMS) + r")\b")

# Cue -> kinds that may legitimately account for a sentence containing the cue.
CUES: tuple[tuple[re.Pattern, frozenset[RuleKind], str], ...] = (
    (re.compile(r"at least \w+ confirmed", re.I), frozenset({RuleKind.MIN_CONFIRMED_OUTCOMES}), "minimum confirmed outcomes"),
    (re.compile(r"reference extract", re.I), frozenset({RuleKind.REFERENCE_DELIVERY}), "reference extract"),
    (re.compile(r"shared cap|cap covers", re.I), frozenset({RuleKind.GROUP_CAP}), "shared cap"),
    (re.compile(r"contribution terms|contribution (?:is|of) \$", re.I),
     frozenset({RuleKind.CONTRIBUTION_TERMS, RuleKind.RESERVATION_ALTERNATIVES}), "contribution terms"),
    (re.compile(r"full-budget alternatives|at most one (?:complete )?(?:block|reservation|booking)|no partial block|indivisible", re.I),
     frozenset({RuleKind.RESERVATION_ALTERNATIVES}), "reservation blocks"),
    (re.compile(r"additional (?:return|failure|late|rejection|misroute)|worst-case|best- and worst", re.I),
     frozenset({RuleKind.STRESS_TEST}), "stress test"),
    (re.compile(r"media floor|per arm|setup (?:fee|charge)|readout setup", re.I), frozenset({RuleKind.TEST_DESIGN}), "test design"),
    (re.compile(r"only if .*settled count|settled count of zero", re.I), frozenset({RuleKind.CONDITIONAL_TEST}), "conditional test"),
    (re.compile(r"separate(?:ly)? (?:live|review|check)|both (?:safety )?checks|zero live", re.I),
     frozenset({RuleKind.SECONDARY_CONSTRAINT}), "additional secondary constraint"),
)


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    rule_id: Optional[str] = None

    def __str__(self) -> str:
        return f"[{self.code}]{' ' + self.rule_id if self.rule_id else ''} {self.message}"


@dataclass
class ValidationReport:
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def feedback(self) -> str:
        return "\n".join(f"- {e}" for e in self.errors)


def numbers_in(text: str) -> set[float]:
    found = {float(m.group(1).replace(",", "")) for m in _NUM.finditer(text)}
    found |= {float(_WORD_NUMS[m.group(1).lower()]) for m in _WORD.finditer(text.lower())}
    return found


def _numeric_params(rule: Rule) -> list[tuple[str, float]]:
    p = rule.params
    out: list[tuple[str, float]] = []
    for name in ("n", "limit_pct", "media_per_arm_usd", "setup_fee_usd", "other_fees_usd", "delivery_days",
                 "review_days", "stress_k", "required_per_arm"):
        v = getattr(p, name)
        if v is not None:
            out.append((name, float(v)))
    out += [(f"cap_versions.amount_usd", float(c.amount_usd)) for c in p.cap_versions]
    out += [(f"ad_values.{a.ad_id}", float(a.amount_usd)) for a in p.ad_values]
    return out


def _is_present(p, name: str) -> bool:
    v = getattr(p, name)
    return bool(v) if isinstance(v, list) else v is not None


EXCLUSION_WORDS = re.compile(
    r"\b(exclud\w*|clos(?:ed|ure)|skip\w*|ignor\w*|remov\w*|drop\w*|unavailable|off[- ]limits|not (?:be )?(?:book|fund|buy|us)\w*|"
    r"do not|don't|no longer|without|except|other than|rul\w+ out|suspend\w*|paus\w*|halt\w*|sold out|unfundable|out of)\b",
    re.I)


CONTRIBUTION_WORDS = re.compile(r"\b(value\w*|contribut\w*|margin\w*|worth|net|profit\w*|revenue|earns?|yields?|return\w* \$|credit\w*)\b|\bper (?:order|outcome|install|lead|sale)\b", re.I)


def validate_spec(spec: RequirementSpec, sources: SourceTexts, catalog: IdCatalog) -> ValidationReport:
    rep = ValidationReport()
    err, warn = rep.errors.append, rep.warnings.append
    ids = [r.rule_id for r in spec.rules]
    if len(set(ids)) != len(ids):
        err(Issue("duplicate_rule_id", "rule_id values must be unique"))
    by_id = {r.rule_id: r for r in spec.rules}

    for rule in spec.rules:
        rid = rule.rule_id
        if not rule.evidence:
            err(Issue("no_evidence", "every rule needs at least one evidence quote", rid))
        quoted_numbers: set[float] = set()
        quote_blob = ""
        for ev in rule.evidence:
            texts = sources.texts_for(ev.source, ev.source_id)
            if not texts:
                err(Issue("unknown_source", f"{ev.source} '{ev.source_id}' does not exist for this case", rid))
                continue
            q = norm(ev.quote)
            if not q or not any(q in norm(t) for t in texts):
                err(Issue("quote_not_in_source", f"quote not found literally in {ev.source} '{ev.source_id}': {ev.quote[:80]!r}", rid))
            quoted_numbers |= numbers_in(ev.quote)
            quote_blob += " " + ev.quote

        missing = [f for f in REQUIRED_PARAMS.get(rule.kind, ()) if not _is_present(rule.params, f)]
        if missing:
            err(Issue("missing_params", f"{rule.kind.value} requires {missing}", rid))
        if rule.kind is RuleKind.EXCLUDE_CANDIDATES and not (rule.params.ad_ids or rule.params.scope_ids or rule.params.markets):
            err(Issue("missing_params", "exclude_candidates needs ad_ids, scope_ids or markets", rid))
        # an ID may only be used if the text states it or the cited limit row is about it (never guessed from a city name)
        grounded = set(re.findall(r"(?:ad|scope|delivery)_\d+", quote_blob))
        for ev in rule.evidence:
            if ev.source == "limit_reason" and ev.source_id in sources.limit_keys:
                grounded |= set(sources.limit_keys[ev.source_id])
        for ident in list(rule.params.ad_ids) + list(rule.params.scope_ids) + [a.ad_id for a in rule.params.ad_values]:
            if ident not in grounded:
                err(Issue("id_not_grounded", f"{ident} is not named in the quotes or the cited limit row; "
                                              "use params.markets for a place/audience name instead of guessing an ID", rid))
        if rule.kind is RuleKind.RESERVATION_ALTERNATIVES and rule.params.at_most_one is None:
            err(Issue("missing_params", "reservation_alternatives needs at_most_one", rid))
        if rule.kind is RuleKind.SECONDARY_CONSTRAINT and (
                rule.params.metric, rule.params.operator, rule.params.limit_pct) == sources.request_secondary:
            err(Issue("restates_request_field", "this is the request's own secondary check, already structured; drop the rule", rid))
        if rule.kind is RuleKind.CONTRIBUTION_TERMS and not CONTRIBUTION_WORDS.search(quote_blob):
            err(Issue("contribution_not_stated", "contribution_terms needs a quote stating what an outcome is worth "
                                                 "(value/contribution/margin/worth/net); a cap or budget amount is not a contribution", rid))
        if rule.kind is RuleKind.CONTRIBUTION_TERMS and not (
                rule.params.ad_values or any(e.source == "limit_reason" for e in rule.evidence)):
            warn(Issue("contribution_no_values", "contribution_terms without ad_values or a limit_reason citation; "
                                                 "the compiler will fall back to limit text or the request's outcome value", rid))

        for name, value in _numeric_params(rule):
            if value not in quoted_numbers:
                err(Issue("param_not_in_evidence", f"{name}={value:g} does not appear in the cited evidence", rid))
        if rule.kind is RuleKind.EXCLUDE_CANDIDATES and not EXCLUSION_WORDS.search(quote_blob):
            err(Issue("exclusion_not_stated", "exclude_candidates needs a quote that actually excludes, closes or "
                                              "rules out the target; 'use the approved X reports' is an inclusion, not an exclusion", rid))
        for cv in rule.params.cap_versions:
            if not cv.effective_on.strip() or cv.effective_on not in quote_blob:
                err(Issue("param_not_in_evidence", f"cap effective_on {cv.effective_on} not found in the evidence", rid))

        for ad in list(rule.params.ad_ids) + [a.ad_id for a in rule.params.ad_values]:
            if ad not in catalog.ad_ids:
                err(Issue("unknown_id", f"ad_id {ad} is not visible in this case", rid))
        for sc in rule.params.scope_ids:
            if sc not in catalog.scope_ids:
                err(Issue("unknown_id", f"scope_id {sc} is not visible in this case", rid))
        d = rule.params.delivery_id
        if d is not None and d not in catalog.delivery_ids:
            if d in quote_blob:
                warn(Issue("reference_not_visible", f"{d} is named in the question but has no visible record", rid))
            else:
                err(Issue("unknown_id", f"delivery_id {d} is neither visible nor quoted", rid))
        if rule.params.metric is not None and rule.params.metric not in sources.metric_names:
            err(Issue("unknown_metric", f"metric {rule.params.metric!r} is not one of {list(sources.metric_names)}", rid))

    # every question sentence is accounted for exactly once
    n = len(sources.sentences)
    seen: dict[int, list] = {}
    for sr in spec.sentence_map:
        if not 0 <= sr.index < n:
            err(Issue("bad_sentence_index", f"sentence index {sr.index} out of range 0..{n - 1}"))
            continue
        seen.setdefault(sr.index, []).append(sr)
        for rid in sr.rule_ids:
            if rid not in by_id:
                err(Issue("unknown_rule_ref", f"sentence {sr.index} references missing rule {rid}"))
        if sr.role == "rule" and not sr.rule_ids:
            err(Issue("rule_role_without_rule", f"sentence {sr.index} is marked 'rule' but lists no rule_ids"))
    for i in range(n):
        if i not in seen:
            err(Issue("unmapped_sentence", f"sentence {i} is not accounted for: {sources.sentences[i][:90]!r}"))
        elif len(seen[i]) > 1:
            err(Issue("duplicate_sentence_entry", f"sentence {i} appears more than once in sentence_map"))

    # a sentence carrying a rule cue must be mapped to a rule of an acceptable kind
    role_by_index = {sr.index: sr for sr in spec.sentence_map if 0 <= sr.index < n}
    for i, sentence in enumerate(sources.sentences):
        for pattern, kinds, label in CUES:
            if not pattern.search(sentence):
                continue
            sr = role_by_index.get(i)
            mapped = {by_id[r].kind for r in (sr.rule_ids if sr else []) if r in by_id}
            anywhere = {r.kind for r in spec.rules}
            # an "ask" sentence may refer to a rule stated elsewhere (e.g. in a limit reason), so a rule of the kind anywhere suffices
            if mapped & kinds or (sr is not None and sr.role == "ask" and anywhere & kinds):
                continue
            issue = Issue("cue_sentence_unmapped",
                          f"sentence {i} states a {label} rule ({sentence[:90]!r}) but no matching rule is mapped to it")
            (err if kinds & ESSENTIAL_KINDS else warn)(issue)
    return rep
