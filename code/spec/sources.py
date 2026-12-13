"""The text sources that can carry business rules, indexed so evidence quotes can be checked literally."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from models.evidence import RawEvidenceBundle

_SENT_SPLIT = re.compile(r"(?<=[.?!])\s+(?=[A-Z$‘'\"“])")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT_SPLIT.split(text.strip()) if s.strip()]


_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "\u00a0": " "})
_WS = re.compile(r"\s+")


def norm(text: str) -> str:
    """Case, whitespace and typographic-quote insensitive form used for quote containment checks."""
    return _WS.sub(" ", text.translate(_QUOTES)).strip().lower()


@dataclass(frozen=True)
class SourceTexts:
    question: str
    sentences: tuple[str, ...]
    brief_sections: dict[str, str]
    brief_raw: str
    limit_reasons: dict[str, str]
    measurement_defs: dict[str, str]
    assignment_texts: dict[str, tuple[str, ...]]
    metric_names: tuple[str, ...]
    limit_keys: dict[str, tuple[str, str]] = field(default_factory=dict)  # limit_id -> (ad_id, scope_id)
    request_secondary: tuple[str, str, float] = ("", "", 0.0)

    @staticmethod
    def from_bundle(bundle: RawEvidenceBundle) -> "SourceTexts":
        ctx = bundle.context
        assign: dict[str, list[str]] = {}
        for a in bundle.ab_arms:
            assign.setdefault(a.comparison_id, []).extend([a.assignment_method, a.changed_element, a.held_fixed])
        return SourceTexts(
            question=ctx.request.question,
            sentences=tuple(split_sentences(ctx.request.question)),
            brief_sections={s.heading: s.body for s in ctx.brief.sections},
            brief_raw=ctx.brief.raw_text,
            limit_reasons={l.limit_id: l.reason for l in bundle.limits},
            measurement_defs={o.report_id: o.measurement_definition for o in bundle.outcome_reports if o.measurement_definition},
            assignment_texts={k: tuple(v) for k, v in assign.items()},
            metric_names=tuple(sorted({s.metric for s in bundle.secondary_reports} | {ctx.request.secondary_metric})),
            limit_keys={l.limit_id: (l.ad_id, l.scope_id) for l in bundle.limits},
            request_secondary=(ctx.request.secondary_metric, ctx.request.secondary_operator, ctx.request.secondary_limit_pct),
        )

    def texts_for(self, source: str, source_id: str) -> tuple[str, ...]:
        """All candidate texts for a citation; empty when the source id does not exist for this case."""
        if source == "question":
            return (self.question,)
        if source == "brief":
            if source_id in self.brief_sections:
                return (self.brief_sections[source_id], f"{source_id} {self.brief_sections[source_id]}")
            return (self.brief_raw,) if source_id.lower() == "brief" else ()
        if source == "limit_reason":
            return (self.limit_reasons[source_id],) if source_id in self.limit_reasons else ()
        if source == "measurement_def":
            return (self.measurement_defs[source_id],) if source_id in self.measurement_defs else ()
        if source == "assignment_method":
            return self.assignment_texts.get(source_id, ())
        return ()
