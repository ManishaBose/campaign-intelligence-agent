"""Narrative grounding: every number the agent writes must already exist in something the agent was shown.

The ledger collects the numeric values of every tool result, the opening case summary and the source texts
(question, brief, limit reasons). A number in the agent's prose that matches nothing in the ledger is reported as
ungrounded. Dates, ordinals and clock times are not quantities and are ignored; words ("two arms") are not checked.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

_MONTHS = (r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
           r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
_DATE = re.compile(rf"\b(?:{_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTHS})\b"
                   r"|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}:\d{2}(?::\d{2})?\b|\b\d{1,2}\s*[–-]\s*\d{1,2}\s*(?:s|sec|seconds)\b", re.I)
_NUMBER = re.compile(r"(?<![\w.])\$?\d[\d,]*(?:\.\d+)?")
_ID_LIKE = re.compile(r"\b[A-Za-z][A-Za-z_-]*[_-]\d+\b")  # scope_110, outcome-report_02, ad_12


def numbers_in(text: str) -> list[tuple[float, int]]:
    """(value, decimals) for each quantity in the text, after removing ids and dates."""
    text = _ID_LIKE.sub(" ", _DATE.sub(" ", text))
    out = []
    for m in _NUMBER.finditer(text):
        raw = m.group(0).lstrip("$").replace(",", "")
        try:
            out.append((float(raw), len(raw.split(".")[1]) if "." in raw else 0))
        except ValueError:
            continue
    return out


class NumberLedger:
    def __init__(self) -> None:
        self._values: set[float] = set()

    def add_value(self, v: float) -> None:
        self._values.add(round(float(v), 6))
        if abs(v) >= 1000:  # millisecond boundaries are also quoted in seconds
            self._values.add(round(v / 1000, 3))

    def add_text(self, text: str) -> None:
        for v, _ in numbers_in(text):
            self.add_value(v)

    def add_obj(self, obj: Any) -> None:
        if isinstance(obj, bool) or obj is None:
            return
        if isinstance(obj, (int, float)):
            self.add_value(obj)
        elif isinstance(obj, str):
            self.add_text(obj)
        elif isinstance(obj, dict):
            for v in obj.values():
                self.add_obj(v)
        elif isinstance(obj, (list, tuple, set, frozenset)):
            for v in obj:
                self.add_obj(v)

    def knows(self, value: float, decimals: int) -> bool:
        for known in self._values:
            if abs(known - value) <= 0.0051 or round(known, decimals) == value:
                return True
            if abs(value) < 1 and abs(known * 100 - value * 100) < 0.0051:  # 0.08 written as 8%
                return True
            if abs(known) < 1 and abs(known * 100 - value) <= 0.0051:
                return True
        return False

    def ungrounded(self, texts: Iterable[str]) -> list[str]:
        bad: list[str] = []
        for t in texts:
            for v, dec in numbers_in(t):
                if not self.knows(v, dec):
                    bad.append(f"{v:g}")
        return sorted(set(bad))


_SENT = re.compile(r"(?<=[.?!])\s+")


def drop_ungrounded_sentences(text: str, ledger: NumberLedger) -> tuple[str, list[str]]:
    """Last-resort repair: remove sentences that still carry an ungrounded number."""
    kept, dropped = [], []
    for s in _SENT.split(text.strip()):
        (dropped if ledger.ungrounded([s]) else kept).append(s)
    return " ".join(kept), dropped
