"""Template cache: classify each distinct normalized free-text template once, reuse it across cases.

Limit reasons, measurement definitions and assignment methods repeat in a few hundred templates across thousands of
rows (169 distinct limit-reason shapes over 676 rows). Classifying a normalized template once and caching by hash
turns repeated LLM calls into cache hits; the deterministic regex classifier is the cross-check.
"""
from __future__ import annotations

from typing import Literal, Optional

from agent.cache import DiskCache, normalize_template, stable_hash
from agent.llm_client import LLMClient, strict_schema
from engine.limits import is_not_approved_text, is_provisional_text, parse_limit_terms
from models.request import Frozen

LimitCategory = Literal["neutral", "provisional", "not_approved", "indivisible_block", "contribution_terms",
                        "creative_restriction", "test_terms", "other_rule"]


class _Classification(Frozen):
    category: LimitCategory


SYSTEM = ("Classify one advertising limit-reason text into exactly one category: neutral (ordinary approval, ceiling or "
          "capacity note), provisional (earlier/temporary limit), not_approved, indivisible_block (signed booking that "
          "cannot be split), contribution_terms (value per qualifying order/unit), creative_restriction (what the creative "
          "may or may not show or edit), test_terms (media floor/setup/arm requirements), other_rule (any other requirement).")


def regex_category(text: str) -> LimitCategory:
    terms = parse_limit_terms(text)
    if terms.not_approved or is_not_approved_text(text):
        return "not_approved"
    if terms.block_price_usd is not None or terms.indivisible:
        return "indivisible_block"
    if terms.contribution_per_outcome_usd is not None:
        return "contribution_terms"
    if is_provisional_text(text):
        return "provisional"
    low = text.lower()
    if "media floor" in low or "per arm" in low:
        return "test_terms"
    if "creative" in low or "render" in low:
        return "creative_restriction"
    return "neutral"


class TemplateClassifier:
    def __init__(self, client: LLMClient, cache: DiskCache, model: Optional[str] = None):
        self.client, self.cache, self.model = client, cache, model
        self._schema = strict_schema(_Classification)
        self.hits = self.misses = 0

    def classify_limit(self, text: str, case_id: Optional[str] = None) -> LimitCategory:
        key = stable_hash("limit_template", normalize_template(text))
        cached = self.cache.get(key)
        if cached is not None:
            self.hits += 1
            return cached["category"]
        self.misses += 1
        res = self.client.complete_json(
            messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}],
            schema_name="LimitTemplate", schema=self._schema, model=self.model or None, case_id=case_id,
            purpose="template_classify")
        self.cache.put(key, {"category": res.parsed["category"]})
        return res.parsed["category"]

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0
