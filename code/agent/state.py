"""Per-case agent state: the conversation, budgets, duplicate detection and the trace kept for the scored traces."""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Optional

import config
from output.grounding import NumberLedger


@dataclass
class AgentState:
    case_id: str
    limits: config.AgentLimits = field(default_factory=lambda: config.SETTINGS.limits)
    messages: list[dict] = field(default_factory=list)
    steps: int = 0
    tool_calls: int = 0
    tokens: int = 0
    correction_rounds: int = 0
    findings: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)
    ledger: NumberLedger = field(default_factory=NumberLedger)
    started: float = field(default_factory=time.time)
    _seen: dict[str, int] = field(default_factory=dict)

    def exhausted(self) -> Optional[str]:
        """Name of the first exceeded limit, or None. Checked before every model call."""
        lim = self.limits
        if self.steps >= lim.max_steps:
            return "max_steps"
        if self.tool_calls >= lim.max_tool_calls:
            return "max_tool_calls"
        if self.tokens >= lim.max_tokens_per_case:
            return "max_tokens"
        if time.time() - self.started > lim.request_timeout_s * lim.max_steps:
            return "max_time"
        return None

    def call_key(self, name: str, raw_args: str) -> str:
        try:
            canon = json.dumps(json.loads(raw_args or "{}"), sort_keys=True)
        except ValueError:
            canon = raw_args
        return hashlib.sha256(f"{name}|{canon}".encode()).hexdigest()

    def is_duplicate(self, name: str, raw_args: str, pack_version: int) -> bool:
        """Identical read call within the same pack version. Judgement tools (finalize, submit_finding) are exempt."""
        if name in ("finalize", "submit_finding"):
            return False
        k = f"{pack_version}:{self.call_key(name, raw_args)}"
        self._seen[k] = self._seen.get(k, 0) + 1
        return self._seen[k] > 1

    def log(self, kind: str, **data) -> None:
        self.trace.append({"t": round(time.time() - self.started, 2), "kind": kind, **data})
