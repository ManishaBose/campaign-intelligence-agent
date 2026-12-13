"""Stage 4 gate: for every request build the pack and the canonical baseline plan, then structurally verify it.

Usage (from code/):  python tests/run_baselines.py [--workers 8] [--no-llm]
--no-llm skips the interpreter and uses the spec-less baseline for every case (fully offline).
"""
from __future__ import annotations

import argparse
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
from agent.usage import UsageTracker  # noqa: E402
from data.database import Database  # noqa: E402
from data.repository import open_case  # noqa: E402
from data.request_loader import load_requests  # noqa: E402
from engine.baseline import compile_without_spec, structural_check  # noqa: E402
from engine.pack import build_pack, citable_handles  # noqa: E402
from spec.compiler import compile_spec  # noqa: E402
from spec.interpreter import Interpreter  # noqa: E402


def run_case(req, interp):
    out = {"case_id": req.case_id, "mode": "spec", "interpret": None, "errors": [], "crash": None}
    try:
        repo = open_case(Database(), req)
        bundle = repo.build_raw_bundle()
        compiled = None
        peers = repo.peer_bundle()
        if interp is not None:
            res = interp.interpret(bundle)
            out["interpret"] = res.status
            if res.spec is not None and res.status != "failed":
                compiled = compile_spec(res.spec, bundle)
        if compiled is None:
            compiled = compile_without_spec(bundle)
            out["mode"] = "degraded"
        pack = build_pack(bundle, peers, compiled)
        out["errors"] = structural_check(pack, compiled)
        bad = sorted(pack.handles() - citable_handles(bundle, peers))
        if bad:
            out["errors"].append(f"handles outside catalog: {bad[:3]}")
        out.update(candidates=len(pack.candidates), fundable=sum(c.fundable for c in pack.candidates),
                   funded=len(pack.canonical.allocations), allocated=pack.canonical.allocated_usd,
                   unallocated=pack.canonical.unallocated_usd, budget=pack.budget_usd,
                   peers=len(pack.peers), comparable_peers=sum(p.comparable for p in pack.peers),
                   comparisons=len(pack.comparisons), notes=list(pack.notes))
    except Exception as exc:  # the gate must report crashes, not hide them
        out["crash"] = f"{type(exc).__name__}: {exc}"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--no-llm", action="store_true")
    args = ap.parse_args()
    reqs = load_requests(config.REQUESTS_CSV) + load_requests(config.SAMPLE_REQUESTS_CSV)
    tracker = UsageTracker(run_id="baseline_gate")
    interp = None if args.no_llm else Interpreter(LLMClient(tracker, cache=DiskCache(config.CACHE_DIR, "llm")))
    t0 = time.time()
    with ThreadPoolExecutor(args.workers) as ex:
        rows = list(ex.map(lambda r: run_case(r, interp), reqs))
    crashed = [r for r in rows if r["crash"]]
    invalid = [r for r in rows if r["errors"]]
    modes = Counter(r["mode"] for r in rows)
    status = Counter(r["interpret"] for r in rows)
    zero = [r["case_id"] for r in rows if not r["crash"] and r["funded"] == 0]
    lines = [
        "# Stage 4 baseline gate", "",
        f"- requests: {len(rows)} (spec-based {modes['spec']}, degraded spec-less {modes['degraded']})",
        f"- interpreter status: {dict(status)}",
        f"- crashed: {len(crashed)}; structurally invalid: {len(invalid)}",
        f"- cases with nothing funded: {len(zero)}",
        f"- peers comparable/total: {sum(r.get('comparable_peers', 0) for r in rows)}/{sum(r.get('peers', 0) for r in rows)}",
        f"- elapsed: {time.time() - t0:.0f}s", "",
    ]
    for r in crashed + invalid:
        lines.append(f"- {r['case_id']} ({r['mode']}): {r['crash'] or r['errors']}")
    if zero:
        lines += ["", "Nothing funded: " + ", ".join(zero)]
    Path(config.ROOT_DIR / "evaluation" if hasattr(config, "ROOT_DIR") else "evaluation").joinpath(
        "baseline_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    Path("evaluation/baseline_cases.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print("\n".join(lines[:12]))
    print({k: (v.calls, v.prompt_tokens, v.completion_tokens) for k, v in tracker.summarize().items()})
    sys.exit(1 if crashed or invalid else 0)


if __name__ == "__main__":
    main()
