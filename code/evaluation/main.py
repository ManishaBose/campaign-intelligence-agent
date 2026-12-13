"""Evaluator entry point.

Usage (from code/):
  python evaluation/main.py                      # evaluate ../output.csv against the scored requests
  python evaluation/main.py --samples            # evaluate the published sample outputs (sanity)
  python evaluation/main.py --no-meta
Writes evaluation/evaluation.md. Exit status 1 when any case fails or the meta-evaluation misses a fault.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from evaluation.evaluator import aggregate, evaluate_all, write_report  # noqa: E402
from evaluation.meta import run_meta  # noqa: E402
from evaluation.recompute import Raw  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", action="store_true")
    ap.add_argument("--output", default=None)
    ap.add_argument("--agent-json", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--no-meta", action="store_true")
    args = ap.parse_args()
    here = Path(__file__).resolve().parent
    if args.samples:
        out_csv, req_csv = config.DATASET_DIR / "sample_output.csv", config.SAMPLE_REQUESTS_CSV
        agent_json, report = None, here / "evaluation_samples.md"
    else:
        out_csv, req_csv = Path(args.output or config.OUTPUT_CSV), config.REQUESTS_CSV
        agent_json = Path(args.agent_json) if args.agent_json else here / "agent_scored.json"
        report = Path(args.report) if args.report else here / "evaluation.md"
    raw = Raw()
    verdicts = evaluate_all(out_csv, req_csv, agent_json, raw)
    metrics = aggregate(verdicts, agent_json)
    meta_ok, meta_text = True, ""
    if not args.no_meta:
        res, meta_text = run_meta(config.DATASET_DIR / "sample_output.csv", config.SAMPLE_REQUESTS_CSV, raw)
        meta_ok = res["all_caught"]
    write_report(report, verdicts, metrics, meta_text, "Evaluation (samples)" if args.samples else "Evaluation")
    print(metrics["verdicts"], "| meta all caught:", meta_ok, "|", report)
    return 0 if metrics["verdicts"].get("fail", 0) == 0 and meta_ok else 1


if __name__ == "__main__":
    sys.exit(main())
