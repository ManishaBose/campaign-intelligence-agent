"""Score the requirement interpreter against hand-labelled gold specs (evaluation/gold/specs.json).

This is an evaluation tool: the runtime never imports it and never reads the gold file.

    python evaluation/score_interpreter.py [--no-cache] [--cases case_01,case_02] [--out PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE))

import config  # noqa: E402
from agent.cache import DiskCache  # noqa: E402
from agent.llm_client import LLMClient  # noqa: E402
from agent.usage import UsageTracker  # noqa: E402
from data.database import Database  # noqa: E402
from data.repository import open_case  # noqa: E402
from data.request_loader import load_requests  # noqa: E402
from models.spec import ESSENTIAL_KINDS, RuleKind  # noqa: E402
from spec.interpreter import Interpreter  # noqa: E402

GOLD = Path(__file__).with_name("gold") / "specs.json"
SCORED = {k.value for k in ESSENTIAL_KINDS} | {"stress_test", "test_design", "conditional_test", "reference_delivery"}


def pred_atoms(spec) -> list[dict]:
    out = []
    for r in spec.rules:
        k, p = r.kind.value, r.params
        if k not in SCORED:
            continue
        if k == "contribution_terms":
            out += [{"kind": k, "ad": a.ad_id, "value": a.amount_usd} for a in p.ad_values] or [{"kind": k}]
        elif k == "group_cap":
            out.append({"kind": k, "ad_ids": sorted(p.ad_ids), "cap_versions": {c.effective_on: c.amount_usd for c in p.cap_versions}})
        elif k == "exclude_candidates":
            out += [{"kind": k, "markets": sorted(m.lower() for m in p.markets)}] if p.markets else []
            out += [{"kind": k, "ad_ids": sorted(p.ad_ids), "scope_ids": sorted(p.scope_ids)}] if (p.ad_ids or p.scope_ids) else []
        elif k == "min_confirmed_outcomes":
            out.append({"kind": k, "n": p.n})
        elif k == "secondary_constraint":
            out.append({"kind": k, "operator": p.operator, "limit_pct": p.limit_pct})
        elif k == "stress_test":
            out.append({"kind": k, "stress_mode": p.stress_mode, "stress_k": p.stress_k})
        elif k == "test_design":
            out.append({"kind": k, "media_per_arm_usd": p.media_per_arm_usd, "setup_fee_usd": p.setup_fee_usd or 0})
        elif k == "conditional_test":
            out.append({"kind": k, "ad_ids": sorted(p.ad_ids)})
        elif k == "reference_delivery":
            out.append({"kind": k, "delivery_id": p.delivery_id})
        else:
            out.append({"kind": k})
    return out


def gold_atoms(rules: list[dict]) -> list[dict]:
    out = []
    for g in rules:
        if g["kind"] == "contribution_terms":
            out += [{"kind": "contribution_terms", "ad": a, "value": v} for a, v in g["ad_values"].items()]
        else:
            out.append(g)
    return out


def matches(gold: dict, pred: dict) -> bool:
    """A gold atom matches when the kinds agree and every labelled parameter agrees (unlabelled ones are free)."""
    if gold["kind"] != pred["kind"]:
        return False
    for k, v in gold.items():
        if k == "kind":
            continue
        pv = pred.get(k)
        if k == "ad_ids" and "scope_ids" in pred:
            pass
        if k == "markets":
            if sorted(v) != pv:
                return False
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            if pv is None or abs(float(pv) - float(v)) > 1e-9:
                return False
        elif isinstance(v, dict):
            if {a: float(b) for a, b in v.items()} != {a: float(b) for a, b in (pv or {}).items()}:
                return False
        elif v != pv:
            return False
    if gold["kind"] == "test_design" and "setup_fee_usd" not in gold and pred.get("setup_fee_usd"):
        return False
    return True


def score_case(gold: list[dict], pred: list[dict]):
    g = gold_atoms(gold)
    tp_g = [x for x in g if any(matches(x, p) for p in pred)]
    tp_p = [p for p in pred if any(matches(x, p) for x in g)]
    return g, tp_g, tp_p


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--cases")
    ap.add_argument("--out", default=str(Path(__file__).with_name("interpreter_gold_report.md")))
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    labelled = {c: r for c, r in gold["cases"].items()} | {c: [] for c in gold["no_rule_cases"]}
    if args.cases:
        labelled = {c: labelled[c] for c in args.cases.split(",")}
    reqs = {r.case_id: r for r in load_requests(config.REQUESTS_CSV) + load_requests(config.SAMPLE_REQUESTS_CSV)}

    tracker = UsageTracker(run_id="interp_gold")
    client = LLMClient(tracker, cache=None if args.no_cache else DiskCache(config.CACHE_DIR, "llm"))
    interp = Interpreter(client)

    def run(cid):
        b = open_case(Database(), reqs[cid]).build_raw_bundle()
        return cid, interp.interpret(b)

    with ThreadPoolExecutor(args.workers) as ex:
        results = dict(ex.map(run, labelled))

    tot = Counter()
    by_kind = defaultdict(Counter)
    rows, status = [], Counter()
    for cid, res in results.items():
        status[res.status] += 1
        pred = pred_atoms(res.spec) if res.spec else []
        ok_extra = gold.get("also_acceptable", {}).get(cid, [])
        g, tp_g, tp_p = score_case(labelled[cid], pred)
        tp_p = tp_p + [p for p in pred if p not in tp_p and any(matches(x, p) for x in ok_extra)]
        missed = [x for x in g if x not in tp_g]
        extra = [p for p in pred if p not in tp_p]
        for x in g:
            by_kind[x["kind"]]["gold"] += 1
            by_kind[x["kind"]]["hit"] += x in tp_g
        for p in pred:
            by_kind[p["kind"]]["pred"] += 1
            by_kind[p["kind"]]["ok"] += p in tp_p
        tot.update(gold=len(g), hit=len(tp_g), pred=len(pred), ok=len(tp_p),
                   ess_gold=sum(x["kind"] in {k.value for k in ESSENTIAL_KINDS} for x in g),
                   ess_hit=sum(x["kind"] in {k.value for k in ESSENTIAL_KINDS} for x in tp_g),
                   corrections=res.corrections_used, parses=res.parses, disagreements=bool(res.disagreements),
                   dropped=any(u.startswith("dropped ungrounded") for u in (res.spec.unresolved if res.spec else [])),
                   unresolved=bool(res.spec and res.spec.unresolved))
        if missed or extra or res.status != "complete":
            rows.append(f"- {cid} [{res.status}] missed={json.dumps(missed)} extra={json.dumps(extra)} notes={res.notes[:2]}")

    summ = tracker.summarize()
    t = summ["TOTAL"]
    parses = max(tot["parses"], 1)
    lines = [
        "# Interpreter gold evaluation", "",
        f"Cases: {len(results)}  status: {dict(status)}  cache={'off' if args.no_cache else 'on'}", "",
        f"- rule-atom recall: {tot['hit']}/{tot['gold']} = {tot['hit'] / max(tot['gold'], 1):.3f}",
        f"- rule-atom precision: {tot['ok']}/{tot['pred']} = {tot['ok'] / max(tot['pred'], 1):.3f}",
        f"- essential recall: {tot['ess_hit']}/{tot['ess_gold']} = {tot['ess_hit'] / max(tot['ess_gold'], 1):.3f}",
        f"- hallucinated scored atoms (unmatched predictions): {tot['pred'] - tot['ok']}",
        f"- correction rounds used: {tot['corrections']}  salvage-dropped cases: {tot['dropped']}  "
        f"arbitrated cases: {tot['disagreements']}  cases with unresolved notes: {tot['unresolved']}",
        f"- LLM calls: {t.calls}  prompt tokens: {t.prompt_tokens}  completion tokens: {t.completion_tokens}  "
        f"tokens per parse: {(t.prompt_tokens + t.completion_tokens) / parses:.0f}  cache hits: {t.cache_hits}",
        "", "| kind | gold | recalled | predicted | correct |", "|---|---|---|---|---|",
        *[f"| {k} | {c['gold']} | {c['hit']} | {c['pred']} | {c['ok']} |" for k, c in sorted(by_kind.items())],
        "", "## Differences", *rows,
    ]
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    atoms = {cid: sorted(json.dumps(a, sort_keys=True) for a in (pred_atoms(r.spec) if r.spec else [])) for cid, r in results.items()}
    Path(args.out).with_suffix(".atoms.json").write_text(json.dumps(atoms, indent=1), encoding="utf-8")
    print("\n".join(lines[:14]))


if __name__ == "__main__":
    main()
