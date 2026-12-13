"""Stage 6 gate driver: run the decision agent over the samples (default) or the scored requests.

Usage (from code/):  python tests/run_agent.py [--scored] [--workers 6] [--limit N] [--no-llm] [--tag NAME]
Writes evaluation/agent_<tag>.json (per-case summary), evaluation/agent_<tag>.md (gate report) and one trace per case
under code/traces/<tag>/.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from agent.cache import DiskCache  # noqa: E402
from agent.llm_client import LLMClient  # noqa: E402
from agent.orchestrator import run_case  # noqa: E402
from agent.usage import UsageTracker  # noqa: E402
from data.request_loader import load_requests  # noqa: E402
from spec.interpreter import Interpreter  # noqa: E402


def sample_allocations() -> dict:
    path = config.DATASET_DIR / "sample_output.csv"
    out = {}
    for r in csv.DictReader(open(path, encoding="utf-8")):
        out[r["case_id"]] = {(a["scope"]["scope_id"], a["ad_variant_id"]): float(a["allocation_usd"])
                             for a in json.loads(r["allocations_json"])}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scored", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    reqs = load_requests(config.REQUESTS_CSV if args.scored else config.SAMPLE_REQUESTS_CSV)
    if args.limit:
        reqs = reqs[:args.limit]
    tag = args.tag or ("scored" if args.scored else "samples")
    tracker = UsageTracker(run_id=f"agent_{tag}")
    llm = None if args.no_llm else LLMClient(tracker, cache=DiskCache(config.CACHE_DIR, "llm"))
    interp = None if args.no_llm else Interpreter(llm)
    expected = {} if args.scored else sample_allocations()
    trace_dir = config.TRACE_DIR / tag
    trace_dir.mkdir(parents=True, exist_ok=True)

    def work(req):
        t0 = time.time()
        res = run_case(req, interp, llm, use_agent=not args.no_llm)
        got = {(a["scope"]["scope_id"], a["ad_variant_id"]): float(a["allocation_usd"]) for a in res.row.allocations}
        exp = expected.get(req.case_id)
        (trace_dir / f"{req.case_id}.json").write_text(json.dumps(
            {"case_id": req.case_id, "status": res.status, "reasons": res.reasons, "trace": res.trace,
             "record": res.record}, indent=1, default=str), encoding="utf-8")
        return {"case_id": req.case_id, "status": res.status, "reasons": res.reasons, "steps": res.steps,
                "tool_calls": res.tool_calls, "tokens": res.tokens, "dropped": len(res.dropped_sentences),
                "hard": res.validation.hard if res.validation else [], "missing": res.validation.missing if res.validation else [],
                "matches_sample": None if exp is None else got == exp, "secs": round(time.time() - t0, 1),
                "record": res.record}

    with ThreadPoolExecutor(args.workers) as ex:
        rows = list(ex.map(work, reqs))
    st = Counter(r["status"] for r in rows)
    n = len(rows)
    lines = [f"# Stage 6 agent gate ({tag})", "",
             f"- cases: {n}; statuses: {dict(st)}",
             f"- hard validation errors: {sum(bool(r['hard']) for r in rows)}",
             f"- requested outputs missing: {sum(bool(r['missing']) for r in rows)}",
             f"- ungrounded sentences removed: {sum(r['dropped'] for r in rows)} in {sum(bool(r['dropped']) for r in rows)} cases"]
    if expected:
        lines.append(f"- allocations equal sample_output: {sum(bool(r['matches_sample']) for r in rows)}/{n}")
    lines.append(f"- mean steps {sum(r['steps'] for r in rows) / n:.1f}, tool calls {sum(r['tool_calls'] for r in rows) / n:.1f}, "
                 f"tokens {sum(r['tokens'] for r in rows) / n:.0f}")
    lines.append("")
    for r in rows:
        if r["status"] != "complete" or r["hard"] or r["matches_sample"] is False:
            lines.append(f"- {r['case_id']} {r['status']} match={r['matches_sample']}: {r['reasons']} {r['hard']} {r['missing']}")
    out = Path("evaluation")
    out.mkdir(exist_ok=True)
    (out / f"agent_{tag}.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    (out / f"agent_{tag}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if args.scored:  # the submission file; columns and order from the published contract
        from output.assembler import COLUMNS
        with open(config.OUTPUT_CSV, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(COLUMNS), lineterminator="\n")
            w.writeheader()
            w.writerows([{k: r["record"][k] for k in COLUMNS} for r in rows])
    print("\n".join(lines))
    print({k: (v.calls, v.prompt_tokens, v.completion_tokens) for k, v in tracker.summarize().items()})


if __name__ == "__main__":
    main()
