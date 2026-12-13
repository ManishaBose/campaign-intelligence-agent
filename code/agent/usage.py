"""Token, latency and cost ledger. Every model call (including cache hits) is recorded exactly once.

The ledger is an append-only JSONL file so a full scored run can be summarised into evaluation/usage_report.md
without keeping anything in memory, and so a crashed run loses nothing.
"""
from __future__ import annotations

import json
import threading
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from config import PriceRates


@dataclass
class UsageRecord:
    ts: float
    run_id: str
    case_id: Optional[str]
    purpose: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_prompt_tokens: int = 0
    latency_s: float = 0.0
    attempts: int = 1
    cache_hit: bool = False
    ok: bool = True
    error: Optional[str] = None
    # tokens a cache hit avoided; billed tokens are zero for hits
    saved_prompt_tokens: int = 0
    saved_completion_tokens: int = 0


def cost_usd(rec: UsageRecord, rates: PriceRates) -> float:
    return (rec.prompt_tokens * rates.input_per_m + rec.completion_tokens * rates.output_per_m) / 1_000_000


@dataclass
class UsageSummary:
    calls: int = 0
    cache_hits: int = 0
    failures: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    saved_tokens: int = 0
    latency_s: float = 0.0
    cost_usd: float = 0.0

    def add(self, rec: UsageRecord, rates: PriceRates) -> None:
        self.calls += 1
        self.cache_hits += rec.cache_hit
        self.failures += not rec.ok
        self.prompt_tokens += rec.prompt_tokens
        self.completion_tokens += rec.completion_tokens
        self.saved_tokens += rec.saved_prompt_tokens + rec.saved_completion_tokens
        self.latency_s += rec.latency_s
        self.cost_usd += cost_usd(rec, rates)


@dataclass
class UsageTracker:
    run_id: str
    path: Optional[Path] = None
    rates: PriceRates = field(default_factory=PriceRates)
    records: list[UsageRecord] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record(self, rec: UsageRecord) -> None:
        with self._lock:
            self.records.append(rec)
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
                    fh.write(json.dumps(asdict(rec), ensure_ascii=False) + "\n")

    def new_record(self, **kw) -> UsageRecord:
        return UsageRecord(ts=time.time(), run_id=self.run_id, **kw)

    def summarize(self, by: str = "model") -> dict[str, UsageSummary]:
        out: dict[str, UsageSummary] = defaultdict(UsageSummary)
        for rec in self.records:
            out[str(getattr(rec, by))].add(rec, self.rates)
        total = UsageSummary()
        for rec in self.records:
            total.add(rec, self.rates)
        out["TOTAL"] = total
        return dict(out)

    @staticmethod
    def load(path: Path, run_id: Optional[str] = None, rates: Optional[PriceRates] = None) -> "UsageTracker":
        tracker = UsageTracker(run_id=run_id or "loaded", rates=rates or PriceRates())
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = UsageRecord(**json.loads(line))
                if run_id is None or rec.run_id == run_id:
                    tracker.records.append(rec)
        return tracker
