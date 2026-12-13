"""Evaluator: one verdict per case (pass / degraded / fail), aggregate metrics, and the markdown report."""
from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from evaluation.checks import Finding, evaluate_row
from evaluation.recompute import Raw


@dataclass
class Verdict:
    case_id: str
    verdict: str                      # pass | degraded | fail
    findings: list[Finding] = field(default_factory=list)
    agent_status: Optional[str] = None
    agent_reasons: list[str] = field(default_factory=list)

    @property
    def reasons(self) -> list[str]:
        out = [f"[{f.tier}] {f.code}: {f.message}" for f in self.findings]
        out += [f"[agent] {r}" for r in self.agent_reasons]
        return out


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def judge(row: dict, req: dict, raw: Raw, agent: Optional[dict] = None) -> Verdict:
    findings = evaluate_row(row, req, raw)
    status = (agent or {}).get("status")
    reasons = list((agent or {}).get("reasons", []))
    if any(f.severity == "fail" for f in findings) or status == "failed":
        verdict = "fail"
    elif findings or status == "degraded":
        verdict = "degraded"
    else:
        verdict = "pass"
    return Verdict(row["case_id"], verdict, findings, status, reasons)


def evaluate_all(output_csv: Path, requests_csv: Path, agent_json: Optional[Path] = None,
                 raw: Optional[Raw] = None) -> list[Verdict]:
    raw = raw or Raw()
    reqs = {r["case_id"]: r for r in read_csv(requests_csv)}
    rows = {r["case_id"]: r for r in read_csv(output_csv)}
    agent = {a["case_id"]: a for a in json.loads(agent_json.read_text(encoding="utf-8"))} if agent_json and agent_json.exists() else {}
    verdicts: list[Verdict] = []
    for cid, req in reqs.items():  # a missing row is itself a failure: coverage is part of the contract
        if cid not in rows:
            verdicts.append(Verdict(cid, "fail", [Finding("hard", "missing_row", "no output row for this case")]))
        else:
            verdicts.append(judge(rows[cid], req, raw, agent.get(cid)))
    return verdicts


def aggregate(verdicts: list[Verdict], agent_json: Optional[Path] = None) -> dict:
    n = len(verdicts)
    v = Counter(x.verdict for x in verdicts)
    codes = Counter(f.code for x in verdicts for f in x.findings)
    hard = Counter(f.code for x in verdicts for f in x.findings if f.tier == "hard")
    agent = json.loads(agent_json.read_text(encoding="utf-8")) if agent_json and agent_json.exists() else []
    m = {"cases": n, "verdicts": dict(v), "finding_counts": dict(codes),
         "hard_violation_counts": dict(hard),
         "citation_validity": 1 - sum(1 for x in verdicts if any(f.code in ("wrong_citation", "future_evidence") for f in x.findings)) / max(n, 1),
         "temporal_correctness": 1 - sum(1 for x in verdicts if any(f.code == "future_evidence" for f in x.findings)) / max(n, 1),
         "constraint_violation_rate": sum(1 for x in verdicts if any(f.tier == "hard" and f.code in (
             "budget_overrun", "scope_cap", "ad_limit", "capacity_closed", "secondary_bypass", "secondary_unestablished",
             "peer_allocated", "ineligible_scope", "wrong_scope", "wrong_campaign") for f in x.findings)) / max(n, 1)}
    if agent:
        m["agent"] = {"statuses": dict(Counter(a["status"] for a in agent)),
                      "mean_tool_calls": sum(a["tool_calls"] for a in agent) / len(agent),
                      "mean_steps": sum(a["steps"] for a in agent) / len(agent),
                      "mean_tokens": sum(a["tokens"] for a in agent) / len(agent),
                      "mean_seconds": sum(a["secs"] for a in agent) / len(agent)}
    return m


def write_report(path: Path, verdicts: list[Verdict], metrics: dict, meta_text: str = "", title: str = "Evaluation") -> None:
    L = [f"# {title}", "",
         "Independent evaluator: recomputes from the raw SQLite files with its own SQL and does not import the production "
         "engine. Tiers: **hard-verified** (cutoff, budget, limits, arithmetic, citation existence, forbidden candidates, "
         "secondary gate) produce `fail`; **recomputed-verified** (metrics, comparison structure) and **estimated semantic** "
         "(grounding, test design) produce `degraded`. A `degraded` or `failed` agent status is never reported as `pass`.", "",
         "## Aggregate", "", f"- cases: {metrics['cases']}; verdicts: {metrics['verdicts']}",
         f"- citation validity: {metrics['citation_validity']:.3f}; temporal correctness: {metrics['temporal_correctness']:.3f}; "
         f"constraint-violation rate: {metrics['constraint_violation_rate']:.3f}",
         f"- hard violations by kind: {metrics['hard_violation_counts'] or 'none'}",
         f"- findings by kind: {metrics['finding_counts'] or 'none'}"]
    if "agent" in metrics:
        a = metrics["agent"]
        L.append(f"- agent: statuses {a['statuses']}; mean {a['mean_steps']:.1f} steps, {a['mean_tool_calls']:.1f} tool calls, "
                 f"{a['mean_tokens']:.0f} tokens, {a['mean_seconds']:.1f}s per case")
    L += ["- optimality gap: not recomputed independently here; allocation optimality is covered by the engine's brute-force "
          "property tests (Stage 2) and every plan equals the canonical solve (output validator).", ""]
    if meta_text:
        L += ["## Meta-evaluation (fault injection)", "", meta_text, ""]
    L += ["## Verdicts", "", "| case_id | verdict | reasons |", "|---|---|---|"]
    for x in verdicts:
        reasons = "; ".join(x.reasons).replace("|", "/").replace("\n", " ")
        L.append(f"| {x.case_id} | {x.verdict} | {reasons[:400] or '-'} |")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
